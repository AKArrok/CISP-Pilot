"""Owned HTTP submissions require stable IDs and replay durable results."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, func, select

import config
import server
from http_auth_helpers import authenticated_http, isolated_database
from storage import db
from storage.models import Base, KnowledgePoint, LearnerAttempt, LearnerKnowledgeState, LearnerReviewCard, Question, QuestionAttribution


@pytest.fixture
def owned_quiz(tmp_path, monkeypatch):
    path = tmp_path / "http-submissions.sqlite"
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    question = {"id": "confirmed-q", "source": "fixture", "domain": "安全管理",
                "stem": "choose A", "options": {"A": "correct", "B": "wrong"},
                "answer": "A", "analysis": "fixture explanation"}
    monkeypatch.setattr("quiz.QuestionBank.get", lambda: SimpleNamespace(get_by_id=lambda qid: question if qid == question["id"] else None))
    monkeypatch.setattr("quiz.grader.related_chunks", lambda *_args, **_kwargs: [])
    monkeypatch.setattr("storage.cache.rate_limit", lambda *_args: (True, 1))
    monkeypatch.setattr(server, "warmup", lambda: None)
    with isolated_database(engine, ready=True):
        with db.session() as session:
            session.add(Question(**{**question, "options": json.dumps(question["options"])}))
            session.add(KnowledgePoint(id="confirmed-point", domain=question["domain"], name="fixture point", status="active"))
            session.add(QuestionAttribution(question_id=question["id"], candidate_point_id="confirmed-point",
                                            candidate_domain=question["domain"], attribution_status="confirmed", reason="fixture",
                                            created_at=1.0, updated_at=1.0))
            session.commit()
        http = authenticated_http(server.app)
        thread = http.own_thread()
        yield http, thread, path
        db.get_engine().dispose()
    engine.dispose()


def _body(thread, submission="submission-1", choice="A"):
    return {"thread_id": thread, "submission_id": submission, "question_id": "confirmed-q", "choice": choice}


def _evidence(thread):
    with db.session() as session:
        attempts = session.scalar(select(func.count()).select_from(LearnerAttempt).where(LearnerAttempt.thread_id == thread))
        card = session.get(LearnerReviewCard, (thread, "confirmed-q"))
        state = session.get(LearnerKnowledgeState, (thread, "confirmed-point"))
        return attempts, card.reps if card else 0, state.attempts if state else 0


def test_http_requires_id_replays_conflicts_and_allows_new_practice(owned_quiz):
    http, thread, _ = owned_quiz
    missing = _body(thread)
    missing.pop("submission_id")
    assert http.client.post("/quiz/answer", json=missing).status_code == 422
    assert _evidence(thread) == (0, 0, 0)
    first = http.client.post("/quiz/answer", json=_body(thread))
    assert first.status_code == 200, first.text
    retry = http.client.post("/quiz/answer", json=_body(thread, choice="a"))
    assert retry.status_code == 200
    assert retry.json() == first.json()
    assert _evidence(thread) == (1, 1, 1)
    assert http.client.post("/quiz/answer", json=_body(thread, choice="B")).status_code == 409
    assert _evidence(thread) == (1, 1, 1)
    assert http.client.post("/quiz/answer", json=_body(thread, "submission-2")).status_code == 200
    assert _evidence(thread) == (2, 2, 2)


def test_http_receipt_survives_engine_reopen_and_question_removal(owned_quiz, monkeypatch):
    http, thread, path = owned_quiz
    first = http.client.post("/quiz/answer", json=_body(thread))
    assert first.status_code == 200
    db.get_engine().dispose()
    replacement = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
    db.override_engine(replacement)
    monkeypatch.setattr("quiz.QuestionBank.get", lambda: SimpleNamespace(get_by_id=lambda _: None))
    retry = http.client.post("/quiz/answer", json=_body(thread))
    assert retry.status_code == 200, retry.text
    assert retry.json() == first.json()
    assert _evidence(thread) == (1, 1, 1)


def test_concurrent_http_retry_has_one_attempt_and_one_profile_update(owned_quiz):
    http, thread, _ = owned_quiz
    barrier = Barrier(2)

    def send():
        with TestClient(server.app, base_url=config.CISP_PUBLIC_ORIGIN) as client:
            client.cookies.update(http.client.cookies)
            client.headers.update(http.client.headers)
            barrier.wait(timeout=10)
            response = client.post("/quiz/answer", json=_body(thread))
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: send(), range(2)))
    assert all(status == 200 for status, _ in results), results
    assert results[0][1] == results[1][1]
    assert _evidence(thread) == (1, 1, 1)
