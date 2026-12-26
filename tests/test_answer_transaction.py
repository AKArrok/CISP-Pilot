"""Ordinary answer receipts and all learning side effects share one commit."""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import create_engine, func, select

import quiz
from storage import db, repos
from storage.models import (
    AnswerSubmission, Base, CalibrationHypothesis, KnowledgePoint,
    LearnerAttempt, LearnerKnowledgeState, LearnerReviewCard, QuestionAttribution,
)
from storage.submissions import SubmissionConflict


@pytest.fixture()
def answer_db(tmp_path, monkeypatch):
    path = tmp_path / "answers.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    for name, value in (("_engine", engine), ("_SessionLocal", None), ("_backend", "sqlite")):
        monkeypatch.setattr(db, name, value)
    db.override_engine(engine)
    questions = {
        key: {"id": key, "source": "test", "stem": key, "answer": "B", "analysis": key,
              "domain": "security", "options": {"A": "wrong", "B": "right"}}
        for key in ("confirmed", "probable", "unverified", "cal-1", "cal-2")
    }
    with db.session() as session:
        session.add(KnowledgePoint(id="point", domain="security", name="point", status="active"))
        for key in ("confirmed", "probable", "cal-1", "cal-2"):
            session.add(QuestionAttribution(
                question_id=key, candidate_point_id="point", candidate_domain="security",
                attribution_status="probable" if key == "probable" else "confirmed",
                agreement_count=2, evidence_json="{}", reason="test", classifier_version="test",
                created_at=1, updated_at=1,
            ))
        session.commit()
    from types import SimpleNamespace
    monkeypatch.setattr(quiz.QuestionBank, "get", lambda: SimpleNamespace(get_by_id=questions.get))
    monkeypatch.setattr("quiz.grader.related_chunks", lambda _: [])
    monkeypatch.setattr("storage.cache.delete_keys", lambda *_: None)
    monkeypatch.setattr("config.ENABLE_CALIBRATION", True)
    monkeypatch.setattr("config.ATTRIBUTION_CALIBRATION_MIN_EVIDENCE", 2)
    yield engine, path
    db.get_engine().dispose()


def snapshot():
    with db.session() as session:
        return {
            "receipts": session.scalar(select(func.count()).select_from(AnswerSubmission)),
            "attempts": session.scalar(select(func.count()).select_from(LearnerAttempt)),
            "cards": [(r.question_id, r.reps, r.lapses) for r in session.scalars(
                select(LearnerReviewCard).order_by(LearnerReviewCard.question_id))],
            "states": [(r.attempts, r.correct, r.beta_a, r.beta_b) for r in session.scalars(
                select(LearnerKnowledgeState))],
            "calibration": [(r.status, r.evidence_json) for r in session.scalars(
                select(CalibrationHypothesis))],
            "applied": [r.profile_applied for r in session.scalars(
                select(LearnerAttempt).order_by(LearnerAttempt.id))],
        }


@pytest.mark.parametrize("question", ["confirmed", "probable", "unverified"])
def test_receipt_retries_and_new_practice(answer_db, question):
    first = quiz.submit_answer(question, "A", "thread", "receipt")
    before = snapshot()
    assert quiz.submit_answer(question, " a ", "thread", "receipt") == first
    assert snapshot() == before
    assert before["attempts"] == before["receipts"] == 1
    if question == "confirmed":
        assert before["cards"] == [("confirmed", 1, 1)]
        assert before["states"] == [(1, 0, 1, 2)]
    else:
        assert before["cards"] == before["states"] == []
        assert len(before["calibration"]) == (question == "probable")
    quiz.submit_answer(question, "A", "thread", "new-practice")
    after = snapshot()
    assert after["attempts"] == after["receipts"] == 2
    if question == "confirmed":
        assert after["cards"] == [("confirmed", 2, 2)]
        assert after["states"] == [(2, 0, 1, 3)]


@pytest.mark.parametrize("question,choice", [("confirmed", "B"), ("unverified", "A")])
def test_key_reuse_conflicts_without_writes(answer_db, question, choice):
    quiz.submit_answer("confirmed", "A", "thread", "receipt")
    before = snapshot()
    with pytest.raises(SubmissionConflict):
        quiz.submit_answer(question, choice, "thread", "receipt")
    assert snapshot() == before
    # The key belongs to its learner thread, not to every learner globally.
    quiz.submit_answer(question, choice, "other-thread", "receipt")
    assert snapshot()["attempts"] == 2


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_connections_serialize_all_learning_updates(answer_db, same_key):
    barrier = Barrier(4)

    def answer(index):
        barrier.wait()
        return quiz.submit_answer("confirmed", "A", "thread", "receipt" if same_key else f"id-{index}")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(answer, range(4)))
    assert all(result == results[0] for result in results)
    count = 1 if same_key else 4
    after = snapshot()
    assert after["attempts"] == after["receipts"] == count
    assert after["cards"] == [("confirmed", count, count)]
    assert after["states"] == [(count, 0, 1, 1 + count)]


def test_retry_survives_engine_reopen_and_bank_changes(answer_db, monkeypatch):
    engine, path = answer_db
    result = quiz.submit_answer("confirmed", "A", "thread", "receipt")
    before = snapshot()
    engine.dispose()
    db.override_engine(create_engine(f"sqlite:///{path}"))
    monkeypatch.setattr(quiz.QuestionBank, "get", lambda: (_ for _ in ()).throw(RuntimeError("bank changed")))
    assert quiz.submit_answer("confirmed", "A", "thread", "receipt") == result
    assert snapshot() == before


@pytest.mark.parametrize("target", [
    "quiz.store.record_attempt", "quiz.review.update_card",
    "storage.repos.update_learner_knowledge_states", "quiz._apply_answer",
])
def test_failure_after_each_confirmed_stage_rolls_everything_back(answer_db, monkeypatch, target):
    module_name, name = target.rsplit(".", 1)
    import importlib
    module = importlib.import_module(module_name)
    original = getattr(module, name)

    def failing(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("injected stage failure")

    monkeypatch.setattr(module, name, failing)
    before = snapshot()
    with pytest.raises(RuntimeError, match="injected"):
        quiz.submit_answer("confirmed", "A", "thread", "receipt")
    assert snapshot() == before
    monkeypatch.setattr(module, name, original)
    quiz.submit_answer("confirmed", "A", "thread", "receipt")
    assert snapshot()["attempts"] == 1


def test_probable_hypothesis_failure_rolls_back_attempt(answer_db, monkeypatch):
    original = repos.create_calibration_hypothesis

    def failing(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("hypothesis failed")

    monkeypatch.setattr(repos, "create_calibration_hypothesis", failing)
    before = snapshot()
    with pytest.raises(RuntimeError):
        quiz.submit_answer("probable", "A", "thread", "trigger")
    assert snapshot() == before


def prepare_calibration():
    quiz.submit_answer("probable", "A", "thread", "trigger")
    hypothesis = repos.pending_calibrations("thread")[0]
    repos.mark_calibration_presented(hypothesis["id"], "cal-1")
    quiz.submit_answer("cal-1", "A", "thread", "cal1")
    repos.mark_calibration_presented(hypothesis["id"], "cal-2")
    return hypothesis["id"]


@pytest.mark.parametrize("target", [
    "storage.repos.record_calibration_evidence",
    "storage.repos.confirm_calibration_evidence", "quiz.review.update_card",
])
def test_calibration_confirmation_failure_is_atomic(answer_db, monkeypatch, target):
    prepare_calibration()
    module_name, name = target.rsplit(".", 1)
    import importlib
    module = importlib.import_module(module_name)
    original = getattr(module, name)

    def failing(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("confirmation failed")

    monkeypatch.setattr(module, name, failing)
    before = snapshot()
    with pytest.raises(RuntimeError):
        quiz.submit_answer("cal-2", "A", "thread", "cal2")
    assert snapshot() == before
    monkeypatch.setattr(module, name, original)
    result = quiz.submit_answer("cal-2", "A", "thread", "cal2")
    assert result["calibration_progress"]["status"] == "confirmed"
    after = snapshot()
    assert after["attempts"] == after["receipts"] == 3
    assert after["states"] == [(2, 0, 1, 3)]
    assert after["cards"] == [("cal-1", 1, 1), ("cal-2", 1, 1)]
    assert quiz.submit_answer("cal-2", "A", "thread", "cal2") == result
    assert snapshot() == after


def test_concurrent_calibration_retry_applies_confirmation_once(answer_db):
    prepare_calibration()
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: quiz.submit_answer("cal-2", "A", "thread", "cal2"), range(3)))
    assert results[0] == results[1] == results[2]
    after = snapshot()
    assert after["attempts"] == after["receipts"] == 3
    assert after["cards"] == [("cal-1", 1, 1), ("cal-2", 1, 1)]
    assert after["states"] == [(2, 0, 1, 3)]


def test_fsrs_scheduler_failure_is_fatal_in_transaction(answer_db, monkeypatch):
    def failed(*args):
        raise RuntimeError("scheduler failed")
    monkeypatch.setattr("quiz.review._scheduler.review_card", failed)
    before = snapshot()
    with pytest.raises(RuntimeError, match="scheduler failed"):
        quiz.submit_answer("confirmed", "A", "thread", "receipt")
    assert snapshot() == before


def test_cache_invalidation_happens_after_commit_and_failure_keeps_result(answer_db, monkeypatch):
    calls = []

    def invalidate(*keys):
        calls.append(snapshot()["attempts"])
        raise RuntimeError("cache unavailable")

    monkeypatch.setattr("storage.cache.delete_keys", invalidate)
    result = quiz.submit_answer("confirmed", "A", "thread", "receipt")
    assert quiz.submit_answer("confirmed", "A", "thread", "receipt") == result
    assert calls == [1, 1]
    assert snapshot()["attempts"] == 1


def test_retrieval_prepares_full_receipt_without_writer_lock(answer_db, monkeypatch):
    calls = []

    def retrieve(question):
        # A second connection can write while optional retrieval runs.
        with db.session() as session:
            session.add(KnowledgePoint(id="retrieval-check", name="check", domain="security"))
            session.commit()
        calls.append(question["id"])
        return [{"source": "lecture", "page": 4, "domain": "security", "text": "evidence"}]

    monkeypatch.setattr("quiz.grader.related_chunks", retrieve)
    result = quiz.submit_answer("confirmed", "A", "thread", "receipt")
    assert result["related_chunks"] == [{"source": "lecture", "page": 4, "domain": "security", "text": "evidence"}]
    assert quiz.submit_answer("confirmed", "A", "thread", "receipt") == result
    assert calls == ["confirmed"]


def test_receipt_insert_failure_rolls_back_all_learning(answer_db):
    from sqlalchemy import event

    def fail_receipt(*args):
        raise RuntimeError("receipt failed")

    event.listen(AnswerSubmission, "before_insert", fail_receipt)
    before = snapshot()
    try:
        with pytest.raises(RuntimeError, match="receipt failed"):
            quiz.submit_answer("confirmed", "A", "thread", "receipt")
    finally:
        event.remove(AnswerSubmission, "before_insert", fail_receipt)
    assert snapshot() == before


@pytest.mark.parametrize("key", ["", " ", "id ", "id\t", "id中文", "id!", "a" * 129])
def test_invalid_submission_keys_do_not_write(answer_db, key):
    before = snapshot()
    with pytest.raises(ValueError, match="submission_id"):
        quiz.submit_answer("confirmed", "A", "thread", key)
    assert snapshot() == before


def test_submission_ids_are_case_sensitive(answer_db):
    quiz.submit_answer("confirmed", "A", "thread", "PracticeA")
    quiz.submit_answer("confirmed", "A", "thread", "practicea")
    assert snapshot()["attempts"] == snapshot()["receipts"] == 2


def test_commit_failure_does_not_leave_receipt_or_side_effects(answer_db, monkeypatch):
    from sqlalchemy import event
    engine, _ = answer_db

    def failing_commit(connection):
        raise RuntimeError("commit failed")

    event.listen(engine, "commit", failing_commit)
    before = snapshot()
    try:
        with pytest.raises(RuntimeError, match="commit failed"):
            quiz.submit_answer("confirmed", "A", "thread", "receipt")
    finally:
        event.remove(engine, "commit", failing_commit)
    assert snapshot() == before
    quiz.submit_answer("confirmed", "A", "thread", "receipt")
    assert snapshot()["attempts"] == 1


def test_database_serialization_across_processes(answer_db):
    _, path = answer_db
    script = '''
import sys
from types import SimpleNamespace
from sqlalchemy import create_engine
from storage import db, cache
import quiz
import quiz.grader
db.override_engine(create_engine('sqlite:///' + sys.argv[1]))
question = {'id': 'confirmed', 'source': 'test', 'stem': 'test', 'answer': 'B', 'domain': 'security'}
quiz.QuestionBank.get = lambda: SimpleNamespace(get_by_id=lambda _: question)
quiz.grader.related_chunks = lambda _: []
cache.delete_keys = lambda *_: None
import json
print(json.dumps(quiz.submit_answer('confirmed', 'A', 'thread', 'receipt'), sort_keys=True))
'''
    env = {**os.environ, "PYTHONUTF8": "1"}
    workers = [subprocess.Popen([sys.executable, "-X", "utf8", "-c", script, str(path)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
               for _ in range(2)]
    outputs = []
    for worker in workers:
        stdout, stderr = worker.communicate(timeout=60)
        assert worker.returncode == 0, stderr
        outputs.append(json.loads(stdout.strip()))
    assert outputs[0] == outputs[1]
    after = snapshot()
    assert after["attempts"] == after["receipts"] == 1
    assert after["cards"] == [("confirmed", 1, 1)]
    assert after["states"] == [(1, 0, 1, 2)]
