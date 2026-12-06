"""Direct tests for storage.request_traces: bounded writes, ownership reads."""
import time
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine

from storage import db, request_traces
from storage.models import Base, Thread, User


@pytest.fixture()
def traces_db(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'traces.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    db.override_engine(engine)
    with db.session() as session:
        session.add(User(id="user-1", username="owner", password_hash="x",
                         created_at=datetime(2026, 1, 1, tzinfo=timezone.utc).replace(tzinfo=None)))
        session.add(User(id="user-2", username="other", password_hash="x",
                         created_at=datetime(2026, 1, 1, tzinfo=timezone.utc).replace(tzinfo=None)))
        session.add(Thread(id="thread-1", owner_user_id="user-1",
                            created_at=datetime(2026, 1, 1).replace(tzinfo=None)))
        session.commit()
    yield engine
    engine.dispose()


def _request_id() -> str:
    return str(uuid4())


def test_create_round_trips_payload_verbatim(traces_db):
    request_id = _request_id()
    trace = {"steps": [{"name": "retrieve", "ms": 12.5}], "observation_deadline_at": time.time() + 60}
    record = request_traces.create(request_id, "thread-1", trace)
    assert record["request_id"] == request_id
    assert record["status"] == "running"
    assert record["trace"] == trace
    assert record["created_at"] == pytest.approx(record["updated_at"])


def test_create_rejects_non_canonical_or_invalid_uuid(traces_db):
    with pytest.raises(ValueError, match="canonical UUID"):
        request_traces.create(_request_id().upper(), "thread-1", {})
    with pytest.raises(ValueError):
        request_traces.create("not-a-uuid", "thread-1", {})


def test_create_rejects_unknown_thread(traces_db):
    with pytest.raises(ValueError, match="unknown thread"):
        request_traces.create(_request_id(), "thread-missing", {})


@pytest.mark.parametrize("status", ["invalid", "RUNNING", ""])
def test_create_rejects_invalid_status(traces_db, status):
    with pytest.raises(ValueError, match="invalid request trace status"):
        request_traces.create(_request_id(), "thread-1", {}, status=status)


def test_create_rejects_non_object_trace(traces_db):
    with pytest.raises(ValueError, match="must be an object"):
        request_traces.create(_request_id(), "thread-1", ["not", "an", "object"])


def test_create_rejects_payload_over_byte_limit(traces_db):
    oversized = {"blob": "x" * (request_traces.MAX_TRACE_BYTES + 1)}
    with pytest.raises(ValueError, match="byte limit"):
        request_traces.create(_request_id(), "thread-1", oversized)


def test_create_rejects_nan_in_trace(traces_db):
    # allow_nan=False: NaN/Infinity must fail loudly instead of corrupting JSON.
    with pytest.raises(ValueError, match="Out of range float"):
        request_traces.create(_request_id(), "thread-1", {"value": float("nan")})


def test_update_replaces_status_and_trace(traces_db):
    request_id = _request_id()
    request_traces.create(request_id, "thread-1", {"v": 1})
    assert request_traces.update(request_id, {"v": 2, "done": True}, status="completed") is True
    record = request_traces.get(request_id, owner_user_id="user-1")
    assert record["status"] == "completed"
    assert record["trace"] == {"v": 2, "done": True}


def test_update_unknown_request_id_returns_false(traces_db):
    assert request_traces.update(_request_id(), {}, status="failed") is False


def test_get_enforces_thread_ownership(traces_db):
    request_id = _request_id()
    request_traces.create(request_id, "thread-1", {"secret": "owned"})
    assert request_traces.get(request_id, owner_user_id="user-1") is not None
    assert request_traces.get(request_id, owner_user_id="user-2") is None


def test_recovery_state_terminal_status_short_circuits(traces_db):
    record = {"status": "completed", "trace": {}, "created_at": time.time()}
    state = request_traces.recovery_state(record)
    assert state["state"] == "recorded_terminal"
    assert state["execution_stopped"] is None


def test_recovery_state_within_observation_window(traces_db):
    record = {
        "status": "running",
        "trace": {"observation_deadline_at": time.time() + 60},
        "created_at": time.time() - 1,
    }
    state = request_traces.recovery_state(record)
    assert state["state"] == "awaiting_observation"
    assert state["reason"] == "within_observation_window"


@pytest.mark.parametrize("deadline, reason", [
    (None, "deadline_unavailable"),
    ("not-a-number", "deadline_unavailable"),
    (0, "deadline_unavailable"),
    (float("inf"), "deadline_unavailable"),
    (-1, "deadline_unavailable"),
])
def test_recovery_state_invalid_deadline_is_unconfirmed(traces_db, deadline, reason):
    record = {"status": "running", "trace": {"observation_deadline_at": deadline},
              "created_at": time.time()}
    state = request_traces.recovery_state(record)
    assert state["state"] == "unconfirmed"
    assert state["reason"] == reason
    assert state["next_action"] == "refresh_history_before_retry"


def test_recovery_state_elapsed_deadline_is_unconfirmed(traces_db):
    record = {
        "status": "running",
        "trace": {"observation_deadline_at": time.time() - 1},
        "created_at": time.time() - 10,
    }
    state = request_traces.recovery_state(record)
    assert state["state"] == "unconfirmed"
    assert state["reason"] == "observation_deadline_elapsed"


def test_recovery_state_clock_before_record_is_detected(traces_db):
    record = {
        "status": "running",
        "trace": {"observation_deadline_at": time.time() + 60},
        "created_at": time.time() + 3600,  # record timestamped in the future
    }
    state = request_traces.recovery_state(record)
    assert state["state"] == "unconfirmed"
    assert state["reason"] == "clock_before_record"
