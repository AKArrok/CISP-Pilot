package com.cisp.analytics;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Optional;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import jakarta.annotation.PreDestroy;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.io.ClassPathResource;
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
    private static final String INSERT_REVISION = """
            INSERT INTO review_goal_revisions (thread_id, version, submission_id, capacity)
            VALUES (?, ?, ?, ?)
            """;
    static final int PAGE_SIZE = 5;
    static final int MAX_CAPACITY = 10_000;
    static final int DEFAULT_POOL_SIZE = 2;
    static final long FIRST = 1L + Integer.MAX_VALUE;
    record Goal(int version, int capacity) {}
    record Revision(int version, int capacity, long changedAt) {}
    record History(List<Revision> items, Integer nextBefore) {}
    record Change(Integer expectedVersion, Integer capacity, String submissionId) {
        boolean valid() {
            return expectedVersion != null && expectedVersion >= 0 && expectedVersion < Integer.MAX_VALUE
                    && capacity != null && capacity >= 0 && capacity <= MAX_CAPACITY && submissionId != null
                    && submissionId.matches("[A-Za-z0-9_-]{1,64}");
        }

        Goal next() {
            return new Goal(expectedVersion + 1, capacity);
        }
    }

    static class Conflict extends RuntimeException {}
    static class NotOwned extends RuntimeException {}

    record PoolStatus(int limit, int active, int idle, int waitingForConnection,
                      int queued, long rejectedReads, long rejectedWrites) {}

    private final int poolSize;
    private final GoalAdmission admission;
    private final HikariDataSource pool;
    private final JdbcTemplate jdbc;
    private final TransactionTemplate transaction;
    private final String historySql;

    ReviewGoals(String url, String reader, String writer, String password) throws IOException {
        this(url, reader, writer, password, DEFAULT_POOL_SIZE);
    }

    @Autowired
    ReviewGoals(@Value("${spring.datasource.url}") String url,
                @Value("${spring.datasource.username}") String reader,
                @Value("${analytics.goal-user}") String writer,
                @Value("${analytics.goal-password}") String password,
                @Value("${analytics.goal-pool-size:2}") int poolSize) throws IOException {
        if (writer.isBlank() || password.isBlank() || reader.equals(writer)) {
            throw new IllegalArgumentException("A separate goal writer is required");
        }
        if (poolSize < 1 || poolSize > 32) {
            throw new IllegalArgumentException("Goal pool size must be between 1 and 32");
        }
        this.poolSize = poolSize;
        this.admission = new GoalAdmission(poolSize, 300);
        historySql = new ClassPathResource("goal-history.sql").getContentAsString(StandardCharsets.UTF_8);
        var config = new HikariConfig();
        config.setPoolName("review-goals");
        config.setJdbcUrl(url);
        config.setUsername(writer);
        config.setPassword(password);
        config.setMaximumPoolSize(poolSize);
        // Bound server-side waits even if a JDBC socket is closed during the statement.
        config.setConnectionInitSql("SET SESSION innodb_lock_wait_timeout=1, SESSION lock_wait_timeout=1");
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

    void probe() {
        admission.read(() -> {
            jdbc.queryForList("""
                    SELECT g.version, g.capacity, g.created_at, g.submission_id, t.owner_user_id
                    FROM review_goal_revisions g JOIN threads t ON t.id = g.thread_id
                    WHERE 1 = 0
                    """);
            // Plain EXPLAIN checks the actual INSERT column grants without creating a revision.
            return jdbc.queryForList("EXPLAIN " + INSERT_REVISION, "probe", 1, "probe", 0);
        });
    }

    PoolStatus poolStatus() {
        var stats = pool.getHikariPoolMXBean();
        return new PoolStatus(poolSize, stats.getActiveConnections(), stats.getIdleConnections(),
                stats.getThreadsAwaitingConnection(), admission.queued(),
                admission.readRejections(), admission.writeRejections());
    }

    Goal current(String owner, String thread) {
        return admission.read(() -> latest(owner, thread));
    }

    private Goal latest(String owner, String thread) {
        var rows = read(owner, thread, FIRST, 1);
        if (rows.isEmpty()) return new Goal(0, 0);
        var latest = rows.getFirst();
        return new Goal(latest.version(), latest.capacity());
    }

    History history(String owner, String thread, long before) {
        return admission.read(() -> page(read(owner, thread, before, PAGE_SIZE + 1)));
    }

    static History page(List<Revision> rows) {
        if (rows.size() <= PAGE_SIZE) return new History(List.copyOf(rows), null);
        var items = List.copyOf(rows.subList(0, PAGE_SIZE));
        return new History(items, items.getLast().version());
    }

    private List<Revision> read(String owner, String thread, long before, int limit) {
        var rows = jdbc.query(historySql, (rs, i) ->
                new Revision(rs.getInt(1), rs.getInt(2), rs.getLong(3)),
                before, thread, thread, owner, limit);
        // An outer join forces a filesort on long histories. Check empty pages separately.
        if (rows.isEmpty() && jdbc.queryForList("""
                SELECT id FROM threads WHERE id = ? AND CAST(id AS BINARY) = CAST(? AS BINARY)
                  AND CAST(owner_user_id AS BINARY) = CAST(? AS BINARY)
                """, String.class, thread, thread, owner).isEmpty()) throw new NotOwned();
        return rows;
    }

    Goal save(String owner, String thread, Change change) {
        if (!change.valid()) throw new IllegalArgumentException("Invalid goal");
        return admission.write(() -> persist(owner, thread, change));
    }

    private Goal persist(String owner, String thread, Change change) {
        try {
            return transaction.execute(status -> {
                lockOwner(owner, thread);
                // At READ COMMITTED the receipt must be read after the version:
                // an identical writer may have committed between the two reads.
                // Ownership is already verified by lockOwner; avoid re-joining threads.
                int latest = latestVersion(thread);
                var existing = receipt(thread, change);
                if (existing.isPresent()) return existing.get();
                if (latest != change.expectedVersion()) throw new Conflict();
                Goal result = change.next();
                jdbc.update(INSERT_REVISION, thread, result.version(), change.submissionId(), result.capacity());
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

    private int latestVersion(String thread) {
        var rows = jdbc.query("""
                SELECT version FROM review_goal_revisions
                WHERE thread_id = ?
                ORDER BY version DESC
                LIMIT 1
                """, (rs, i) -> rs.getInt(1), thread);
        return rows.isEmpty() ? 0 : rows.getFirst();
    }

    private void lockOwner(String owner, String thread) {
        // A busy owner row must not tie up both connections. Keep the shared lock
        // on success and surface contention as temporary unavailability, not 409.
        var rows = jdbc.queryForList("""
                SELECT id FROM threads WHERE id = ? AND CAST(id AS BINARY) = CAST(? AS BINARY)
                  AND CAST(owner_user_id AS BINARY) = CAST(? AS BINARY) FOR SHARE NOWAIT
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
