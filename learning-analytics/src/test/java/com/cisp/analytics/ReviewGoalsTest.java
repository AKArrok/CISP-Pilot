package com.cisp.analytics;

import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;

import static com.cisp.analytics.ReviewGoals.*;
import static org.junit.jupiter.api.Assertions.*;

class ReviewGoalsTest {
    @Test
    void pageUsesLastVisibleVersionAsExclusiveCursor() {
        var rows = java.util.stream.IntStream.rangeClosed(1, 6)
                .mapToObj(i -> new Revision(7 - i, 10, 12345)).toList();
        var first = page(rows);
        assertEquals(rows.subList(0, 5), first.items());
        assertEquals(2, first.nextBefore());
        assertNull(page(rows.subList(0, 5)).nextBefore());
        assertNull(page(List.of()).nextBefore());
    }

    @Test
    void requireDistinctWriterAndValidRevision() {
        assertThrows(IllegalArgumentException.class, () -> new ReviewGoals("unused","same","same","test"));
        assertThrows(IllegalArgumentException.class, () -> new ReviewGoals("unused","r","w",""));
        assertThrows(IllegalArgumentException.class, () -> new ReviewGoals("unused","r","w","pw", 0));
        assertThrows(IllegalArgumentException.class, () -> new ReviewGoals("unused","r","w","pw", 33));
        assertFalse(new Change(-1, 10, "a").valid());
        assertFalse(new Change(Integer.MAX_VALUE, 10, "a").valid());
        assertFalse(new Change(0, null, "a").valid());
        assertFalse(new Change(1, -1, "a").valid());
        assertFalse(new Change(1, MAX_CAPACITY + 1, "a").valid());
        assertTrue(new Change(1, MAX_CAPACITY, "ok_max").valid());
        assertFalse(new Change(1, 10, "x".repeat(65)).valid());
        assertFalse(new Change(1, 10, "a b").valid());
        assertTrue(new Change(5, 0, "restore_default").valid());
        assertEquals(new Goal(6, 0), new Change(5, 0, "restore_default").next());
    }

    @Test
    void savedCapacityMayBeDifferentFromTodaysMinimum() {
        var snapshot = ReviewOutlook.calculate(LocalDate.of(2026, 12, 31),
                List.of(new ReviewOutlook.Bucket(6, 16)));
        var plan = snapshot.withGoal(new Goal(2, 14));
        assertEquals(2, plan.goal().version());
        assertEquals(List.of(5L,10L,14L,16L,20L),
                plan.projections().stream().map(ReviewOutlook.Projection::capacity).toList());
        assertEquals(2L, plan.projections().get(2).remaining().getLast());
        assertEquals(4, snapshot.withGoal(new Goal(3, 16)).projections().size());
        assertEquals(4, snapshot.withGoal(new Goal(4, 0)).projections().size());
        assertNull(snapshot.goal());
    }
}
