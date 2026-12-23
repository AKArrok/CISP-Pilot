package com.cisp.analytics;

import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static com.cisp.analytics.TrendService.*;

class TrendServiceTest {
    private final LocalDate first = LocalDate.of(2024, 2, 28);

    @Test
    void zeroFillAcrossLeapDayAndRankByMistakes() {
        var trend = aggregate(first, 7, List.of(
                new Bucket(0, "a", new Counts(12, 10)),
                new Bucket(0, "c", new Counts(1, 0)),
                new Bucket(2, "b", new Counts(2, 0)),
                new Bucket(6, "c", new Counts(3, 0))));
        assertEquals(new Daily(first, 13, 10), trend.daily().getFirst());
        assertEquals(new Daily(first.plusDays(1), 0, 0), trend.daily().get(1));
        assertEquals(new Daily(LocalDate.of(2024, 3, 5), 3, 0), trend.daily().getLast());
        assertEquals(List.of(new Domain("c", 4, 0), new Domain("a",12,10), new Domain("b",2,0)),
                trend.domains());
    }

    @Test
    void ownedThreadWithoutAttempts() {
        var trend = aggregate(first, 30, List.of(new Bucket(0,null,new Counts(0,0))));
        assertEquals(30, trend.daily().size());
        assertTrue(trend.daily().stream().allMatch(d -> d.attempts() == 0));
        assertTrue(trend.domains().isEmpty());
    }

    @Test
    void rejectMissingServiceKey() {
        assertThrows(IllegalArgumentException.class, () -> new TrendController(null, null, "", java.util.Optional.empty()));
    }
}
