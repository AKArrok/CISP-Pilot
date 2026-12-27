package com.cisp.analytics;

import java.sql.SQLException;
import java.sql.SQLTransientConnectionException;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.Test;
import org.springframework.jdbc.CannotGetJdbcConnectionException;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.transaction.CannotCreateTransactionException;
import org.springframework.web.server.ResponseStatusException;

import static com.cisp.analytics.PoolBudget.*;
import static org.junit.jupiter.api.Assertions.*;

class RolloutControllerTest {
    @Test
    void dependencySignalRequiresConnectionOrGrantEvidence() {
        var controller = new TrendController(null, null, "a".repeat(32), java.util.Optional.empty());
        String header = "X-Analytics-Dependency";
        for (var cause : new SQLException[] {
                new SQLException("private", "42000", 1143),
                new SQLException("private", "28000", 1045),
                new SQLTransientConnectionException("checkout", new SQLException("private", "08S01"))}) {
            var result = controller.unavailable(new CannotCreateTransactionException("begin", cause));
            assertEquals(503, result.getStatusCode().value());
            assertEquals("mysql", result.getHeaders().getFirst(header));
            assertEquals("1", result.getHeaders().getFirst("Retry-After"));
            assertNull(result.getBody());
            assertFalse(result.getHeaders().toString().contains("private"));
        }
        assertFalse(controller.unavailable(new GoalAdmission.Busy()).getHeaders().containsKey(header));
        for (var cause : new SQLException[] {
                new SQLTransientConnectionException("checkout"),
                new SQLException("lock timeout", "HY000", 1205),
                new SQLException("deadlock", "40001", 1213),
                new SQLException("syntax", "42000", 1064)}) {
            var result = controller.unavailable(new CannotGetJdbcConnectionException("failed", cause));
            assertFalse(result.getHeaders().containsKey(header));
        }
    }

    @Test
    void readinessDistinguishesMissingWriterFromBusyWriterAndDrain() {
        String token = "a".repeat(32);
        class Probe extends TrendController {
            int calls;
            Probe() { super(null, null, token, java.util.Optional.empty()); }
            @Override void probeTrends() { calls++; }
        }
        var reader = new RolloutController(new Probe());
        var readOnly = reader.readiness(token);
        assertTrue(readOnly.getBody().ready());
        assertEquals("false", readOnly.getHeaders().getFirst("X-Analytics-Goals"));

        var goals = new Probe() {
            @Override boolean hasGoals() { return true; }
            @Override void probeGoals() {
                if (calls == 1) throw new GoalAdmission.Busy();
            }
        };
        var writer = new RolloutController(goals);
        var busy = writer.readiness(token);
        assertEquals(503, busy.getStatusCode().value());
        assertFalse(busy.getBody().draining());
        assertEquals("true", busy.getHeaders().getFirst("X-Analytics-Goals"));
        assertEquals("true", busy.getHeaders().getFirst("X-Analytics-Trends"));
        assertTrue(writer.readiness(token).getBody().ready());
        writer.drain(token);
        var drained = writer.readiness(token);
        assertTrue(drained.getBody().draining());
        assertEquals("false", drained.getHeaders().getFirst("X-Analytics-Trends"));
        assertEquals(2, goals.calls);
    }

    @Test
    void failedReadGrantsNoCapabilitiesAndDoesNotProbeWriter() {
        String token = "a".repeat(32);
        var fixture = new TrendController(null, null, token, java.util.Optional.empty()) {
            int goalCalls;
            @Override void probeTrends() { throw new CannotGetJdbcConnectionException("offline"); }
            @Override void probeGoals() { goalCalls++; }
        };
        var result = new RolloutController(fixture).readiness(token);
        assertEquals(503, result.getStatusCode().value());
        assertFalse(result.getBody().ready());
        assertEquals("false", result.getHeaders().getFirst("X-Analytics-Trends"));
        assertEquals(0, fixture.goalCalls);
    }

    @Test
    void drainWinsEvenWhenAReadProbeWasAlreadySuccessful() throws Exception {
        String token = "a".repeat(32);
        var started = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        var fixture = new TrendController(null, null, token, java.util.Optional.empty()) {
            @Override void probeTrends() {}
            @Override void probeGoals() {
                started.countDown();
                try {
                    release.await(4, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
                throw new GoalAdmission.Busy();
            }
        };
        var controller = new RolloutController(fixture);
        try (var pool = Executors.newSingleThreadExecutor()) {
            var pending = pool.submit(() -> controller.readiness(token));
            try {
                assertTrue(started.await(2, TimeUnit.SECONDS));
                assertEquals(1, controller.drain(token).getBody().inFlight());
            } finally {
                release.countDown();
            }
            var result = pending.get(2, TimeUnit.SECONDS);
            assertTrue(result.getBody().draining());
            assertEquals(0, result.getBody().inFlight());
            assertEquals("false", result.getHeaders().getFirst("X-Analytics-Trends"));
        }
    }

    @Test
    void surgeRequiresThreeSharesForBothEnabledAccounts() {
        for (String shortAccount : new String[] {READ, GOAL}) {
            var env = new MockEnvironment().withProperty(PEAK, "3")
                    .withProperty(READ, "3").withProperty(GOAL, "3")
                    .withProperty(READ_SIZE, "4").withProperty(GOAL_SIZE, "2")
                    .withProperty("analytics.review-enabled", "true")
                    .withProperty("analytics.goals-enabled", "true")
                    .withProperty(shortAccount, "2");
            var error = assertThrows(IllegalArgumentException.class, () -> configure(env));
            assertTrue(error.getMessage().contains(shortAccount));
            assertFalse(env.getPropertySources().contains("analyticsPoolBudget"));
        }
    }

    @Test
    void invalidTokenCannotDrainOrProbe() {
        var controller = new RolloutController(new TrendController(
                null, null, "a".repeat(32), java.util.Optional.empty()));
        assertThrows(ResponseStatusException.class, () -> controller.drain("bad"));
        assertThrows(ResponseStatusException.class, () -> controller.readiness(""));
    }

    @Test
    void drainIsIdempotentAndCannotReopenWhenLastRequestExits() throws Exception {
        var gate = new RolloutController.Gate();
        var started = new CountDownLatch(1);
        var finish = new CountDownLatch(1);
        try (var pool = Executors.newSingleThreadExecutor()) {
            var task = pool.submit(() -> {
                assertTrue(gate.enter());
                started.countDown();
                try {
                    return finish.await(5, TimeUnit.SECONDS);
                } finally {
                    gate.leave();
                }
            });
            try {
                assertTrue(started.await(5, TimeUnit.SECONDS));
                assertEquals(new RolloutController.Status(false, true, 1), gate.drain());
                assertFalse(gate.enter());
            } finally {
                finish.countDown();
            }
            assertTrue(task.get(5, TimeUnit.SECONDS));
            assertEquals(new RolloutController.Status(false, true, 0), gate.status(true));
            assertEquals(gate.status(false), gate.drain());
            assertFalse(gate.enter());
        }
    }
}
