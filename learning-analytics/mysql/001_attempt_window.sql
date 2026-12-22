-- Optional MySQL 8 change after core Alembic d5e6f7a8b9c0. Apply once, in a maintenance window.
ALTER TABLE learner_attempts MODIFY COLUMN answered_at DOUBLE NOT NULL;
CREATE INDEX ix_attempt_window ON learner_attempts
  (thread_id, attribution_status, profile_applied, answered_at, domain, correct);
