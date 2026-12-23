-- Keep the full evidence JSON private. Deduplicate after restricting to the owned thread.
CREATE ALGORITHM=MERGE SQL SECURITY DEFINER VIEW review_pending_questions AS
SELECT h.thread_id, j.question_id
FROM calibration_hypotheses h
JOIN JSON_TABLE(
    IF(JSON_VALID(h.evidence_json), h.evidence_json, '[]'),
    '$[*]' COLUMNS (question_id VARCHAR(255) PATH '$.question_id' NULL ON ERROR)
) AS j ON TRUE
WHERE h.status = 'pending' AND CHAR_LENGTH(j.question_id) BETWEEN 1 AND 64;
