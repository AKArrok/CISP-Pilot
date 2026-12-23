package com.cisp.analytics;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.sql.Types;
import java.time.Clock;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import jakarta.annotation.PostConstruct;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class ReviewPlanner {
    static final int BATCH_SIZE = 5;
    enum Order { BALANCED, OLDEST, MIXED }
    record Card(String id, String domain, double due, int lapses) {}
    record Item(String id, String domain, long overdueMinutes, int lapses, double due) {}
    record Plan(List<Item> items) {}

    private final NamedParameterJdbcTemplate jdbc;
    private final Clock clock;
    private final boolean enabled;
    private final String sql;
    private final String outlookSql;

    ReviewPlanner(NamedParameterJdbcTemplate jdbc, Clock clock,
                  @Value("${analytics.review-enabled}") boolean enabled) throws IOException {
        this.jdbc = jdbc;
        this.clock = clock;
        this.enabled = enabled;
        String scope = new ClassPathResource("review-scope.sql").getContentAsString(StandardCharsets.UTF_8);
        sql = scope + "\n" + new ClassPathResource("review.sql").getContentAsString(StandardCharsets.UTF_8);
        outlookSql = scope + "\n" + new ClassPathResource("outlook.sql").getContentAsString(StandardCharsets.UTF_8);
    }

    @PostConstruct
    void verifyDatabase() {
        if (!enabled) return;
        Integer type = jdbc.getJdbcTemplate().query(
                "SELECT due FROM review_candidates WHERE 1 = 0",
                rs -> { return rs.getMetaData().getColumnType(1); });
        if (type == null || type != Types.DOUBLE) {
            throw new IllegalStateException("Expected DOUBLE for learner_review_cards.due");
        }
        load("", "", Order.BALANCED);
        outlook("", "");
    }

    Optional<ReviewOutlook> outlook(String owner, String thread) {
        if (!enabled) return Optional.empty();
        var instant = clock.instant();
        var zone = clock.getZone();
        var today = instant.atZone(zone).toLocalDate();
        var params = Map.of("thread", thread, "owner", owner, "now", instant.toEpochMilli() / 1000.0,
                "start", today.atStartOfDay(zone).toEpochSecond(),
                "end", today.plusDays(ReviewOutlook.DAYS).atStartOfDay(zone).toEpochSecond());
        var rows = jdbc.query(outlookSql, params, (rs, i) ->
                new ReviewOutlook.Bucket(rs.getInt("day_no"), rs.getLong("cards")));
        return rows.isEmpty() ? Optional.empty() : Optional.of(ReviewOutlook.calculate(today, rows));
    }

    Optional<Plan> load(String owner, String thread, Order order) {
        if (!enabled) return Optional.empty();
        double now = clock.millis() / 1000.0;
        var params = Map.of("thread", thread, "owner", owner, "now", now, "batchSize", BATCH_SIZE);
        List<Card> rows = jdbc.query(sql, params, (rs, i) -> new Card(
                rs.getString("question_id"), rs.getString("domain"), rs.getDouble("due"), rs.getInt("lapses")));
        // An owned, empty queue yields a single NULL row. Other owners get no rows.
        if (rows.isEmpty()) return Optional.empty();
        return Optional.of(schedule(rows, now, order));
    }

    static Plan schedule(List<Card> candidates, double now, Order order) {
        var queues = new HashMap<String, List<Card>>();
        var priority = Comparator.comparingDouble(Card::due)
                .thenComparing(Comparator.comparingInt(Card::lapses).reversed())
                .thenComparing(Card::id);
        for (Card card : candidates) {
            if (card.id() != null && card.due() <= now) {
                // One shared queue yields the global oldest five. No domain can contribute more than five.
                String queue = order == Order.BALANCED ? card.domain() : "";
                queues.computeIfAbsent(queue, key -> new ArrayList<>()).add(card);
            }
        }
        queues.values().forEach(cards -> cards.sort(priority));
        if (order == Order.MIXED && !queues.isEmpty()) diversifyLast(queues.get(""));
        var result = new ArrayList<Item>();
        // Each round offers one card per domain, oldest first, even if a domain dominates the backlog.
        for (int round = 0; round < BATCH_SIZE; round++) {
            var heads = new ArrayList<Card>();
            for (var cards : queues.values()) {
                if (cards.size() > round) heads.add(cards.get(round));
            }
            if (heads.isEmpty()) break;
            heads.sort(priority);
            for (Card card : heads) {
                result.add(new Item(card.id(), card.domain(), (long) ((now - card.due()) / 60),
                        card.lapses(), card.due()));
                if (result.size() == BATCH_SIZE) return new Plan(List.copyOf(result));
            }
        }
        return new Plan(List.copyOf(result));
    }

    // Keep the oldest four. Only the first card from an unrepresented domain can
    // replace the fifth, so the per-domain SQL window still contains every contender.
    private static void diversifyLast(List<Card> cards) {
        if (cards.size() <= BATCH_SIZE) return;
        int last = BATCH_SIZE - 1;
        var domains = cards.subList(0, last).stream().map(Card::domain).toList();
        double cutoff = cards.get(last).due() + 86_400;
        for (int i = last; i < cards.size() && cards.get(i).due() <= cutoff; i++) {
            if (!domains.contains(cards.get(i).domain())) {
                Collections.swap(cards, last, i);
                return;
            }
        }
    }
}
