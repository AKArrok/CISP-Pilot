package com.cisp.analytics;

import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.LongAdder;
import java.util.function.Supplier;

import org.springframework.dao.TransientDataAccessResourceException;

/** One permit covers a complete goal operation, including any duplicate-key reconciliation. */
final class GoalAdmission {
    private final Semaphore permits;
    private final LongAdder readRejections = new LongAdder();
    private final LongAdder writeRejections = new LongAdder();
    private final long writeWaitMs;

    static final class Busy extends TransientDataAccessResourceException {
        Busy() {
            super("Goal pool busy");
        }
    }

    GoalAdmission(int size, long writeWaitMs) {
        permits = new Semaphore(size, true);
        this.writeWaitMs = writeWaitMs;
    }

    <T> T read(Supplier<T> task) {
        return execute(task, 0, readRejections);
    }

    <T> T write(Supplier<T> task) {
        return execute(task, writeWaitMs, writeRejections);
    }

    private <T> T execute(Supplier<T> task, long waitMs, LongAdder rejected) {
        boolean acquired;
        try {
            // A zero timeout still respects queued writers on a fair semaphore.
            acquired = permits.tryAcquire(waitMs, TimeUnit.MILLISECONDS);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            acquired = false;
        }
        if (!acquired) {
            rejected.increment();
            throw new Busy();
        }
        try {
            return task.get();
        } finally {
            permits.release();
        }
    }

    int queued() { return permits.getQueueLength(); }
    long readRejections() { return readRejections.sum(); }
    long writeRejections() { return writeRejections.sum(); }
}
