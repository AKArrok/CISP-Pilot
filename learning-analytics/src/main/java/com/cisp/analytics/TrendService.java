package com.cisp.analytics;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class TrendService {
    record Counts(long attempts, long correct) {
        Counts plus(Counts other) {
            return new Counts(attempts + other.attempts, correct + other.correct);
        }
    }
    record Bucket(int day, String domain, Counts counts) {}
    record Daily(LocalDate date, long attempts, long correct) {}
    record Domain(String name, long attempts, long correct) {}
    record Trend(List<Daily> daily, List<Domain> domains) {}

    private final NamedParameterJdbcTemplate jdbc;
    private final Clock clock;
    private final String statement;

    TrendService(NamedParameterJdbcTemplate jdbc, Clock clock) throws IOException {
        this.jdbc = jdbc;
        this.clock = clock;
        this.statement = new ClassPathResource("trend.sql").getContentAsString(StandardCharsets.UTF_8);
    }

    Optional<Trend> load(String owner, String thread, int days) {
        LocalDate end = LocalDate.now(clock).plusDays(1);
        LocalDate start = end.minusDays(days);
        var params = Map.of("thread", thread, "owner", owner,
                "start", start.atStartOfDay(clock.getZone()).toEpochSecond(),
                "end", end.atStartOfDay(clock.getZone()).toEpochSecond());
        List<Bucket> buckets = jdbc.query(statement, params, (rs, row) ->
                new Bucket(rs.getInt("day_no"), rs.getString("domain"),
                        new Counts(rs.getLong("attempts"), rs.getLong("hits"))));
        // LEFT JOIN returns a single null bucket for an owned, empty thread.
        return buckets.isEmpty() ? Optional.empty() : Optional.of(aggregate(start, days, buckets));
    }

    static Trend aggregate(LocalDate start, int days, List<Bucket> buckets) {
        var totals = new HashMap<String, Counts>();
        var byDay = new HashMap<Integer, Counts>();
        for (Bucket bucket : buckets) {
            if (bucket.domain() == null) continue;
            byDay.merge(bucket.day(), bucket.counts(), Counts::plus);
            totals.merge(bucket.domain(), bucket.counts(), Counts::plus);
        }
        List<Daily> daily = new ArrayList<>();
        for (int i = 0; i < days; i++) {
            Counts c = byDay.getOrDefault(i, new Counts(0, 0));
            daily.add(new Daily(start.plusDays(i), c.attempts(), c.correct()));
        }
        var domains = totals.entrySet().stream()
                .map(e -> new Domain(e.getKey(), e.getValue().attempts(), e.getValue().correct()))
                .sorted(Comparator.comparingLong((Domain d) -> d.attempts() - d.correct())
                        .reversed().thenComparing(Domain::name)).toList();
        return new Trend(daily, domains);
    }
}
