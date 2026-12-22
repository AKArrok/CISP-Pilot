SELECT FLOOR((a.answered_at - :start) / 86400) AS day_no,
       a.domain, COUNT(a.domain) AS attempts, COALESCE(SUM(a.correct), 0) AS hits
FROM threads t
LEFT JOIN learner_attempts a
  ON a.thread_id = :thread AND CAST(a.thread_id AS BINARY) = CAST(t.id AS BINARY)
 AND a.attribution_status = 'confirmed' AND a.profile_applied = 1
 AND a.answered_at >= :start AND a.answered_at < :end
 AND a.domain IS NOT NULL
WHERE t.id = :thread AND CAST(t.id AS BINARY) = CAST(:thread AS BINARY)
  AND CAST(t.owner_user_id AS BINARY) = CAST(:owner AS BINARY)
GROUP BY day_no, a.domain
