package com.cisp.analytics;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.web.server.ResponseStatusException;

import static com.cisp.analytics.PoolBudget.*;
import static org.junit.jupiter.api.Assertions.*;

class RolloutControllerTest {
    @Test
    void readinessDistinguishesMissingWriterFromBusyWriterAndDrain() {
        String token = "a".repeat(32);
        class Probe extends TrendController {
            int calls;
            Probe() { super(null, null, token, java.util.Optional.empty()); }
            @Override void probePools() { calls++; }
        }
        var reader = new RolloutController(new Probe());
        var readOnly = reader.readiness(token);
        assertTrue(readOnly.getBody().ready());
        assertEquals("false", readOnly.getHeaders().getFirst("X-Analytics-Goals"));

        var goals = new Probe() {
            @Override boolean hasGoals() { return true; }
            @Override void probePools() {
                if (++calls == 1) throw new GoalAdmission.Busy();
            }
        };
        var writer = new RolloutController(goals);
        var busy = writer.readiness(token);
        assertEquals(503, busy.getStatusCode().value());
        assertFalse(busy.getBody().draining());
        assertEquals("true", busy.getHeaders().getFirst("X-Analytics-Goals"));
        assertTrue(writer.readiness(token).getBody().ready());
        writer.drain(token);
        assertTrue(writer.readiness(token).getBody().draining());
        assertEquals(2, goals.calls);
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
