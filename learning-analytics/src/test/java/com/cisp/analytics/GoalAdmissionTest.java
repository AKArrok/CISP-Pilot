package com.cisp.analytics;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class GoalAdmissionTest {
    @Test
    void readsAndWritesShareCapacityEvenOnExceptionalExit() {
        var gate = new GoalAdmission(2, 0);
        var failure = new IllegalStateException("rollback");
        assertSame(failure, assertThrows(IllegalStateException.class, () ->
                gate.write(() -> gate.read(() -> {
                    assertThrows(GoalAdmission.Busy.class, () -> gate.read(() -> "unreachable"));
                    assertThrows(GoalAdmission.Busy.class, () -> gate.write(() -> "unreachable"));
                    throw failure;
                }))));
        assertEquals(1, gate.readRejections());
        assertEquals(1, gate.writeRejections());
        assertEquals("ok", gate.read(() -> gate.write(() -> "ok")));
    }

    @Test
    void interruptedCallerKeepsInterruptFlagWithoutLeakingOrCreatingPermits() {
        var gate = new GoalAdmission(1, 10);
        try {
            Thread.currentThread().interrupt();
            assertThrows(GoalAdmission.Busy.class, () -> gate.write(() -> "unexpected"));
            assertTrue(Thread.currentThread().isInterrupted());
        } finally {
            Thread.interrupted();
        }
        gate.read(() -> assertThrows(GoalAdmission.Busy.class, () -> gate.read(() -> "extra")));
        assertEquals(1, gate.writeRejections());
    }

    @Test
    void waitingWriteRunsOnceCapacityReturns() throws Exception {
        var gate = new GoalAdmission(1, 5000);
        var entered = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        try (var executor = Executors.newFixedThreadPool(2)) {
            var first = executor.submit(() -> gate.write(() -> {
                entered.countDown();
                try {
                    return release.await(5, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    throw new AssertionError(e);
                }
            }));
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS));
                var second = executor.submit(() -> gate.write(() -> 42));
                long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(3);
                while (gate.queued() == 0 && System.nanoTime() < end) Thread.sleep(2);
                assertEquals(1, gate.queued());
                assertThrows(GoalAdmission.Busy.class, () -> gate.read(() -> "extra"));
                release.countDown();
                assertTrue(first.get(5, TimeUnit.SECONDS));
                assertEquals(42, second.get(5, TimeUnit.SECONDS));
                assertEquals(0, gate.queued());
            } finally {
                release.countDown();
            }
        }
    }
}
