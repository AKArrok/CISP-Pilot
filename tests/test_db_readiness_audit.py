"""The deployment audit keeps schema/assets and historical replay separate."""

import json
import sqlite3

import pytest

from scripts import audit_db_readiness


@pytest.fixture(autouse=True)
def question_asset(tmp_path, monkeypatch):
    path = tmp_path / "questions.json"
    path.write_text(json.dumps([{"id": "audit-question"}]), encoding="utf-8")
    monkeypatch.setattr(audit_db_readiness.config, "QUESTIONS_PATH", str(path))


def _database(tmp_path, *, exact_column: bool, point_id=None):
    path = tmp_path / "audit.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE alembic_version (version_num TEXT)")
        connection.execute(
            "INSERT INTO alembic_version VALUES (?)", (audit_db_readiness.SCHEMA_HEAD,)
        )
        connection.execute("CREATE TABLE questions (source TEXT)")
        column = ", attribution_point_id TEXT" if exact_column else ""
        connection.execute(
            f"CREATE TABLE learner_attempts (question_id TEXT, profile_applied INTEGER{column})"
        )
        if point_id is not None:
            connection.execute(
                "INSERT INTO learner_attempts VALUES (?, ?, ?)", ("q-1", 1, point_id)
            )
    return path


def test_empty_current_database_has_no_historical_replay_debt(tmp_path, monkeypatch):
    path = _database(tmp_path, exact_column=True)
    observed = []
    monkeypatch.setattr(
        audit_db_readiness, "validate_index",
        lambda **kwargs: observed.append(kwargs),
    )

    report = audit_db_readiness.audit(path)

    assert report["schema_assets"]["ready"] is True
    assert report["historical_replay"] == {
        "ready": True,
        "reason": "no_historical_applied_attempts",
        "applied_attempts": 0,
        "applied_without_precise_point": 0,
    }
    assert observed[0]["active_question_count"] == 1


def test_legacy_applied_attempts_fail_independently_of_schema_assets(
    tmp_path, monkeypatch,
):
    path = _database(tmp_path, exact_column=True)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO learner_attempts VALUES (?, ?, ?)", ("q-1", 1, None)
        )
    monkeypatch.setattr(audit_db_readiness, "validate_index", lambda **_: None)

    report = audit_db_readiness.audit(path)

    assert report["schema_assets"]["ready"] is True
    assert report["historical_replay"]["ready"] is False
    assert report["historical_replay"]["applied_without_precise_point"] == 1


def test_old_schema_cannot_claim_historical_replay(tmp_path, monkeypatch):
    path = _database(tmp_path, exact_column=False)
    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO learner_attempts VALUES (?, ?)", ("q-1", 1))
    monkeypatch.setattr(audit_db_readiness, "validate_index", lambda **_: None)

    report = audit_db_readiness.audit(path)

    assert report["historical_replay"]["ready"] is False
    assert report["historical_replay"]["reason"] == "schema_has_no_attribution_point_id"


def test_precise_points_alone_do_not_prove_aggregate_replay(tmp_path, monkeypatch):
    path = _database(tmp_path, exact_column=True, point_id="kp-1")
    monkeypatch.setattr(audit_db_readiness, "validate_index", lambda **_: None)

    report = audit_db_readiness.audit(path)

    assert report["historical_replay"]["ready"] is None
    assert report["historical_replay"]["reason"] == "aggregate_replay_not_verified"


def test_assets_failure_does_not_change_history_verdict(tmp_path, monkeypatch):
    path = _database(tmp_path, exact_column=True)

    def invalid_assets(**_):
        raise RuntimeError("manifest mismatch")

    monkeypatch.setattr(audit_db_readiness, "validate_index", invalid_assets)

    report = audit_db_readiness.audit(path)

    assert report["schema_assets"]["ready"] is False
    assert report["schema_assets"]["assets_error"] == "manifest mismatch"
    assert report["historical_replay"]["ready"] is True
