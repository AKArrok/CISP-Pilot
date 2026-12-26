"""Expired observations remain unknown without mutating work or adopting threads."""
import asyncio
import json
from uuid import uuid4

import pytest
from sqlalchemy import select

import server
from storage import db, request_traces
from storage.models import RequestTrace
from test_chat_sql_recovery import local_chat as local_chat
from test_http_identity import accounts as accounts


@pytest.mark.parametrize("deadline,reason", [(None, "deadline_unavailable"), (True, "deadline_unavailable"),
    ("123", "deadline_unavailable"), (-1, "deadline_unavailable"), (0, "deadline_unavailable"),
    (10**400, "deadline_unavailable"), (float("nan"), "deadline_unavailable"), (float("inf"), "deadline_unavailable"),
    (100, "observation_deadline_elapsed"), (99, "observation_deadline_elapsed")])
def test_unconfirmed_read_does_not_invent_completion(deadline, reason, monkeypatch):
    monkeypatch.setattr(request_traces.time, "time", lambda: 100)
    row = {"status": "running", "created_at": 50, "trace": {"observation_deadline_at": deadline}}
    result = request_traces.recovery_state(row)
    assert result == {"state": "unconfirmed", "reason": reason,
                      "next_action": "refresh_history_before_retry", "execution_stopped": None}
    assert row["status"] == "running"


def test_wallclock_backward_is_unknown_not_live(monkeypatch):
    monkeypatch.setattr(request_traces.time, "time", lambda: 90)
    row = {"status": "running", "created_at": 100, "trace": {"observation_deadline_at": 160}}
    assert request_traces.recovery_state(row)["reason"] == "clock_before_record"


@pytest.mark.parametrize("status", ["completed", "failed", "cancelled"])
def test_terminal_priority_does_not_claim_execution_stopped(status):
    result = request_traces.recovery_state({"status": status, "created_at": 100, "trace": {}})
    assert result["state"] == "recorded_terminal" and result["execution_stopped"] is None


def test_owner_can_read_persisted_huge_deadline(accounts):
    (_, clients, threads) = accounts
    request_id = str(uuid4())
    request_traces.create(request_id, threads[0], {"observation_deadline_at": 10**400})
    response = clients[0].get(f"/api/traces/{request_id}")
    assert response.status_code == 200
    assert response.json()["recovery"]["reason"] == "deadline_unavailable"


def test_owner_get_expires_without_writing_and_late_terminal_wins(accounts, monkeypatch):
    (_, clients, threads) = accounts
    now = [100.0]
    monkeypatch.setattr(request_traces.time, "time", lambda: now[0])
    request_id = str(uuid4())
    request_traces.create(request_id, threads[0], {"observation_deadline_at": 160,
                                                 "conversation_commit": "not_confirmed"})
    before = clients[0].get(f"/api/traces/{request_id}").json()
    assert before["recovery"]["state"] == "awaiting_observation"
    now[0] = 160
    response = clients[0].get(f"/api/traces/{request_id}")
    assert response.headers["cache-control"] == "no-store"
    after = response.json()
    assert after["status"] == "running" and after["recovery"]["state"] == "unconfirmed"
    assert after["trace"] == before["trace"]
    with db.session() as session:
        row = session.get(RequestTrace, request_id)
        assert row.status == "running" and row.updated_at == 100
    assert clients[1].get(f"/api/traces/{request_id}").status_code == 404
    request_traces.update(request_id, {"conversation_commit": "confirmed"}, status="completed")
    terminal = clients[0].get(f"/api/traces/{request_id}").json()
    assert terminal["recovery"]["state"] == "recorded_terminal"
    assert terminal["trace"]["conversation_commit"] == "confirmed"


def test_unstarted_stream_has_persisted_deadline_and_no_replay(local_chat, monkeypatch):
    (users, clients, threads), observed = local_chat
    response = asyncio.run(server.chat_stream(server.ChatRequest(thread_id=threads[0], query="private"), users[0]))
    request_id = response.headers["x-request-id"]
    original = clients[0].get(f"/api/traces/{request_id}").json()
    deadline = original["trace"]["observation_deadline_at"]
    assert deadline > original["created_at"]
    monkeypatch.setattr(request_traces.time, "time", lambda: deadline + 1)
    result = clients[0].get(f"/api/traces/{request_id}").json()
    assert result["recovery"]["state"] == "unconfirmed"
    assert result["trace"]["conversation_commit"] == "not_confirmed"
    assert clients[0].get("/api/history", params={"thread_id": threads[0]}).json() == []
    assert observed == []
    with db.session() as session:
        assert len(session.scalars(select(RequestTrace)).all()) == 1
    assert "private" not in json.dumps(result)
