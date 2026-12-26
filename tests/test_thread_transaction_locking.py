"""Mixed learner mutations must serialize on Thread and roll back as one unit."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier, Event, current_thread
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

import quiz
from quiz import calibration, review, store
from storage import db, repos
from storage.models import (
    AnswerSubmission, Base, CalibrationHypothesis, DiagnosticEvent, KnowledgePoint,
    LearnerAttempt, LearnerKnowledgeState, LearnerReviewCard, QuestionAttribution,
    QuestionAttributionCorrection, Thread, User,
)
from storage.submissions import thread_transaction


@pytest.fixture()
def thread_db(tmp_path, monkeypatch):
    url = os.getenv("CISP_THREAD_TEST_DATABASE_URL")
    if url:
        parsed = make_url(url)
        if parsed.get_backend_name() != "mysql" or not (parsed.database or "").startswith(
            "cisp_thread_check_"
        ):
            raise ValueError("Thread tests require a dedicated cisp_thread_check_ MySQL schema")
        engine = create_engine(url, pool_size=8, max_overflow=0, pool_pre_ping=True)
        Base.metadata.drop_all(engine)
    else:
        engine = create_engine(
            f"sqlite:///{tmp_path / 'thread.db'}", connect_args={"check_same_thread": False}
        )
    Base.metadata.create_all(engine)
    monkeypatch.setattr(db, "_engine", engine)
    monkeypatch.setattr(db, "_SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setattr(db, "_backend", engine.dialect.name)
    questions = {
        q: {"id": q, "source": "test", "stem": q, "answer": "B", "analysis": q,
            "domain": "security", "options": {"A": "wrong", "B": "right"}}
        for q in ("ordinary", "trigger", "cal-1", "cal-2")
    }
    with db.session() as session:
        session.add(User(id="user", username="thread-tester", password_hash="unused",
                         created_at=datetime.now()))
        session.flush()
        session.add(Thread(id="thread", owner_user_id="user", created_at=datetime.now()))
        for point in ("p1", "p2"):
            session.add(KnowledgePoint(id=point, domain="security", name=point, status="active"))
        for q in questions:
            session.add(QuestionAttribution(
                question_id=q, candidate_point_id="p1", candidate_domain="security",
                attribution_status="probable" if q == "trigger" else "confirmed",
                agreement_count=2, evidence_json="{}", reason="test", classifier_version="test",
                created_at=1, updated_at=1,
            ))
        session.commit()
    monkeypatch.setattr(quiz.QuestionBank, "get", lambda: SimpleNamespace(get_by_id=questions.get))
    monkeypatch.setattr("quiz.grader.related_chunks", lambda _: [])
    monkeypatch.setattr("storage.cache.delete_keys", lambda *_: None)
    monkeypatch.setattr("config.ENABLE_CALIBRATION", True)
    monkeypatch.setattr("config.ATTRIBUTION_CALIBRATION_MIN_EVIDENCE", 2)
    yield engine
    engine.dispose()


def prepare_calibration():
    quiz.submit_answer("trigger", "A", "thread", "trigger")
    hypothesis = repos.pending_calibrations("thread")[0]
    repos.mark_calibration_presented(hypothesis["id"], "cal-1")
    quiz.submit_answer("cal-1", "A", "thread", "cal-1")
    repos.mark_calibration_presented(hypothesis["id"], "cal-2")
    return hypothesis["id"]


def snapshot():
    with db.session() as session:
        return {
            "receipts": session.scalar(select(func.count()).select_from(AnswerSubmission)),
            "attempts": [(a.id, a.attribution_point_id, a.profile_applied) for a in
                         session.scalars(select(LearnerAttempt).order_by(LearnerAttempt.id))],
            "states": [(s.knowledge_point_id, s.attempts, s.correct, s.beta_a, s.beta_b) for s in
                       session.scalars(select(LearnerKnowledgeState).order_by(
                           LearnerKnowledgeState.knowledge_point_id))],
            "cards": [(c.question_id, c.reps, c.lapses) for c in session.scalars(
                select(LearnerReviewCard).order_by(LearnerReviewCard.question_id))],
            "hypotheses": [(h.status, h.evidence_json, h.presentation_count) for h in
                           session.scalars(select(CalibrationHypothesis).order_by(
                               CalibrationHypothesis.id))],
            "corrections": session.scalar(select(func.count()).select_from(
                QuestionAttributionCorrection)),
        }


def test_mixed_answer_correction_calibration_and_diagnostic_updates(thread_db):
    hypothesis_id = prepare_calibration()
    repos.create_diagnostic_session("diagnostic", "thread", "[]", "", 2, 1)
    barrier = Barrier(5)

    def run(index):
        barrier.wait(timeout=10)
        if index < 2:
            return quiz.submit_answer("ordinary", "A", "thread", f"ordinary-{index}")
        if index == 2:
            return repos.record_attribution_correction("thread", "ordinary", "p2")
        if index == 3:
            return quiz.submit_answer("cal-2", "A", "thread", "cal-2")
        repos.update_diagnostic_session("diagnostic", responses='[{"correct": false}]')
        repos.record_diagnostic_event("diagnostic", "answer", "{}")

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(run, range(5)))
    after = snapshot()
    assert after["receipts"] == 5
    assert after["states"] == [("p1", 2, 0, 1, 3), ("p2", 2, 0, 1, 3)]
    assert after["cards"] == [("cal-1", 1, 1), ("cal-2", 1, 1), ("ordinary", 2, 2)]
    assert after["corrections"] == 1
    with db.session() as session:
        assert session.get(CalibrationHypothesis, hypothesis_id).status == "confirmed"
        ordinary = list(session.scalars(select(LearnerAttempt).where(
            LearnerAttempt.question_id == "ordinary")))
        assert len(ordinary) == 2 and all(a.attribution_point_id == "p2" for a in ordinary)
        assert session.get(QuestionAttribution, "ordinary").candidate_point_id == "p1"
        assert session.scalar(select(func.count()).select_from(DiagnosticEvent)) == 1
    before_retry = snapshot()
    quiz.submit_answer("ordinary", "A", "thread", "ordinary-0")
    assert snapshot() == before_retry


@pytest.mark.parametrize("mutation", [
    "answer", "correction", "create", "present", "evidence", "resolve", "confirm",
    "state", "card", "attempt", "diagnostic", "event",
])
def test_every_standalone_path_waits_for_the_thread_anchor(thread_db, mutation):
    hypothesis_id = prepare_calibration()
    repos.create_diagnostic_session("diagnostic", "thread", "[]", "", 2, 1)
    if mutation == "confirm":
        attempt_id = store.record_attempt(
            "thread", "cal-2", "test", "security", "cal-2", "A", False,
            profile_applied=False, calibration_id=hypothesis_id, attribution_point_id="p1",
        )
        repos.record_calibration_evidence(hypothesis_id, "cal-2", False, attempt_id=attempt_id)
    operations = {
        "answer": lambda: quiz.submit_answer("ordinary", "A", "thread", "ordinary"),
        "correction": lambda: repos.record_attribution_correction("thread", "ordinary", "p2"),
        "create": lambda: repos.create_calibration_hypothesis("thread", "p2", "other", False, "test"),
        "present": lambda: repos.mark_calibration_presented(hypothesis_id, "cal-2"),
        "evidence": lambda: repos.record_calibration_evidence(hypothesis_id, "cal-2", False),
        "resolve": lambda: repos.resolve_calibration(hypothesis_id, "inconclusive"),
        "confirm": lambda: repos.confirm_calibration_evidence(hypothesis_id),
        "state": lambda: repos.update_learner_knowledge_states("thread", ["p2"], False),
        "card": lambda: review.update_card("thread", "ordinary", "security", False),
        "attempt": lambda: store.record_attempt("thread", "ordinary", "test", "security", "q", "A", False),
        "diagnostic": lambda: repos.update_diagnostic_session("diagnostic", status="completed"),
        "event": lambda: repos.record_diagnostic_event("diagnostic", "answer", "{}"),
    }
    reached_anchor = Event()
    completed = Event()

    def sql_started(connection, cursor, statement, parameters, context, executemany):
        if current_thread().name.startswith("anchor-worker") and (
            statement.upper().startswith("BEGIN IMMEDIATE")
            or ("FROM threads" in statement and "FOR UPDATE" in statement)
        ):
            reached_anchor.set()

    def mutate():
        try:
            return operations[mutation]()
        finally:
            completed.set()

    event.listen(thread_db, "before_cursor_execute", sql_started)
    try:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="anchor-worker") as pool:
            with thread_transaction("thread"):
                future = pool.submit(mutate)
                assert reached_anchor.wait(5), "mutation never attempted the common anchor"
                assert not completed.wait(0.15), "mutation passed a held thread write lock"
            future.result(timeout=10)
    finally:
        event.remove(thread_db, "before_cursor_execute", sql_started)


@pytest.mark.parametrize("stage", ["evidence", "confirm", "card"])
def test_standalone_calibration_rolls_back_evidence_confirmation_and_cards(thread_db, monkeypatch, stage):
    hypothesis_id = prepare_calibration()
    attempt_id = store.record_attempt(
        "thread", "cal-2", "test", "security", "cal-2", "A", False,
        profile_applied=False, calibration_id=hypothesis_id, attribution_point_id="p1",
    )
    before = snapshot()
    module, name = {
        "evidence": (repos, "record_calibration_evidence"),
        "confirm": (repos, "confirm_calibration_evidence"),
        "card": (review, "update_card"),
    }[stage]
    original = getattr(module, name)

    def failing(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("injected calibration failure")

    monkeypatch.setattr(module, name, failing)
    with pytest.raises(RuntimeError, match="injected calibration failure"):
        calibration.record_answer("thread", "cal-2", False, attempt_id)
    assert snapshot() == before
    monkeypatch.setattr(module, name, original)
    assert calibration.record_answer("thread", "cal-2", False, attempt_id)["status"] == "confirmed"
    assert snapshot()["states"] == [("p1", 2, 0, 1, 3)]


def test_caller_session_reuses_lock_and_does_not_commit(thread_db):
    before = snapshot()
    with pytest.raises(RuntimeError, match="outer failure"):
        with thread_transaction("thread") as session:
            repos.create_calibration_hypothesis("thread", "p2", "q", False, "test", session=session)
            repos.record_attribution_correction("thread", "ordinary", "p2", session=session)
            repos.update_learner_knowledge_states("thread", ["p2"], False, session=session)
            review.update_card("thread", "ordinary", "security", False, session=session)
            raise RuntimeError("outer failure")
    assert snapshot() == before


def test_standalone_calibration_invalidates_cache_after_commit(thread_db, monkeypatch):
    hypothesis_id = prepare_calibration()
    attempt_id = store.record_attempt(
        "thread", "cal-2", "test", "security", "cal-2", "A", False,
        profile_applied=False, calibration_id=hypothesis_id, attribution_point_id="p1",
    )
    invalidations = []

    def unavailable_cache(*keys):
        assert snapshot()["states"] == [("p1", 2, 0, 1, 3)]
        invalidations.extend(keys)
        raise RuntimeError("injected cache failure after commit")

    monkeypatch.setattr("storage.cache.delete_keys", unavailable_cache)
    assert calibration.record_answer("thread", "cal-2", False, attempt_id)["status"] == "confirmed"
    assert invalidations == ["stats:summary:thread"]
    before = snapshot()
    assert calibration.record_answer("thread", "cal-2", False, attempt_id) is None
    assert snapshot() == before


def test_thread_lock_is_reacquired_after_a_session_commit(thread_db):
    statements = []

    def record(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(thread_db, "before_cursor_execute", record)
    try:
        with db.session() as session:
            for _ in range(2):
                with thread_transaction("thread", session=session):
                    repos.update_learner_knowledge_states("thread", ["p1"], False, session=session)
                session.commit()
    finally:
        event.remove(thread_db, "before_cursor_execute", record)
    anchors = [s for s in statements if s.upper().startswith("BEGIN IMMEDIATE") or
               ("FROM threads" in s and "FOR UPDATE" in s)]
    assert len(anchors) == 2
    assert snapshot()["states"] == [("p1", 2, 0, 1, 3)]


def test_missing_thread_backend_contract(thread_db):
    if thread_db.dialect.name != "mysql":
        repos.update_learner_knowledge_states("missing-thread", ["p1"], False)
        assert repos.learner_knowledge_states("missing-thread")[0]["attempts"] == 1
        return
    before = snapshot()
    with pytest.raises(ValueError, match="existing thread"):
        repos.update_learner_knowledge_states("missing-thread", ["p1"], False)
    assert snapshot() == before
