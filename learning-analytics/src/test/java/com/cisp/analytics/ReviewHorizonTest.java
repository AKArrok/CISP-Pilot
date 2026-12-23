package com.cisp.analytics;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Random;

import org.junit.jupiter.api.Test;

import static com.cisp.analytics.ReviewPlanner.*;
import static org.junit.jupiter.api.Assertions.*;

class ReviewHorizonTest {
    private static final int DAYS = 30, INITIAL = 60, DAY = 86_400;
    private static final Comparator<Card> AGE = Comparator.comparingDouble(Card::due)
            .thenComparing(Comparator.comparingInt(Card::lapses).reversed()).thenComparing(Card::id);

    record Entry(Card card, int arrival) {}
    record Result(List<Integer> backlog, int active, int domains, int p95, int max,
                  int cardDays, int initialCleared) {}

    private static List<Entry> arrivals(int seed, int share, int daily) {
        var random = new Random(seed);
        var entries = new ArrayList<Entry>();
        for (int day = 0; day <= DAYS; day++) {
            for (int i = 0; i < (day == 0 ? INITIAL : daily); i++) {
                int other = 1 + random.nextInt(9);
                int domain = random.nextInt(100) < share ? 0 : other;
                double due = day == 0 ? random.nextInt(7 * DAY) : (6 + day) * DAY;
                var card = new Card(day + "-" + i, "D" + domain, due, random.nextInt(4));
                entries.add(new Entry(card, Math.max(day, 1)));
            }
        }
        return entries;
    }

    private static Result simulate(List<Entry> input, Order order) {
        var queue = new ArrayList<Entry>();
        var delays = new ArrayList<Integer>();
        var backlog = new ArrayList<Integer>();
        int domains = 0, active = 0, cleared = 0, cursor = 0;
        for (int day = 1; day <= DAYS; day++) {
            while (cursor < input.size() && input.get(cursor).arrival() == day) {
                queue.add(input.get(cursor++));
            }
            int now = (6 + day) * DAY;
            var cards = queue.stream().map(Entry::card).toList();
            var items = schedule(cards, now, order).items();
            assertEquals(Math.min(5, cards.size()), items.size());

            // Rebuild MySQL's per-domain candidate window independently in global age order.
            var window = new ArrayList<Card>();
            var ranks = new HashMap<String, Integer>();
            for (var card : cards.stream().sorted(AGE).toList()) {
                if (ranks.merge(card.domain(), 1, Integer::sum) <= 5) window.add(card);
            }
            assertEquals(items, schedule(window, now, order).items());
            if (order == Order.MIXED) {
                assertEquals(window.stream().limit(4).map(Card::id).toList(),
                        items.stream().limit(4).map(Item::id).toList());
            }
            if (!items.isEmpty()) {
                active++;
                assertEquals(window.getFirst().id(), items.getFirst().id());
            }
            domains += (int) items.stream().map(Item::domain).distinct().count();
            for (var item : items) {
                var first = window.stream().filter(c -> c.domain().equals(item.domain())).findFirst().orElseThrow();
                assertEquals(first.id(), item.id());
                assertTrue(first.due() <= now);
                window.remove(first);
                var entry = queue.stream().filter(e -> e.card().equals(first)).findFirst().orElseThrow();
                assertTrue(queue.remove(entry));
                delays.add(day - entry.arrival());
            }
            if (cleared == 0 && queue.stream().noneMatch(e -> e.card().due() < 7 * DAY)) cleared = day;
            backlog.add(queue.size());
        }
        // The observation ends immediately before day 31. Include all outstanding requests.
        for (var entry : queue) delays.add(DAYS + 1 - entry.arrival());
        assertEquals(input.size(), delays.size());
        int cardDays = backlog.stream().mapToInt(Integer::intValue).sum();
        assertEquals(cardDays, delays.stream().mapToInt(Integer::intValue).sum());
        delays.sort(null);
        return new Result(backlog, active, domains, delays.get((int) Math.ceil(.95 * delays.size()) - 1),
                delays.getLast(), cardDays, cleared);
    }

    @Test
    void compareDailyPolicies() throws IOException {
        var lines = new ArrayList<String>();
        lines.add("share,daily,seed,order,active_days,total_domains,p95_days,max_days,card_days,remaining,initial_cleared_day");
        for (int share : List.of(10, 80)) {
            boolean improved = false;
            for (int daily : List.of(0, 3, 5, 7)) {
                int coverageGain = 0, tailCost = 0;
                for (int seed = 0; seed < 40; seed++) {
                    var input = arrivals(seed, share, daily);
                    Result oldest = simulate(input, Order.OLDEST);
                    Result balanced = simulate(input, Order.BALANCED);
                    Result mixed = simulate(input, Order.MIXED);
                    assertEquals(oldest.backlog(), balanced.backlog());
                    assertEquals(oldest.backlog(), mixed.backlog());
                    assertEquals(12, oldest.initialCleared());
                    assertEquals(Math.max(0, INITIAL + DAYS * (daily - 5)), oldest.backlog().getLast());
                    assertTrue(mixed.initialCleared() > 0 && balanced.initialCleared() > 0);
                    coverageGain += mixed.domains() - oldest.domains();
                    tailCost += mixed.p95() - oldest.p95();
                    if (daily == 0) assertEquals(12, balanced.active());
                    for (var order : Order.values()) {
                        var result = switch (order) {
                            case OLDEST -> oldest;
                            case BALANCED -> balanced;
                            case MIXED -> mixed;
                        };
                        lines.add(String.join(",", "" + share, "" + daily, "" + seed, order.name(),
                                "" + result.active(), "" + result.domains(), "" + result.p95(), "" + result.max(),
                                "" + result.cardDays(), "" + result.backlog().getLast(), "" + result.initialCleared()));
                    }
                }
                if (share == 80 && daily >= 5) {
                    assertTrue(coverageGain >= 0, "coverage regressed at " + daily);
                    assertTrue(tailCost <= 40, "mean P95 rose over one day at " + daily);
                    improved |= coverageGain > 0;
                }
            }
            if (share == 80) assertTrue(improved, "no coverage improvement on either busy scenario");
        }
        String output = System.getProperty("review.horizon.csv");
        if (output != null) Files.writeString(Path.of(output), String.join("\n", lines) + "\n");
    }
}
