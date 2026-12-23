SELECT g.version, g.capacity, FLOOR(UNIX_TIMESTAMP(g.created_at)) AS changed_at
FROM threads t
LEFT JOIN review_goal_revisions g ON g.thread_id = t.id AND g.version < ?
WHERE t.id = ? AND CAST(t.id AS BINARY) = CAST(? AS BINARY)
  AND CAST(t.owner_user_id AS BINARY) = CAST(? AS BINARY)
ORDER BY g.version DESC
LIMIT ?
