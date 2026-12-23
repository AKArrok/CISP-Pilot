package com.cisp.analytics;

import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;
import static com.cisp.analytics.ReviewPlanner.*;
import static org.junit.jupiter.api.Assertions.*;

class ReviewPlannerTest {
    @Test
    void mixedKeepsFourAndChecksExactDueGapBeforeReplacingFifth() {
        var cards = new ArrayList<Card>();
        for (int i = 1; i <= 6; i++) cards.add(new Card("a" + i, "A", i, 0));
        var original = schedule(cards, 90_000, Order.OLDEST);
        assertEquals(original, schedule(cards, 90_000, Order.MIXED));
        cards.add(new Card("late", "B", 86_405.01, 0));
        assertEquals(original, schedule(cards, 90_000, Order.MIXED));
        cards.add(new Card("edge", "C", 86_405, 0));
        assertEquals(schedule(cards, 86_404, Order.OLDEST), schedule(cards, 86_404, Order.MIXED));
        assertEquals(List.of("a1", "a2", "a3", "a4", "edge"),
                schedule(cards.reversed(), 90_000, Order.MIXED).items().stream().map(Item::id).toList());
        assertEquals(4, schedule(cards, 4, Order.MIXED).items().size());
    }

    @Test
    void onePerDomainBeforeSecondsAndFiveInTotal() {
        var cards = List.of(new Card("a3", "A", 4, 0), new Card("a2", "A", 3, 0),
                new Card("b2", "B", 15, 0), new Card("a1", "A", 1, 0),
                new Card("c", "C", 18, 0), new Card("b1", "B", 10, 0));
        var plan = schedule(cards, 20, Order.BALANCED);
        assertEquals(List.of("a1", "b1", "c", "a2", "b2"),
                plan.items().stream().map(Item::id).toList());
        assertEquals(plan, schedule(cards.reversed(), 20, Order.BALANCED));
        var oldest = schedule(cards, 20, Order.OLDEST);
        assertEquals(List.of("a1", "a2", "a3", "b1", "b2"),
                oldest.items().stream().map(Item::id).toList());
    }

    @Test
    void breakTiesByLapsesThenIdAndRespectFractionalCutoff() {
        var plan = schedule(List.of(new Card("b","A",20,2), new Card("a","A",20,2),
                new Card("z","A",20,3), new Card("now","B",140.25,0),
                new Card("later","C",140.26,0)),140.25, Order.BALANCED);
        assertEquals(List.of(new Item("z","A",2,3,20),new Item("now","B",0,0,140.25),
                new Item("a","A",2,2,20),new Item("b","A",2,2,20)),plan.items());
    }

    @Test
    void emptyThreadAndDisabledPlannerNeedNoQuestions() throws Exception {
        assertTrue(schedule(List.of(new Card(null,null,0,0)),10, Order.BALANCED).items().isEmpty());
        var planner = new ReviewPlanner(null,null,false);
        planner.verifyDatabase();
        assertTrue(planner.load("owner","thread", Order.BALANCED).isEmpty());
    }
}
