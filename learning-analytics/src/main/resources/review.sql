, ranked AS (
    SELECT c.question_id, c.domain, c.due, c.lapses,
           ROW_NUMBER() OVER (
               PARTITION BY CAST(c.domain AS BINARY)
               ORDER BY c.due, c.lapses DESC, CAST(c.question_id AS BINARY)
           ) AS position_in_domain
    FROM eligible c
    WHERE c.due <= :now
)
SELECT r.question_id, r.domain, r.due, r.lapses
FROM owned t LEFT JOIN ranked r ON r.position_in_domain <= :batchSize
