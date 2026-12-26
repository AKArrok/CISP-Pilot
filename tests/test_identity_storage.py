"""Identity storage uses isolated SQLite databases only."""

import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from storage import db, repos
from storage.models import Base


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def identity_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'identity.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(db, "session", sessionmaker(bind=engine, expire_on_commit=False))
    yield
    engine.dispose()


def test_users_are_unique_and_session_expiry_and_revocation_are_enforced(identity_db):
    alice = repos.create_user("alice", "scrypt:alice")
    assert UUID(alice["id"]).version == 4
    assert repos.get_user(alice["id"]) == alice
    assert repos.get_user_by_username("alice") == alice
    assert repos.get_user_by_username("missing") is None
    assert repos.get_user("missing") is None
    with pytest.raises(IntegrityError):
        repos.create_user("alice", "scrypt:other")

    now = datetime(2026, 10, 4, 12)
    future = repos.create_web_session(alice["id"], "a" * 64, now + timedelta(hours=1))
    assert future["user_id"] == alice["id"]
    assert "token_hash" not in future
    assert repos.get_active_session_user("a" * 64, now=now) == alice
    assert repos.get_active_session_user("a" * 64, now=now + timedelta(hours=1)) is None
    with pytest.raises(IntegrityError):
        repos.create_web_session(alice["id"], "a" * 64, now + timedelta(days=1))

    repos.create_web_session(alice["id"], "b" * 64, now - timedelta(seconds=1))
    assert repos.get_active_session_user("b" * 64, now=now) is None
    assert repos.revoke_web_session("a" * 64, now=now) is True
    assert repos.revoke_web_session("a" * 64, now=now) is False
    assert repos.revoke_web_session("missing", now=now) is False
    assert repos.get_active_session_user("a" * 64, now=now) is None


def test_threads_have_generated_ids_and_stay_with_owner(identity_db):
    alice = repos.create_user("alice", "scrypt:alice")
    bob = repos.create_user("bob", "scrypt:bob")
    first = repos.create_thread(alice["id"])
    second = repos.create_thread(alice["id"])
    other = repos.create_thread(bob["id"])

    assert UUID(first["id"]).version == 4
    assert len({first["id"], second["id"], other["id"]}) == 3
    assert repos.get_thread_owner(first["id"]) == alice["id"]
    assert repos.get_thread_owner(other["id"]) == bob["id"]
    assert repos.get_thread_owner("legacy-localstorage-id") is None
    assert {row["id"] for row in repos.list_user_threads(alice["id"])} == {
        first["id"], second["id"],
    }
    assert [row["id"] for row in repos.list_user_threads(bob["id"])] == [other["id"]]
    with pytest.raises(ValueError, match="unknown user"):
        repos.create_thread("unknown")
    with pytest.raises(ValueError, match="unknown user"):
        repos.create_web_session("unknown", "c" * 64, datetime(2026, 10, 5))


def _migration_result(path: Path, revision: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{path.as_posix()}"
    env["CISP_DB_PATH"] = str(path)
    return subprocess.run(
        [sys.executable, "-B", "-m", "alembic", "upgrade", revision],
        cwd=ROOT, env=env, capture_output=True, text=True, check=False,
    )


def _migrate(path: Path, revision: str) -> None:
    result = _migration_result(path, revision)
    assert result.returncode == 0, result.stdout + result.stderr


def test_identity_migration_preserves_legacy_threads_without_claiming_them(tmp_path):
    path = tmp_path / "legacy.sqlite"
    _migrate(path, "f1a2b3c4d5e6")
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO learner_attempts (thread_id, question_id, question_source, "
            "choice, correct, answered_at, attribution_status, profile_applied) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("legacy-localstorage-id", "q1", "fixture", "A", 1, 1.0, "confirmed", 1),
        )
        # The initial migration imports current ORM metadata on a fresh database.
        # Remove future tables to model an actual database at the old revision.
        connection.execute("DROP TABLE threads")
        connection.execute("DROP TABLE web_sessions")
        connection.execute("DROP TABLE users")

    _migrate(path, "head")
    with sqlite3.connect(path) as connection:
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        legacy = connection.execute("SELECT thread_id FROM learner_attempts").fetchone()[0]
        owned = connection.execute("SELECT COUNT(*) FROM threads").fetchone()[0]
        session_fks = connection.execute("PRAGMA foreign_key_list(web_sessions)").fetchall()
        thread_fks = connection.execute("PRAGMA foreign_key_list(threads)").fetchall()
    assert revision == db.SCHEMA_HEAD
    assert legacy == "legacy-localstorage-id"
    assert owned == 0
    assert any(row[2:5] == ("users", "user_id", "id") for row in session_fks)
    assert any(row[2:5] == ("users", "owner_user_id", "id") for row in thread_fks)


def test_identity_migration_builds_fresh_sqlite(tmp_path):
    path = tmp_path / "fresh.sqlite"
    _migrate(path, "head")
    with sqlite3.connect(path) as connection:
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert set(Base.metadata.tables) <= tables


def test_identity_migration_refuses_inconsistent_existing_table(tmp_path):
    path = tmp_path / "inconsistent.sqlite"
    _migrate(path, "f1a2b3c4d5e6")
    with sqlite3.connect(path) as connection:
        connection.execute("DROP TABLE threads")
        connection.execute("DROP TABLE web_sessions")
        connection.execute("DROP TABLE users")
        connection.execute(
            "CREATE TABLE users (id VARCHAR(36) PRIMARY KEY NOT NULL, "
            "username VARCHAR(255) UNIQUE NOT NULL, "
            "password_hash VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL)"
        )
    result = _migration_result(path, "head")
    assert result.returncode != 0
    assert "Existing users.password_hash does not match identity schema" in result.stderr
    with sqlite3.connect(path) as connection:
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert "web_sessions" not in tables
    assert "threads" not in tables


def test_identity_migration_compiles_mysql_offline_ddl():
    env = os.environ.copy()
    env["DATABASE_URL"] = "mysql+pymysql://user@localhost/cisp_qa"
    result = subprocess.run(
        [sys.executable, "-B", "-m", "alembic", "upgrade",
         "f1a2b3c4d5e6:a2b3c4d5e6f7", "--sql"],
        cwd=ROOT, env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CREATE TABLE users" in result.stdout
    assert "CREATE TABLE web_sessions" in result.stdout
    assert "CREATE TABLE threads" in result.stdout
