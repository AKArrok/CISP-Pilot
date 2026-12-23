SELECT CASE WHEN c.due <= :now THEN -1 ELSE FLOOR((c.due - :start) / 86400) END AS day_no,
       COUNT(c.question_id) AS cards
FROM owned t LEFT JOIN eligible c ON c.due < :end
GROUP BY day_no
