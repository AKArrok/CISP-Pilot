package com.cisp.analytics;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import org.junit.jupiter.api.Test;

import static com.cisp.analytics.ReviewOutlook.*;
import static org.junit.jupiter.api.Assertions.*;

class ReviewOutlookTest {
    private static final LocalDate START = LocalDate.of(2026, 12, 29);

    @Test
    void lateSurgeCannotUseIdleCapacityFromEarlierDays() {
        var plan = calculate(START, List.of(new Bucket(-1, 8), new Bucket(0, 2), new Bucket(6, 17)));
        assertEquals(17, plan.minimumDaily());
        assertEquals(LocalDate.of(2027, 1, 4), plan.limitingDay());
        assertEquals(List.of(5L, 0L, 0L, 0L, 0L, 0L, 12L), plan.projections().getFirst().remaining());
        assertEquals(0L, plan.projections().get(2).remaining().getLast());
    }

    @Test
    void emptyExactFitAndInvalidCounts() {
        var empty = calculate(START, List.of());
        assertNull(empty.limitingDay());
        assertEquals(0, empty.minimumDaily());
        assertEquals(3, empty.projections().size());
        var full = calculate(START, List.of(new Bucket(-1, 35)));
        assertEquals(3, full.projections().size());
        assertEquals(5, full.minimumDaily());
        assertEquals(START, full.limitingDay());
        assertThrows(IllegalArgumentException.class, () -> calculate(START, List.of(new Bucket(7, 1))));
        assertThrows(IllegalArgumentException.class, () -> calculate(START, List.of(new Bucket(0, -1))));
        assertThrows(ArithmeticException.class, () -> calculate(START,
                List.of(new Bucket(0, Long.MAX_VALUE), new Bucket(-1, 1))));
    }

    @Test
    void matchExhaustiveCapacitySearch() {
        var random = new Random(20261223);
        for (int trial = 0; trial < 2000; trial++) {
            var input = new ArrayList<Bucket>();
            for (int i = -1; i < DAYS; i++) input.add(new Bucket(i, random.nextInt(101)));
            var plan = calculate(START, input);
            int candidate = 0;
            while (simulate(input, candidate).getLast() > 0) candidate++;
            assertEquals(candidate, plan.minimumDaily());
            for (var scenario : plan.projections()) {
                assertEquals(simulate(input, scenario.capacity()), scenario.remaining());
            }
        }
    }

    private static List<Long> simulate(List<Bucket> input, long capacity) {
        long arrived = input.getFirst().count(), completed = 0;
        var result = new ArrayList<Long>();
        for (int day = 1; day <= DAYS; day++) {
            arrived += input.get(day).count();
            completed += Math.min(capacity, arrived - completed);
            result.add(arrived - completed);
        }
        return result;
    }
}
