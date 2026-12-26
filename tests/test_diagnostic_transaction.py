"""Diagnostic state, receipts, profile updates and events share one commit."""
import importlib
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import create_engine, event, select

from quiz import diagnosis
from storage import db, repos
from storage.models import (
    Base, DiagnosticAnswerReceipt, DiagnosticEvent, DiagnosticSession,
    DiagnosticStartReceipt, KnowledgePoint, LearnerAttempt, LearnerKnowledgeState,
    LearnerReviewCard, QuestionAttribution,
)
from storage.submissions import SubmissionConflict


@pytest.fixture()
def diagnostic_db(tmp_path, monkeypatch):
    path = tmp_path / "diagnostic-transaction.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    for name in ("_engine", "_SessionLocal", "_backend", "_schema_ready"):
        monkeypatch.setattr(db, name, getattr(db, name))
    db.override_engine(engine)
    questions = [
        {"id": f"question-{index}", "source": "test", "stem": f"question {index}",
         "domain": "业务连续性", "answer": "B", "analysis": "analysis",
         "options": {"A": "wrong", "B": "correct"}}
        for index in range(8)
    ]

    class Bank:
        def all(self, domain=None):
            return [question for question in questions if domain is None or question["domain"] == domain]

        def get_by_id(self, question_id):
            return next((question for question in questions if question["id"] == question_id), None)

    monkeypatch.setattr(diagnosis.QuestionBank, "get", lambda: Bank())
    monkeypatch.setattr("storage.cache.delete_keys", lambda *_: None)
    monkeypatch.setattr("quiz.grader.related_chunks", lambda *_: pytest.fail("diagnosis must not retrieve"))
    with db.session() as session:
        session.add(KnowledgePoint(id="point", domain="业务连续性", name="point", status="active"))
        for question in questions:
            session.add(QuestionAttribution(
                question_id=question["id"], candidate_point_id="point", candidate_domain="业务连续性",
                attribution_status="confirmed", agreement_count=2, evidence_json="{}",
                reason="test", classifier_version="test", created_at=1, updated_at=1,
            ))
        session.commit()
    yield engine, path, questions
    db.get_engine().dispose()


def start(start_id="start", thread="thread"):
    return diagnosis.start_session(thread, ["业务连续性"], {"goal": "exam"}, 6,
                                   start_id=start_id)["session_id"]


def snapshot():
    tables = (DiagnosticSession, DiagnosticStartReceipt, DiagnosticAnswerReceipt, DiagnosticEvent,
              LearnerAttempt, LearnerKnowledgeState, LearnerReviewCard)
    with db.session() as session:
        return {
            table.__tablename__: [tuple(getattr(row, column.name) for column in table.__table__.columns)
                                  for row in session.scalars(select(table).order_by(*table.__table__.primary_key))]
            for table in tables
        }


def inject_after(monkeypatch, target):
    module_name, name = target.rsplit(".", 1)
    module = importlib.import_module(module_name)
    original = getattr(module, name)

    def failing(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("injected failure")

    monkeypatch.setattr(module, name, failing)
    return module, name, original


def answered(session_id, count):
    results = []
    for _ in range(count):
        current = diagnosis.next_question(session_id)
        question_id = current["question"]["id"]
        results.append((question_id, diagnosis.answer(session_id, question_id, "A", 2, "reason")))
    return results


def test_empty_selected_domain_uses_available_domains_and_completes(diagnostic_db):
    session_id = diagnosis.start_session(
        "thread", ["信息安全保障"], max_questions=6, start_id="empty-focus"
    )["session_id"]
    results = answered(session_id, 6)
    assert len({question_id for question_id, _ in results}) == 6
    assert results[-1][1]["status"] == "completed"
    report = diagnosis.report(session_id)
    rows = {row["domain"]: row for row in report["domains"]}
    assert rows["信息安全保障"]["attempts"] == 0
    assert rows["信息安全保障"]["insufficient"] is True
    assert rows["业务连续性"]["attempts"] == 6
    with db.session() as session:
        assert len(list(session.scalars(select(LearnerAttempt)))) == 6
        assert len(list(session.scalars(select(DiagnosticAnswerReceipt)))) == 6
    assert diagnosis.next_question(session_id)["report"] == report


def test_start_exact_retry_and_thread_scoped_new_start(diagnostic_db):
    session_id = start()
    before = snapshot()
    assert start() == session_id
    assert snapshot() == before
    with pytest.raises(SubmissionConflict):
        diagnosis.start_session("thread", ["业务连续性"], {"goal": "different"}, 6, start_id="start")
    assert snapshot() == before
    assert start("new-start") != session_id
    assert start("start", "different-thread") != session_id
    assert len(snapshot()["diagnostic_events"]) == 3


@pytest.mark.parametrize("target", ["storage.repos.create_diagnostic_session", "storage.repos.record_diagnostic_event"])
def test_start_failure_leaves_no_session_or_event(diagnostic_db, monkeypatch, target):
    inject_after(monkeypatch, target)
    before = snapshot()
    with pytest.raises(RuntimeError, match="injected"):
        start()
    assert snapshot() == before


def test_concurrent_start_creates_one_session_and_event(diagnostic_db):
    barrier = Barrier(4)

    def worker(_):
        barrier.wait()
        return start()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(worker, range(4)))
    assert len(set(results)) == 1
    after = snapshot()
    assert len(after["diagnostic_sessions"]) == len(after["diagnostic_start_receipts"]) == 1
    assert len(after["diagnostic_events"]) == 1


def test_next_concurrent_retry_presents_once(diagnostic_db):
    session_id = start()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: diagnosis.next_question(session_id), range(4)))
    assert all(result == results[0] for result in results)
    stored = repos.get_diagnostic_session(session_id)
    assert len(json.loads(stored["question_ids"])) == 1
    with db.session() as session:
        types = list(session.scalars(select(DiagnosticEvent.event_type).order_by(DiagnosticEvent.id)))
    assert types == ["started", "question_selected"]


@pytest.mark.parametrize("target", ["storage.repos.update_diagnostic_session", "storage.repos.record_diagnostic_event"])
def test_next_failure_rolls_back_presentation_and_event(diagnostic_db, monkeypatch, target):
    session_id = start()
    before = snapshot()
    inject_after(monkeypatch, target)
    with pytest.raises(RuntimeError, match="injected"):
        diagnosis.next_question(session_id)
    assert snapshot() == before


def test_answer_retries_after_next_and_after_completion(diagnostic_db, monkeypatch):
    session_id = start()
    first_id, first_result = answered(session_id, 1)[0]
    diagnosis.next_question(session_id)
    before = snapshot()
    assert diagnosis.answer(session_id, first_id, " a ", 2, "reason") == first_result
    assert snapshot() == before
    remaining = answered(session_id, 5)
    assert remaining[-1][1]["status"] == "completed"
    after = snapshot()
    monkeypatch.setattr(diagnosis.QuestionBank, "get", lambda: pytest.fail("receipt must not read bank"))
    assert diagnosis.answer(session_id, first_id, "A", 2, "reason") == first_result
    last_id, last_result = remaining[-1]
    assert diagnosis.answer(session_id, last_id, "A", 2, "reason") == last_result
    assert diagnosis.report(session_id) == last_result["report"]
    assert diagnosis.next_question(session_id)["report"] == last_result["report"]
    assert snapshot() == after


@pytest.mark.parametrize("choice,confidence,reason", [("B", 2, "reason"), ("A", 1, "reason"), ("A", 2, "changed")])
def test_changed_complete_payload_conflicts_after_progress(diagnostic_db, choice, confidence, reason):
    session_id = start()
    question_id, _ = answered(session_id, 1)[0]
    diagnosis.next_question(session_id)
    before = snapshot()
    with pytest.raises(SubmissionConflict):
        diagnosis.answer(session_id, question_id, choice, confidence, reason)
    assert snapshot() == before


def test_concurrent_answer_applies_profile_and_event_once(diagnostic_db):
    session_id = start()
    question_id = diagnosis.next_question(session_id)["question"]["id"]
    barrier = Barrier(4)

    def worker(_):
        barrier.wait()
        return diagnosis.answer(session_id, question_id, "A", 2, "reason")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(worker, range(4)))
    assert all(result == results[0] for result in results)
    with db.session() as session:
        assert len(list(session.scalars(select(LearnerAttempt)))) == 1
        assert session.get(LearnerReviewCard, ("thread", question_id)).reps == 1
        assert session.get(LearnerKnowledgeState, ("thread", "point")).attempts == 1
        assert len(list(session.scalars(select(DiagnosticAnswerReceipt)))) == 1
        assert list(session.scalars(select(DiagnosticEvent.event_type).order_by(DiagnosticEvent.id))) == ["started", "question_selected", "answered"]


@pytest.mark.parametrize("target", [
    "quiz.store.record_attempt", "quiz.review.update_card",
    "storage.repos.update_learner_knowledge_states", "storage.repos.update_diagnostic_session",
    "storage.repos.record_diagnostic_event", "quiz.diagnosis._build_report", "quiz.diagnosis._complete",
])
def test_final_answer_stage_failures_leave_no_half_ledger(diagnostic_db, monkeypatch, target):
    session_id = start()
    answered(session_id, 5)
    question_id = diagnosis.next_question(session_id)["question"]["id"]
    before = snapshot()
    module, name, original = inject_after(monkeypatch, target)
    with pytest.raises(RuntimeError, match="injected"):
        diagnosis.answer(session_id, question_id, "A", 2, "reason")
    assert snapshot() == before
    monkeypatch.setattr(module, name, original)
    result = diagnosis.answer(session_id, question_id, "A", 2, "reason")
    assert result["status"] == "completed"
    assert result["report"]["answered"] == 6
    assert result["report"]["knowledge_points"][0]["attempts"] == 6


def test_final_report_is_frozen_and_survives_engine_reopen(diagnostic_db, monkeypatch):
    engine, path, _ = diagnostic_db
    session_id = start()
    results = answered(session_id, 6)
    last_id, result = results[-1]
    before = snapshot()
    engine.dispose()
    db.override_engine(create_engine(f"sqlite:///{path}"))
    monkeypatch.setattr(diagnosis.QuestionBank, "get", lambda: pytest.fail("completed report must not read bank"))
    assert diagnosis.answer(session_id, last_id, "A", 2, "reason") == result
    assert diagnosis.report(session_id) == result["report"]
    assert snapshot() == before
    repos.update_learner_knowledge_states("thread", ["point"], True)
    assert diagnosis.report(session_id) == result["report"]


def test_concurrent_final_answer_completes_and_freezes_once(diagnostic_db):
    session_id = start()
    answered(session_id, 5)
    question_id = diagnosis.next_question(session_id)["question"]["id"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: diagnosis.answer(session_id, question_id, "A", 2, "reason"), range(4)))
    assert all(result == results[0] for result in results)
    assert results[0]["report"]["knowledge_points"][0]["attempts"] == 6
    with db.session() as session:
        assert len(list(session.scalars(select(LearnerAttempt)))) == 6
        assert len(list(session.scalars(select(DiagnosticAnswerReceipt)))) == 6
        events = list(session.scalars(select(DiagnosticEvent.event_type)))
        assert events.count("answered") == 6 and events.count("completed") == 1


def test_next_exhaustion_completes_once_under_concurrency(diagnostic_db):
    _, _, questions = diagnostic_db
    session_id = start()
    questions.clear()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: diagnosis.next_question(session_id), range(4)))
    assert all(result == results[0] for result in results)
    assert results[0]["status"] == "completed"
    with db.session() as session:
        assert list(session.scalars(select(DiagnosticEvent.event_type).order_by(DiagnosticEvent.id))) == ["started", "completed"]


def test_next_completion_event_failure_rolls_back_report(diagnostic_db, monkeypatch):
    _, _, questions = diagnostic_db
    session_id = start()
    questions.clear()
    before = snapshot()
    inject_after(monkeypatch, "storage.repos.record_diagnostic_event")
    with pytest.raises(RuntimeError):
        diagnosis.next_question(session_id)
    assert snapshot() == before


@pytest.mark.parametrize("receipt_type,operation", [(DiagnosticStartReceipt, "start"), (DiagnosticAnswerReceipt, "answer")])
def test_receipt_write_failure_rolls_back_transaction(diagnostic_db, receipt_type, operation):
    session_id = start() if operation == "answer" else None
    question_id = diagnosis.next_question(session_id)["question"]["id"] if session_id else None

    def failure(*args):
        raise RuntimeError("receipt failure")

    before = snapshot()
    event.listen(receipt_type, "before_insert", failure)
    try:
        with pytest.raises(RuntimeError, match="receipt failure"):
            if operation == "start":
                start()
            else:
                diagnosis.answer(session_id, question_id, "A", 2, "reason")
    finally:
        event.remove(receipt_type, "before_insert", failure)
    assert snapshot() == before


@pytest.mark.parametrize("operation", ["start", "next", "answer"])
def test_commit_failure_rolls_back_each_diagnostic_boundary(diagnostic_db, operation):
    engine, _, _ = diagnostic_db
    session_id = start() if operation != "start" else None
    question_id = diagnosis.next_question(session_id)["question"]["id"] if operation == "answer" else None

    def failure(connection):
        raise RuntimeError("commit failure")

    before = snapshot()
    event.listen(engine, "commit", failure)
    try:
        with pytest.raises(RuntimeError, match="commit failure"):
            if operation == "start":
                start()
            elif operation == "next":
                diagnosis.next_question(session_id)
            else:
                diagnosis.answer(session_id, question_id, "A", 2, "reason")
    finally:
        event.remove(engine, "commit", failure)
    assert snapshot() == before


def test_legacy_answer_without_receipt_is_not_adopted(diagnostic_db):
    session_id = start()
    question_id = diagnosis.next_question(session_id)["question"]["id"]
    repos.update_diagnostic_session(session_id, responses=json.dumps([{"question_id": question_id}]))
    before = snapshot()
    with pytest.raises(ValueError, match="已经回答过"):
        diagnosis.answer(session_id, question_id, "A", 2, "reason")
    assert snapshot() == before


def test_cache_failure_after_commit_returns_receipt(diagnostic_db, monkeypatch):
    session_id = start()
    question_id = diagnosis.next_question(session_id)["question"]["id"]
    calls = []

    def failure(*keys):
        with db.session() as session:
            calls.append(session.get(DiagnosticAnswerReceipt, (session_id, question_id)) is not None)
        raise RuntimeError("cache unavailable")

    monkeypatch.setattr("storage.cache.delete_keys", failure)
    result = diagnosis.answer(session_id, question_id, "A", 2, "reason")
    assert diagnosis.answer(session_id, question_id, "A", 2, "reason") == result
    assert calls == [True, True]
