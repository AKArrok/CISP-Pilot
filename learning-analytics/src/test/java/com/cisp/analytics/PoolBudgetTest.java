package com.cisp.analytics;

import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;

import static com.cisp.analytics.PoolBudget.*;
import static org.junit.jupiter.api.Assertions.*;

class PoolBudgetTest {
    private MockEnvironment defaults() {
        return new MockEnvironment().withProperty(READ_SIZE, "4").withProperty(GOAL_SIZE, "2")
                .withProperty("analytics.review-enabled", "true")
                .withProperty("analytics.goals-enabled", "true");
    }

    @Test
    void singleProcessDefaultsAreUnchanged() {
        var env = defaults();
        configure(env);
        assertEquals("4", env.getProperty(READ_SIZE));
        assertEquals("2", env.getProperty(GOAL_SIZE));
        assertFalse(env.getPropertySources().contains("analyticsPoolBudget"));
    }

    @Test
    void rollingDeploymentLeavesRemainderUnusedAndNeverRaisesRequestedSize() {
        var env = defaults().withProperty(PEAK, "3").withProperty(READ, "8").withProperty(GOAL, "30");
        configure(env);
        assertEquals("2", env.getProperty(READ_SIZE));
        assertEquals("2", env.getProperty(GOAL_SIZE));
    }

    @Test
    void disabledWriterDoesNotNeedBudget() {
        var env = defaults().withProperty(PEAK, "2").withProperty(READ, "2")
                .withProperty("analytics.review-enabled", "false");
        configure(env);
        assertEquals("1", env.getProperty(READ_SIZE));
        assertEquals("2", env.getProperty(GOAL_SIZE));
    }

    @Test
    void incompleteOrInsufficientBudgetDoesNotPartiallyOverridePools() {
        for (var env : new MockEnvironment[] {
                defaults().withProperty(READ, "4"),
                defaults().withProperty(PEAK, "2").withProperty(READ, "4"),
                defaults().withProperty(PEAK, "2").withProperty(READ, "4").withProperty(GOAL, "1"),
                defaults().withProperty(PEAK, "0").withProperty(READ, "4").withProperty(GOAL, "2"),
                defaults().withProperty(PEAK, "2").withProperty(READ, "0").withProperty(GOAL, "2"),
                defaults().withProperty(PEAK, "2").withProperty(READ, "4").withProperty(GOAL, "2")
                        .withProperty(GOAL_SIZE, "33")}) {
            assertThrows(IllegalArgumentException.class, () -> configure(env));
            assertFalse(env.getPropertySources().contains("analyticsPoolBudget"));
        }
    }
}
