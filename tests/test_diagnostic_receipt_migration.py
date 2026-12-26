"""Diagnostic receipt upgrades preserve historical evidence without adoption."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine

from storage import db
from storage.models import Base

ROOT = Path(__file__).resolve().parents[1]


def migrate(path, *args, url=None):
    env = {**os.environ, "PYTHONUTF8": "1", "DATABASE_URL": url or f"sqlite:///{path.as_posix()}"}
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "alembic", *args], cwd=ROOT,
        env=env, capture_output=True, text=True, timeout=60,
    )


def previous_metadata(path):
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    engine.dispose()
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        connection.execute("INSERT INTO alembic_version VALUES ('b3c4d5e6f7a8')")


def test_previous_head_upgrade_does_not_adopt_or_backfill_history(tmp_path):
    path = tmp_path / "previous.db"
    previous_metadata(path)
    with sqlite3.connect(path) as connection:
        connection.execute("DROP TABLE diagnostic_start_receipts")
        connection.execute("DROP TABLE diagnostic_answer_receipts")
        connection.execute("ALTER TABLE diagnostic_sessions DROP COLUMN report_json")
        connection.execute("""INSERT INTO diagnostic_sessions
            (id,thread_id,status,selected_domains,self_report,question_ids,responses,max_questions,created_at,updated_at)
            VALUES ('old','history','completed','[]','{}','["old-q"]','[{"question_id":"old-q"}]',6,1,1)""")
    result = migrate(path, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == db.SCHEMA_HEAD
        assert connection.execute("SELECT count(*) FROM diagnostic_start_receipts").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM diagnostic_answer_receipts").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM diagnostic_events").fetchone()[0] == 0
        assert connection.execute("SELECT status, responses, report_json FROM diagnostic_sessions").fetchone() == (
            "completed", '[{"question_id":"old-q"}]', None,
        )


def test_latest_metadata_is_accepted_at_previous_head(tmp_path):
    path = tmp_path / "latest.db"
    previous_metadata(path)
    result = migrate(path, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr


def test_mismatched_existing_receipt_schema_is_rejected(tmp_path):
    path = tmp_path / "invalid.db"
    previous_metadata(path)
    with sqlite3.connect(path) as connection:
        connection.execute("DROP TABLE diagnostic_answer_receipts")
        connection.execute("CREATE TABLE diagnostic_answer_receipts (session_id TEXT, question_id TEXT)")
    result = migrate(path, "upgrade", "head")
    assert result.returncode != 0
    assert "does not match diagnostic schema" in result.stderr


def test_mysql_offline_ddl_has_case_sensitive_keys_and_nullable_report(tmp_path):
    result = migrate(tmp_path / "unused.db", "upgrade", "b3c4d5e6f7a8:c4d5e6f7a8b9", "--sql",
                     url="mysql+pymysql://test:test@127.0.0.1/unused")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ADD COLUMN report_json TEXT" in result.stdout
    assert "start_id VARCHAR(128) COLLATE utf8mb4_bin" in result.stdout
    assert "question_id VARCHAR(64) COLLATE utf8mb4_bin" in result.stdout
    assert "PRIMARY KEY (thread_id, start_id)" in result.stdout
    assert "PRIMARY KEY (session_id, question_id)" in result.stdout
