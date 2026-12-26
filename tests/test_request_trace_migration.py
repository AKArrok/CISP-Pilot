"""Trace migrations and ownership use only isolated SQLite databases."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from storage import db, repos, request_traces
from storage.models import Base

ROOT = Path(__file__).resolve().parents[1]


def migrate(path, *args, url=None):
    env = {**os.environ, "PYTHONUTF8": "1", "DATABASE_URL": url or f"sqlite:///{path.as_posix()}",
           "CISP_DB_PATH": str(path), "MYSQL_PASSWORD": ""}
    return subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "-m", "alembic", *args], cwd=ROOT,
        env=env, capture_output=True, text=True, timeout=60,
    )


def previous_metadata(path):
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(engine)
    engine.dispose()
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        connection.execute("INSERT INTO alembic_version VALUES ('c4d5e6f7a8b9')")


def test_previous_head_adds_empty_traces_without_adopting_history(tmp_path):
    path = tmp_path / "previous.db"
    previous_metadata(path)
    with sqlite3.connect(path) as connection:
        connection.execute("DROP TABLE request_traces")
        connection.execute("""INSERT INTO conversations (thread_id, role, content, created_at)
            VALUES ('legacy-thread', 'user', 'historical conversation', 1)""")
    result = migrate(path, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == db.SCHEMA_HEAD
        assert connection.execute("SELECT count(*) FROM request_traces").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM threads").fetchone()[0] == 0
        assert connection.execute("SELECT thread_id, content FROM conversations").fetchone() == (
            "legacy-thread", "historical conversation",
        )
        assert any(row[2:5] == ("threads", "thread_id", "id")
                   for row in connection.execute("PRAGMA foreign_key_list(request_traces)"))


def test_latest_metadata_is_accepted_and_downgrade_preserves_conversation(tmp_path):
    path = tmp_path / "latest.db"
    previous_metadata(path)
    with sqlite3.connect(path) as connection:
        connection.execute("""INSERT INTO conversations (thread_id, role, content, created_at)
            VALUES ('legacy', 'user', 'keep', 1)""")
    result = migrate(path, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr
    result = migrate(path, "downgrade", "c4d5e6f7a8b9")
    assert result.returncode == 0, result.stdout + result.stderr
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "c4d5e6f7a8b9"
        assert connection.execute("SELECT content FROM conversations").fetchone()[0] == "keep"
        assert connection.execute("SELECT name FROM sqlite_master WHERE name='request_traces'").fetchone() is None


def test_fresh_sqlite_migrates_to_trace_head(tmp_path):
    path = tmp_path / "fresh.db"
    result = migrate(path, "upgrade", "head")
    assert result.returncode == 0, result.stdout + result.stderr
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == db.SCHEMA_HEAD
        assert connection.execute("SELECT count(*) FROM request_traces").fetchone()[0] == 0


@pytest.mark.parametrize("damage", ["columns", "foreign_key", "index"])
def test_mismatched_existing_trace_table_is_rejected(tmp_path, damage):
    path = tmp_path / "invalid.db"
    previous_metadata(path)
    with sqlite3.connect(path) as connection:
        if damage == "index":
            connection.execute("DROP INDEX ix_request_traces_thread_id")
        else:
            connection.execute("DROP TABLE request_traces")
            if damage == "columns":
                connection.execute("CREATE TABLE request_traces (request_id TEXT)")
            else:
                connection.execute("""CREATE TABLE request_traces (
                    request_id VARCHAR(36) PRIMARY KEY NOT NULL, thread_id VARCHAR(36) NOT NULL,
                    status VARCHAR(16) NOT NULL, trace_json TEXT NOT NULL,
                    created_at FLOAT NOT NULL, updated_at FLOAT NOT NULL)""")
    result = migrate(path, "upgrade", "head")
    assert result.returncode != 0
    assert "does not match trace schema" in result.stderr
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "c4d5e6f7a8b9"


def test_mysql_offline_trace_ddl_has_case_sensitive_uuid_and_owned_thread(tmp_path):
    result = migrate(tmp_path / "unused.db", "upgrade", "c4d5e6f7a8b9:d5e6f7a8b9c0", "--sql",
                     url="mysql+pymysql://test:test@127.0.0.1/unused")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "request_id VARCHAR(36) COLLATE utf8mb4_bin" in result.stdout
    assert "PRIMARY KEY (request_id)" in result.stdout
    assert "FOREIGN KEY(thread_id) REFERENCES threads (id)" in result.stdout
    assert "CREATE INDEX ix_request_traces_thread_id" in result.stdout
    assert not (tmp_path / "unused.db").exists()


@pytest.fixture
def trace_db(tmp_path, monkeypatch):
    path = tmp_path / "traces.db"
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(db, "session", sessionmaker(bind=engine, expire_on_commit=False))
    yield path
    engine.dispose()


def owned_thread(username):
    user = repos.create_user(username, f"fixture:{username}")
    thread = repos.create_thread(user["id"])
    return user["id"], thread["id"]


def test_trace_updates_preserve_identity_and_reopen_from_sql(trace_db, monkeypatch):
    owner, thread = owned_thread("alice")
    request_id = str(uuid4())
    monkeypatch.setattr(request_traces.time, "time", lambda: 100.0)
    original = request_traces.create(request_id, thread, {"stages": [], "tokens": None})
    assert original["status"] == "running"
    assert original["created_at"] == original["updated_at"] == 100.0
    monkeypatch.setattr(request_traces.time, "time", lambda: 200.0)
    payload = {"stages": [{"stage": "conversation_commit", "outcome": "confirmed"}], "tokens": None}
    assert request_traces.update(request_id, payload, status="completed") is True
    assert request_traces.update(str(uuid4()), {}, status="failed") is False
    engine = create_engine(f"sqlite:///{trace_db.as_posix()}")
    monkeypatch.setattr(db, "session", sessionmaker(bind=engine, expire_on_commit=False))
    try:
        observed = request_traces.get(request_id, owner_user_id=owner)
        assert observed == {**original, "status": "completed", "trace": payload, "updated_at": 200.0}
    finally:
        engine.dispose()


def test_owner_join_excludes_other_missing_and_legacy_requests_before_decode(trace_db):
    alice, alice_thread = owned_thread("alice")
    bob, bob_thread = owned_thread("bob")
    alice_id, bob_id, legacy_id = (str(uuid4()) for _ in range(3))
    request_traces.create(alice_id, alice_thread, {"owner": "alice"})
    request_traces.create(bob_id, bob_thread, {"owner": "bob"})
    # Deliberately corrupt unauthorized payloads: reads must filter in SQL before decoding.
    with sqlite3.connect(trace_db) as connection:
        connection.execute("UPDATE request_traces SET trace_json='not-json' WHERE request_id=?", (bob_id,))
        connection.execute("""INSERT INTO request_traces
            (request_id, thread_id, status, trace_json, created_at, updated_at)
            VALUES (?, 'legacy-unowned', 'failed', 'not-json', 1, 1)""", (legacy_id,))
    assert request_traces.get(alice_id, owner_user_id=alice)["trace"] == {"owner": "alice"}
    for request_id in (bob_id, legacy_id, str(uuid4()), "legacy-localstorage-id"):
        assert request_traces.get(request_id, owner_user_id=alice) is None
    assert request_traces.get(alice_id, owner_user_id=bob) is None
    assert request_traces.get(alice_id, owner_user_id="missing") is None
    with pytest.raises(ValueError, match="unknown thread"):
        request_traces.create(str(uuid4()), "legacy-unowned", {})


def test_trace_bounds_count_utf8_bytes_and_reject_without_mutating(trace_db):
    owner, thread = owned_thread("alice")
    request_id = str(uuid4())
    request_traces.create(request_id, thread, {"old": True})
    max_ascii = "x" * (request_traces.MAX_TRACE_BYTES - len('{"x":""}'))
    assert request_traces.update(request_id, {"x": max_ascii}, status="cancelled") is True
    saved = request_traces.get(request_id, owner_user_id=owner)
    for payload in ({"x": max_ascii + "x"}, {"x": "中" * 22_000}, {"x": float("nan")}, []):
        with pytest.raises(ValueError):
            request_traces.update(request_id, payload, status="failed")
        assert request_traces.get(request_id, owner_user_id=owner) == saved
    with pytest.raises(ValueError, match="status"):
        request_traces.update(request_id, {}, status="invalid")
    with pytest.raises(ValueError):
        request_traces.create("not-a-uuid", thread, {})
    with pytest.raises(ValueError, match="canonical UUID"):
        request_traces.create(request_id.upper(), thread, {})
    with pytest.raises(IntegrityError):
        request_traces.create(request_id, thread, {"duplicate": True})
    assert request_traces.get(request_id, owner_user_id=owner) == saved
