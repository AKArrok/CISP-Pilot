package com.cisp.analytics;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.LongStream;

/** Daily capacity needed to finish the current snapshot, without serving future cards early. */
record ReviewOutlook(LocalDate start, long dueNow, List<Long> arrivals, long minimumDaily,
                     LocalDate limitingDay, List<Projection> projections, ReviewGoals.Goal goal) {
    static final int DAYS = 7;
    record Bucket(int day, long count) {}
    record Projection(long capacity, List<Long> remaining) {}

    static ReviewOutlook calculate(LocalDate start, List<Bucket> rows) {
        long now = 0;
        long[] daily = new long[DAYS];
        for (var bucket : rows) {
            int day = bucket.day();
            if (day < -1 || day >= DAYS || bucket.count() < 0) {
                throw new IllegalArgumentException("Invalid due bucket");
            }
            if (day == -1) now = Math.addExact(now, bucket.count());
            else daily[day] = Math.addExact(daily[day], bucket.count());
        }

        // Each suffix has only its own days to serve its arrivals. These lower bounds
        // suffice: after the last idle day, all remaining capacity goes to that suffix.
        long suffix = 0, minimum = 0;
        LocalDate limitingDay = null;
        for (int i = DAYS - 1; i >= 0; i--) {
            suffix = Math.addExact(suffix, daily[i]);
            if (i == 0) suffix = Math.addExact(suffix, now);
            long needed = Math.ceilDiv(suffix, DAYS - i);
            if (needed > minimum) {
                minimum = needed;
                limitingDay = start.plusDays(i);
            }
        }
        long dueNow = now;
        var projections = LongStream.of(5, 10, 20, minimum).filter(n -> n > 0).distinct().sorted()
                .mapToObj(n -> project(dueNow, daily, n)).toList();
        return new ReviewOutlook(start, now, LongStream.of(daily).boxed().toList(),
                minimum, limitingDay, projections, null);
    }

    ReviewOutlook withGoal(ReviewGoals.Goal saved) {
        var choices = new ArrayList<>(projections);
        if (saved.capacity() > 0 && projections.stream().noneMatch(p -> p.capacity() == saved.capacity())) {
            choices.add(project(dueNow, arrivals.stream().mapToLong(Long::longValue).toArray(), saved.capacity()));
            choices.sort(java.util.Comparator.comparingLong(Projection::capacity));
        }
        return new ReviewOutlook(start, dueNow, arrivals, minimumDaily, limitingDay, List.copyOf(choices), saved);
    }

    private static Projection project(long backlog, long[] arrivals, long capacity) {
        var remaining = new ArrayList<Long>(DAYS);
        for (long arriving : arrivals) {
            backlog = Math.max(0, Math.addExact(backlog, arriving) - capacity);
            remaining.add(backlog);
        }
        return new Projection(capacity, List.copyOf(remaining));
    }
}
