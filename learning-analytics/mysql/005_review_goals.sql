-- Optional Java-owned append-only history. Apply only in an approved MySQL 8 schema.
CREATE TABLE review_goal_revisions (
    thread_id VARCHAR(36) NOT NULL,
    version INT NOT NULL,
    submission_id VARBINARY(64) NOT NULL,
    capacity INT NOT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (thread_id, version),
    UNIQUE KEY uq_goal_submission (thread_id, submission_id),
    CONSTRAINT fk_goal_thread FOREIGN KEY (thread_id) REFERENCES threads(id),
    CONSTRAINT ck_goal_version CHECK (version > 0),
    CONSTRAINT ck_goal_capacity CHECK (capacity >= 0)
) ENGINE=InnoDB;
