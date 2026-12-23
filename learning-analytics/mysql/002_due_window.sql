-- Optional, only for the due-review service. Skip the ALTER when already DOUBLE.
ALTER TABLE learner_review_cards MODIFY COLUMN due DOUBLE NOT NULL;
CREATE INDEX ix_review_due ON learner_review_cards (thread_id, due, domain, lapses);
