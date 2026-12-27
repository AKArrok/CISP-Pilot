package com.cisp.analytics;

import java.util.concurrent.ExecutionException;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.dao.DataAccessException;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.servlet.HandlerInterceptor;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

/** Optional loopback control for switching traffic between synchronous analytics instances. */
@RestController
@ConditionalOnProperty(name = "analytics.rollout-enabled", havingValue = "true")
class RolloutController implements WebMvcConfigurer {
    record Status(boolean ready, boolean draining, int inFlight) {}

    // Admission and drain share a lock. No database operation runs under it.
    static final class Gate {
        private boolean draining;
        private int inFlight;

        synchronized boolean enter() {
            if (draining) return false;
            inFlight++;
            return true;
        }

        synchronized void leave() {
            inFlight--;
        }

        synchronized Status drain() {
            draining = true;
            return status(false);
        }

        synchronized Status status(boolean healthy) {
            return new Status(healthy && !draining, draining, inFlight);
        }
    }

    private final Gate gate = new Gate();
    private final TrendController analytics;
    private enum Health { UNAVAILABLE, TRENDS_ONLY, READY }
    private FutureTask<Health> probe;

    RolloutController(TrendController analytics) {
        this.analytics = analytics;
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(new HandlerInterceptor() {
            private boolean business(Object handler) {
                return handler instanceof HandlerMethod method
                        && TrendController.class.isAssignableFrom(method.getBeanType());
            }

            @Override
            public boolean preHandle(HttpServletRequest request, HttpServletResponse response,
                                     Object handler) {
                if (!business(handler) || gate.enter()) return true;
                response.setStatus(503);
                response.setHeader("X-Analytics-Draining", "true");
                response.setHeader("Retry-After", "1");
                response.setHeader("Cache-Control", "no-store");
                return false;
            }

            @Override
            public void afterCompletion(HttpServletRequest request, HttpServletResponse response,
                                        Object handler, Exception failure) {
                // Spring calls afterCompletion only for admitted requests, including exceptions.
                if (business(handler)) gate.leave();
            }
        });
    }

    private Health checkPools() {
        try {
            analytics.probeTrends();
        } catch (DataAccessException unavailable) {
            return Health.UNAVAILABLE;
        }
        try {
            analytics.probeGoals();
            return Health.READY;
        } catch (DataAccessException unavailable) {
            return Health.TRENDS_ONLY;
        }
    }

    // Share only overlapping checks. Never cache a completed grant check or run SQL under a lock.
    private synchronized FutureTask<Health> currentProbe() {
        if (probe == null || probe.isDone()) probe = new FutureTask<>(this::checkPools);
        return probe;
    }

    @GetMapping("/internal/rollout/ready")
    ResponseEntity<Status> readiness(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token) {
        analytics.authorizeService(token);
        Health health = Health.UNAVAILABLE;
        if (gate.enter()) {
            try {
                var task = currentProbe();
                task.run(); // Only the first caller executes the task.
                health = task.get(1250, TimeUnit.MILLISECONDS);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            } catch (ExecutionException | TimeoutException unavailable) {
                // A failed or late check grants no capabilities.
            } finally {
                gate.leave();
            }
        }
        Status status = gate.status(health == Health.READY);
        return ResponseEntity.status(status.ready() ? 200 : 503)
                .header("X-Analytics-Goals", Boolean.toString(analytics.hasGoals()))
                .header("X-Analytics-Trends", Boolean.toString(!status.draining() && health != Health.UNAVAILABLE))
                .cacheControl(CacheControl.noStore()).body(status);
    }

    @PostMapping("/internal/rollout/drain")
    ResponseEntity<Status> drain(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token) {
        analytics.authorizeService(token);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(gate.drain());
    }
}
