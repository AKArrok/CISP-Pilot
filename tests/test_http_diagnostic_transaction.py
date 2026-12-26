"""Diagnostic receipts are owned, durable and expose conflicts through HTTP."""
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select

import server
from http_auth_helpers import authenticated_http, isolated_database
from storage import db
from storage.models import Base, DiagnosticAnswerReceipt, DiagnosticEvent, DiagnosticSession, LearnerAttempt, Question


@pytest.fixture
def owned_diagnostic(tmp_path, monkeypatch):
    path = tmp_path / "diagnostic-http.sqlite"
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    questions = [{"id": f"diag-{i}", "source": "fixture", "domain": "业务连续性",
                  "stem": f"fixture {i}", "options": {"A": "correct", "B": "wrong"},
                  "answer": "A", "analysis": "fixture explanation"} for i in range(8)]
    bank = SimpleNamespace(all=lambda domain=None: questions if domain in (None, "业务连续性") else [],
                           get_by_id=lambda qid: next((q for q in questions if q["id"] == qid), None))
    monkeypatch.setattr("quiz.diagnosis.QuestionBank.get", lambda: bank)
    monkeypatch.setattr("storage.cache.rate_limit", lambda *_args: (True, 1))
    monkeypatch.setattr(server, "warmup", lambda: None)
    with isolated_database(engine, ready=True):
        with db.session() as session:
            session.add_all(Question(**{**q, "options": json.dumps(q["options"])}) for q in questions)
            session.commit()
        owner = authenticated_http(server.app)
        other = authenticated_http(server.app)
        thread = owner.own_thread()
        yield owner, other, thread, path
        db.get_engine().dispose()
    engine.dispose()


def _start(thread, start_id="start-1"):
    return {"thread_id": thread, "start_id": start_id, "selected_domains": ["业务连续性"],
            "max_questions": 6, "self_report": {"goal": "fixture"}}


def _count(model):
    with db.session() as session:
        return session.scalar(select(func.count()).select_from(model))


def test_start_id_required_replays_and_conflicts_before_new_session(owned_diagnostic):
    owner, other, thread, _ = owned_diagnostic
    missing = _start(thread)
    missing.pop("start_id")
    assert owner.client.post("/diagnostic/start", json=missing).status_code == 422
    first = owner.client.post("/diagnostic/start", json=_start(thread))
    assert first.status_code == 200, first.text
    assert owner.client.post("/diagnostic/start", json=_start(thread)).json() == first.json()
    assert _count(DiagnosticSession) == 1
    assert _count(DiagnosticEvent) == 1
    changed = {**_start(thread), "max_questions": 7}
    assert owner.client.post("/diagnostic/start", json=changed).status_code == 409
    assert other.client.post("/diagnostic/start", json=_start(thread)).status_code == 404
    assert owner.client.post("/diagnostic/start", json=_start(thread, "start-2")).status_code == 200
    assert _count(DiagnosticSession) == 2


def test_answer_retry_after_advance_reopen_and_question_removal_is_owned(owned_diagnostic, monkeypatch):
    owner, other, thread, path = owned_diagnostic
    sid = owner.client.post("/diagnostic/start", json=_start(thread)).json()["session_id"]
    route = f"/diagnostic/{sid}"
    first_question = owner.client.post(f"{route}/next").json()
    assert owner.client.post(f"{route}/next").json() == first_question
    body = {"question_id": first_question["question"]["id"], "choice": "B", "confidence": 3, "reason": "fixture reason"}
    result = owner.client.post(f"{route}/answer", json=body)
    assert result.status_code == 200, result.text
    assert owner.client.post(f"{route}/next").json()["question"]["id"] != body["question_id"]
    assert other.client.post(f"{route}/answer", json=body).status_code == 404
    assert owner.client.post(f"{route}/answer", json={**body, "reason": "different"}).status_code == 409
    db.get_engine().dispose()
    replacement = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
    db.override_engine(replacement)
    monkeypatch.setattr("quiz.diagnosis.QuestionBank.get", lambda: SimpleNamespace(get_by_id=lambda _: None))
    replay = owner.client.post(f"{route}/answer", json={**body, "choice": "b"})
    assert replay.status_code == 200, replay.text
    assert replay.json() == result.json()
    assert _count(LearnerAttempt) == 1
    assert _count(DiagnosticAnswerReceipt) == 1
    assert _count(DiagnosticEvent) == 4  # started, two presentations, one answer
