"""Fresh metadata and older heads migrate to the durable receipt schema."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine

from storage.models import Base
from storage import db

ROOT = Path(__file__).resolve().parents[1]


def migrate(path, *args, url=None):
    env = {**os.environ, "PYTHONUTF8": "1", "DATABASE_URL": url or f"sqlite:///{path.as_posix()}"}
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "alembic", *args], cwd=ROOT,
        capture_output=True, text=True, env=env, timeout=60,
    )


def test_upgrade_previous_head_adds_receipts_without_replaying_history(tmp_path):
    path = tmp_path / "previous.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    engine.dispose()
    with sqlite3.connect(path) as connection:
        connection.execute("DROP TABLE answer_submissions")
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        connection.execute("INSERT INTO alembic_version VALUES ('a2b3c4d5e6f7')")
        connection.execute("""INSERT INTO learner_attempts
            (thread_id,question_id,question_source,choice,correct,answered_at,attribution_status,profile_applied)
            VALUES ('history','old','test','A',0,1,'unverified',0)""")
    result = migrate(path, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == db.SCHEMA_HEAD
        assert connection.execute("SELECT count(*) FROM learner_attempts").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM answer_submissions").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM learner_knowledge_states").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM learner_review_cards").fetchone()[0] == 0


def test_latest_metadata_existing_receipts_are_accepted(tmp_path):
    path = tmp_path / "latest.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    engine.dispose()
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        connection.execute("INSERT INTO alembic_version VALUES ('a2b3c4d5e6f7')")
    result = migrate(path, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr


def test_mismatched_existing_receipt_table_rejects_migration(tmp_path):
    path = tmp_path / "invalid.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        connection.execute("INSERT INTO alembic_version VALUES ('a2b3c4d5e6f7')")
        connection.execute("CREATE TABLE answer_submissions (thread_id TEXT, submission_id TEXT)")
    result = migrate(path, "upgrade", "head")
    assert result.returncode != 0
    assert "does not match receipt schema" in result.stderr


def test_mysql_offline_ddl_uses_binary_submission_key(tmp_path):
    result = migrate(tmp_path / "unused.db", "upgrade", "a2b3c4d5e6f7:b3c4d5e6f7a8", "--sql",
                     url="mysql+pymysql://test:test@127.0.0.1/unused")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "submission_id VARCHAR(128) COLLATE utf8mb4_bin" in result.stdout
    assert "PRIMARY KEY (thread_id, submission_id)" in result.stdout
