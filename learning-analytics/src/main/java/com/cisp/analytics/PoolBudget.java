package com.cisp.analytics;

import java.util.HashMap;

import org.slf4j.LoggerFactory;
import org.springframework.core.env.ConfigurableEnvironment;
import org.springframework.core.env.MapPropertySource;

/** Split each account's declared connection allowance before Hikari opens its first socket. */
final class PoolBudget {
    static final String PEAK = "ANALYTICS_PEAK_INSTANCES";
    static final String READ = "ANALYTICS_READ_CONNECTION_BUDGET";
    static final String GOAL = "ANALYTICS_GOAL_CONNECTION_BUDGET";
    static final String READ_SIZE = "spring.datasource.hikari.maximum-pool-size";
    static final String GOAL_SIZE = "analytics.goal-pool-size";

    private PoolBudget() {}

    static void configure(ConfigurableEnvironment env) {
        boolean goals = env.getProperty("analytics.review-enabled", Boolean.class, false)
                && env.getProperty("analytics.goals-enabled", Boolean.class, false);
        if (!env.containsProperty(PEAK) && !env.containsProperty(READ)
                && !(goals && env.containsProperty(GOAL))) return;

        int peak = positive(env, PEAK);
        var limits = new HashMap<String, Object>();
        limits.put(READ_SIZE, allocation(env, READ_SIZE, READ, peak));
        if (goals) {
            limits.put(GOAL_SIZE, allocation(env, GOAL_SIZE, GOAL, peak));
        }
        env.getPropertySources().addFirst(new MapPropertySource("analyticsPoolBudget", limits));
        LoggerFactory.getLogger(PoolBudget.class).info(
                "Analytics pool limits per JVM: read={}, goal={}, peak instances={}",
                limits.get(READ_SIZE), limits.getOrDefault(GOAL_SIZE, 0), peak);
    }

    private static int allocation(ConfigurableEnvironment env, String size, String budget, int peak) {
        int requested = positive(env, size);
        if (size.equals(GOAL_SIZE) && requested > 32) {
            throw new IllegalArgumentException("Goal pool size must be between 1 and 32");
        }
        int share = positive(env, budget) / peak;
        if (share < 1) {
            throw new IllegalArgumentException(budget + " cannot cover " + peak + " instances");
        }
        return Math.min(requested, share);
    }

    private static int positive(ConfigurableEnvironment env, String key) {
        Integer value = env.getProperty(key, Integer.class);
        if (value == null || value < 1) throw new IllegalArgumentException(key + " must be positive");
        return value;
    }
}
