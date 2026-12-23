package com.cisp.analytics;

import java.util.List;
import org.junit.jupiter.api.Test;
import static com.cisp.analytics.ReviewPlanner.*;
import static org.junit.jupiter.api.Assertions.*;

class ReviewPlannerTest {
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
        assertEquals(List.of(new Item("z","A",2,3),new Item("now","B",0,0),
                new Item("a","A",2,2),new Item("b","A",2,2)),plan.items());
    }

    @Test
    void emptyThreadAndDisabledPlannerNeedNoQuestions() throws Exception {
        assertTrue(schedule(List.of(new Card(null,null,0,0)),10, Order.BALANCED).items().isEmpty());
        var planner = new ReviewPlanner(null,null,false);
        planner.verifyDatabase();
        assertTrue(planner.load("owner","thread", Order.BALANCED).isEmpty());
    }
}
