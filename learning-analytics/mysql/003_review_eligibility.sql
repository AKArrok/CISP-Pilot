-- Install as a dedicated, read-only view owner on a provisioned MySQL 8 database.
-- Only the five projected columns are needed by the analytics reader.
CREATE ALGORITHM=MERGE SQL SECURITY DEFINER VIEW review_eligible_cards AS
SELECT c.thread_id, c.question_id, c.domain, c.due, c.lapses
FROM learner_review_cards c
JOIN questions q
  ON q.id = c.question_id AND CAST(q.id AS BINARY) = CAST(c.question_id AS BINARY)
LEFT JOIN question_attributions a
  ON a.question_id = c.question_id AND CAST(a.question_id AS BINARY) = CAST(c.question_id AS BINARY)
WHERE c.domain IS NOT NULL AND c.domain <> ''
  AND q.needs_review = 0 AND (q.dup_of IS NULL OR q.dup_of = '')
  AND (
    CAST(a.attribution_status AS BINARY) = 'confirmed'
    OR EXISTS (
      SELECT 1 FROM question_attribution_corrections x
      WHERE x.thread_id = c.thread_id AND x.question_id = c.question_id
        AND CAST(x.thread_id AS BINARY) = CAST(c.thread_id AS BINARY)
        AND CAST(x.question_id AS BINARY) = CAST(c.question_id AS BINARY)
    )
    OR (a.question_id IS NULL AND EXISTS (
      -- Match the legacy fallback only when no attribution snapshot exists.
      SELECT 1 FROM question_knowledge_points t
      JOIN knowledge_points p ON p.id = t.knowledge_point_id
      WHERE t.question_id = c.question_id AND CAST(t.question_id AS BINARY) = CAST(c.question_id AS BINARY)
        AND t.is_primary = 1 AND (t.tag_source <> 'heuristic' OR p.status = 'active')
      HAVING COUNT(*) = 1 AND MAX(t.tag_source) <> 'heuristic'
    ))
  )
  AND NOT EXISTS (
    SELECT 1 FROM calibration_hypotheses h
    WHERE h.thread_id = c.thread_id AND CAST(h.thread_id AS BINARY) = CAST(c.thread_id AS BINARY)
      AND h.status = 'pending'
      AND JSON_CONTAINS(IF(JSON_VALID(h.evidence_json), h.evidence_json, '[]'),
                        JSON_OBJECT('question_id', c.question_id))
  );
