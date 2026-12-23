WITH owned AS (
    SELECT id FROM threads
    WHERE id = :thread AND CAST(id AS BINARY) = CAST(:thread AS BINARY)
      AND CAST(owner_user_id AS BINARY) = CAST(:owner AS BINARY)
), pending AS (
    SELECT DISTINCT CAST(p.question_id AS BINARY) AS question_key
    FROM owned t
    JOIN review_pending_questions p
      ON p.thread_id = :thread AND CAST(p.thread_id AS BINARY) = CAST(t.id AS BINARY)
), ranked AS (
    SELECT c.question_id, c.domain, c.due, c.lapses,
           ROW_NUMBER() OVER (
               PARTITION BY CAST(c.domain AS BINARY)
               ORDER BY c.due, c.lapses DESC, CAST(c.question_id AS BINARY)
           ) AS position_in_domain
    FROM owned t
    JOIN review_candidates c
      ON c.thread_id = :thread AND CAST(c.thread_id AS BINARY) = CAST(t.id AS BINARY)
    LEFT JOIN pending b ON b.question_key = CAST(c.question_id AS BINARY)
    WHERE c.due <= :now AND b.question_key IS NULL
)
SELECT r.question_id, r.domain, r.due, r.lapses
FROM owned t LEFT JOIN ranked r ON r.position_in_domain <= :batchSize
