package com.cisp.analytics;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.sql.SQLException;
import java.util.Optional;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataAccessException;
import org.springframework.transaction.TransactionException;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
class TrendController {
    private final TrendService service;
    private final byte[] key;

    private final ReviewPlanner planner;
    private final Optional<ReviewGoals> goals;

    TrendController(TrendService service, ReviewPlanner planner, @Value("${analytics.token}") String token,
                    Optional<ReviewGoals> goals) {
        this.goals = goals;
        this.planner = planner;
        if (token.isBlank() || token.length() < 32) throw new IllegalArgumentException("Missing service key");
        this.service = service;
        this.key = token.getBytes(StandardCharsets.UTF_8);
    }

    @GetMapping("/internal/trends")
    ResponseEntity<TrendService.Trend> trends(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token,
            @RequestHeader("X-Owner-Id") String owner,
            @RequestParam String thread, @RequestParam int days) {
        authorize(token, thread);
        if (days != 7 && days != 30) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        var result = service.load(owner, thread, days)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(result);
    }

    @GetMapping("/internal/review")
    ResponseEntity<ReviewPlanner.Plan> review(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token,
            @RequestHeader("X-Owner-Id") String owner,
            @RequestParam String thread,
            @RequestParam(defaultValue = "BALANCED") ReviewPlanner.Order order) {
        authorize(token, thread);
        var plan = planner.load(owner, thread, order)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(plan);
    }

    @GetMapping("/internal/review/outlook")
    ResponseEntity<ReviewOutlook> outlook(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token,
            @RequestHeader("X-Owner-Id") String owner,
            @RequestParam String thread) {
        authorize(token, thread);
        var outlook = planner.outlook(owner, thread)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        if (goals.isPresent()) {
            try {
                outlook = outlook.withGoal(goals.get().current(owner, thread));
            } catch (ReviewGoals.NotOwned missing) {
                throw new ResponseStatusException(HttpStatus.NOT_FOUND);
            } catch (GoalAdmission.Busy busy) {
                // Saturation is counted at admission. The plan is still useful without a goal.
            } catch (DataAccessException unavailable) {
                // A missing goal must never be mistaken for a fresh writable version zero.
                org.slf4j.LoggerFactory.getLogger(TrendController.class)
                        .warn("Goal lookup unavailable: {}", unavailable.getClass().getSimpleName());
            }
        }
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(outlook);
    }

    @GetMapping("/internal/review/goal/history")
    ResponseEntity<ReviewGoals.History> goalHistory(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token,
            @RequestHeader("X-Owner-Id") String owner,
            @RequestParam String thread, @RequestParam(required = false) Integer before) {
        authorize(token, thread);
        if (before != null && before <= 0) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        var store = goals.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        try {
            var history = store.history(owner, thread, before == null ? ReviewGoals.FIRST : before);
            return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(history);
        } catch (ReviewGoals.NotOwned missing) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        }
    }

    @PostMapping("/internal/review/goal")
    ResponseEntity<ReviewGoals.Goal> saveGoal(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token,
            @RequestHeader("X-Owner-Id") String owner,
            @RequestParam String thread, @RequestBody ReviewGoals.Change change) {
        authorize(token, thread);
        var writer = goals.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        if (!change.valid()) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        try {
            var saved = writer.save(owner, thread, change);
            return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(saved);
        } catch (ReviewGoals.Conflict conflict) {
            throw new ResponseStatusException(HttpStatus.CONFLICT);
        } catch (ReviewGoals.NotOwned missing) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        }
    }

    @GetMapping("/internal/review/goal/pool")
    ResponseEntity<ReviewGoals.PoolStatus> goalPool(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token) {
        authorizeService(token);
        var store = goals.orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(store.poolStatus());
    }

    @ExceptionHandler({DataAccessException.class, TransactionException.class})
    ResponseEntity<Void> unavailable(RuntimeException failure) {
        var response = ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                .cacheControl(CacheControl.noStore()).header("Retry-After", "1");
        // A full pool or a contended row says nothing about another JVM's readiness.
        // Hikari can wrap the actual connection failure in a checkout timeout.
        for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
            if (cause instanceof SQLException sql && dependencyFailure(sql)) {
                response.header("X-Analytics-Dependency", "mysql");
                break;
            }
        }
        return response.build();
    }

    private static boolean dependencyFailure(SQLException sql) {
        return switch (sql.getErrorCode()) {
            case 1044, 1045, 1142, 1143 -> true; // Database, login, table or column access denied.
            default -> sql.getSQLState() != null && sql.getSQLState().startsWith("08");
        };
    }

    boolean hasGoals() {
        return goals.isPresent();
    }

    void probeTrends() {
        service.load("", "", 7);
    }

    void probeGoals() {
        goals.ifPresent(ReviewGoals::probe);
    }

    void authorizeService(String token) {
        if (!MessageDigest.isEqual(key, token.getBytes(StandardCharsets.UTF_8))) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN);
        }
    }

    private void authorize(String token, String thread) {
        authorizeService(token);
        if (thread.isBlank() || thread.length() > 64) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
    }
}
