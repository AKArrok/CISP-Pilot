"""Owned, paginated diagnostic recovery survives an engine restart."""
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError

from storage import db
from storage.models import DiagnosticEvent, DiagnosticSession, LearnerAttempt
from test_http_diagnostic_transaction import owned_diagnostic as owned_diagnostic, _start


def test_list_is_owned_paginated_stable_and_private(owned_diagnostic, monkeypatch):
    owner, other, thread, _ = owned_diagnostic
    ids = [owner.client.post("/diagnostic/start", json=_start(thread, f"start-{i}")).json()["session_id"]
           for i in range(3)]
    with db.session() as session:
        for row in session.scalars(select(DiagnosticSession)):
            row.created_at = 100
        session.commit()
    expected = sorted(ids, reverse=True)
    first = owner.client.get("/api/diagnostics", params={"thread_id": thread, "limit": 2})
    assert first.status_code == 200
    assert first.headers["cache-control"] == "no-store"
    page = first.json()
    assert [row["session_id"] for row in page["items"]] == expected[:2]
    assert page["has_more"] and page["next_offset"] == 2
    last = owner.client.get("/api/diagnostics", params={"thread_id": thread, "limit": 2, "offset": 2}).json()
    assert [row["session_id"] for row in last["items"]] == expected[2:]
    assert not last["has_more"] and last["next_offset"] is None
    assert page["items"][0]["progress"] == {"answered": 0, "max_questions": 6}
    own_b = other.own_thread()
    assert other.client.get("/api/diagnostics", params={"thread_id": own_b}).json()["items"] == []
    monkeypatch.setattr("storage.diagnostics.list_diagnostics", lambda *_: (_ for _ in ()).throw(AssertionError("must authorize first")))
    for unauthorized in (thread, "legacy-unowned", "missing"):
        assert other.client.get("/api/diagnostics", params={"thread_id": unauthorized}).status_code == 404


def test_active_and_completed_recovery_after_engine_reopen(owned_diagnostic):
    owner, _, thread, path = owned_diagnostic
    completed = owner.client.post("/diagnostic/start", json=_start(thread, "done")).json()["session_id"]
    for _ in range(6):
        qid = owner.client.post(f"/diagnostic/{completed}/next").json()["question"]["id"]
        response = owner.client.post(f"/diagnostic/{completed}/answer", json={"question_id": qid, "choice": "B"})
        assert response.status_code == 200, response.text
    frozen = response.json()["report"]
    active = owner.client.post("/diagnostic/start", json=_start(thread, "active")).json()["session_id"]
    presented = owner.client.post(f"/diagnostic/{active}/next").json()
    with db.session() as session:
        before = (len(list(session.scalars(select(LearnerAttempt)))), len(list(session.scalars(select(DiagnosticEvent)))))
    db.get_engine().dispose()
    db.override_engine(create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False}))
    rows = owner.client.get("/api/diagnostics", params={"thread_id": thread}).json()["items"]
    assert {row["session_id"]: row["status"] for row in rows} == {active: "active", completed: "completed"}
    assert owner.client.post(f"/diagnostic/{active}/next").json() == presented
    assert owner.client.get(f"/diagnostic/{completed}/report").json() == frozen
    with db.session() as session:
        after = (len(list(session.scalars(select(LearnerAttempt)))), len(list(session.scalars(select(DiagnosticEvent)))))
    assert after == before


def test_list_validation_and_storage_failure(owned_diagnostic, monkeypatch):
    owner, _, thread, _ = owned_diagnostic
    for params in ({"thread_id": thread, "limit": 0}, {"thread_id": thread, "limit": 101},
                   {"thread_id": thread, "offset": -1}, {"thread_id": ""}):
        assert owner.client.get("/api/diagnostics", params=params).status_code == 422
    def unavailable(*_):
        raise OperationalError("private-query", {}, Exception("private-storage-detail"))
    monkeypatch.setattr("storage.diagnostics.list_diagnostics", unavailable)
    response = owner.client.get("/api/diagnostics", params={"thread_id": thread})
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert "private-storage-detail" not in response.text
