package com.cisp.analytics;

import java.util.List;
import java.util.Optional;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import jakarta.annotation.PreDestroy;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.JdbcTransactionManager;
import org.springframework.stereotype.Service;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

/** The only Java write model. No UPDATE or DELETE grants are needed for this table. */
@Service
@ConditionalOnProperty(name = {"analytics.review-enabled", "analytics.goals-enabled"}, havingValue = "true")
class ReviewGoals {
    record Goal(int version, int capacity) {}
    record Change(Integer expectedVersion, Integer capacity, String submissionId) {
        boolean valid() {
            return expectedVersion != null && expectedVersion >= 0 && expectedVersion < Integer.MAX_VALUE
                    && capacity != null && capacity >= 0 && submissionId != null
                    && submissionId.matches("[A-Za-z0-9_-]{1,64}");
        }

        Goal next() {
            return new Goal(expectedVersion + 1, capacity);
        }
    }

    static class Conflict extends RuntimeException {}
    static class NotOwned extends RuntimeException {}

    private final HikariDataSource pool;
    private final JdbcTemplate jdbc;
    private final TransactionTemplate transaction;

    ReviewGoals(@Value("${spring.datasource.url}") String url,
                @Value("${spring.datasource.username}") String reader,
                @Value("${analytics.goal-user}") String writer,
                @Value("${analytics.goal-password}") String password) {
        if (writer.isBlank() || password.isBlank() || reader.equals(writer)) {
            throw new IllegalArgumentException("A separate goal writer is required");
        }
        var config = new HikariConfig();
        config.setPoolName("review-goals");
        config.setJdbcUrl(url);
        config.setUsername(writer);
        config.setPassword(password);
        config.setMaximumPoolSize(2);
        config.setMinimumIdle(0);
        config.setConnectionTimeout(1000);
        config.addDataSourceProperty("connectTimeout", 1000);
        config.addDataSourceProperty("socketTimeout", 2500);
        // Keep the read-only service available while the optional writer is unavailable.
        config.setInitializationFailTimeout(-1);
        pool = new HikariDataSource(config);
        jdbc = new JdbcTemplate(pool);
        jdbc.setQueryTimeout(2);
        transaction = new TransactionTemplate(new JdbcTransactionManager(pool));
        transaction.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        transaction.setTimeout(3);
    }

    @PreDestroy
    void close() {
        pool.close();
    }

    Goal current(String owner, String thread) {
        List<Goal> rows = jdbc.query("""
                SELECT g.version, g.capacity FROM threads t
                LEFT JOIN review_goal_revisions g ON g.thread_id = t.id
                WHERE t.id = ? AND CAST(t.id AS BINARY) = CAST(? AS BINARY)
                  AND CAST(t.owner_user_id AS BINARY) = CAST(? AS BINARY)
                ORDER BY g.version DESC LIMIT 1
                """, (rs, i) -> new Goal(rs.getInt(1), rs.getInt(2)), thread, thread, owner);
        // For an owned thread without a goal, JDBC maps both nulls to zero.
        if (rows.isEmpty()) throw new NotOwned();
        return rows.getFirst();
    }

    Goal save(String owner, String thread, Change change) {
        if (!change.valid()) throw new IllegalArgumentException("Invalid goal");
        try {
            return transaction.execute(status -> {
                lockOwner(owner, thread);
                // At READ COMMITTED the receipt must be read after the version:
                // an identical writer may have committed between the two reads.
                int latest = current(owner, thread).version();
                var existing = receipt(thread, change);
                if (existing.isPresent()) return existing.get();
                if (latest != change.expectedVersion()) throw new Conflict();
                Goal result = change.next();
                jdbc.update("""
                        INSERT INTO review_goal_revisions (thread_id, version, submission_id, capacity)
                        VALUES (?, ?, ?, ?)
                        """, thread, result.version(), change.submissionId(), result.capacity());
                return result;
            });
        } catch (DuplicateKeyException raced) {
            // Resolve against the committed winner in a fresh transaction, never retry the write.
            return transaction.execute(status -> {
                lockOwner(owner, thread);
                return receipt(thread, change).orElseThrow(Conflict::new);
            });
        }
    }

    private void lockOwner(String owner, String thread) {
        var rows = jdbc.queryForList("""
                SELECT id FROM threads WHERE id = ? AND CAST(id AS BINARY) = CAST(? AS BINARY)
                  AND CAST(owner_user_id AS BINARY) = CAST(? AS BINARY) FOR SHARE
                """, String.class, thread, thread, owner);
        if (rows.isEmpty()) throw new NotOwned();
    }

    private Optional<Goal> receipt(String thread, Change change) {
        var rows = jdbc.query("""
                SELECT version, capacity FROM review_goal_revisions
                WHERE thread_id = ? AND submission_id = ?
                """, (rs, i) -> new Goal(rs.getInt(1), rs.getInt(2)), thread, change.submissionId());
        if (rows.isEmpty()) return Optional.empty();
        if (!rows.getFirst().equals(change.next())) throw new Conflict();
        return Optional.of(rows.getFirst());
    }
}
