"""Storage faults must not be reinterpreted as ordinary quiz fallback."""
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy import create_engine

import quiz
from http_auth_helpers import isolated_database
from storage.models import Base


def unavailable(*args, **kwargs):
    raise OperationalError("SELECT private", {}, RuntimeError("database unavailable"))


@pytest.mark.parametrize("mode, target", [
    ("weak", "quiz.review.due_rows"),
    ("random", "quiz.calibration.next_question"),
])
def test_storage_fault_does_not_return_fallback_question(monkeypatch, mode, target):
    monkeypatch.setattr(target, unavailable)
    monkeypatch.setattr(quiz.QuestionBank, "get", lambda: object())

    def forbidden(*args, **kwargs):
        raise AssertionError("database failure must not reach ordinary selection")

    monkeypatch.setattr(quiz, "next_question", forbidden)
    with pytest.raises(OperationalError):
        quiz.get_next_question(mode=mode, thread_id="test-owner")


@pytest.mark.parametrize("target", [
    "storage.repos.effective_question_attribution",
    "storage.repos.calibration_for_question",
])
def test_storage_fault_does_not_grade_as_unverified(tmp_path, monkeypatch, target):
    monkeypatch.setattr(quiz.QuestionBank, "get", lambda: SimpleNamespace(
        get_by_id=lambda _: {"id": "q1"},
    ))
    monkeypatch.setattr("storage.repos.effective_question_attribution", lambda *args, **kwargs: None)
    monkeypatch.setattr(target, unavailable)

    def forbidden(*args, **kwargs):
        raise AssertionError("database failure must not reach grading or insert an attempt")

    monkeypatch.setattr(quiz, "grade", forbidden)
    engine = create_engine(f"sqlite:///{(tmp_path / 'quiz-storage-fault.sqlite').as_posix()}")
    Base.metadata.create_all(engine)
    try:
        with isolated_database(engine):
            with pytest.raises(OperationalError):
                quiz.submit_answer("q1", "A", "test-owner")
    finally:
        engine.dispose()


def test_storage_fault_does_not_drop_last_wrong_choice(monkeypatch):
    monkeypatch.setattr("storage.repos.last_wrong_choice", unavailable)
    with pytest.raises(OperationalError):
        quiz._last_wrong_choice("test-owner", "q1")


def test_grade_does_not_report_success_when_review_storage_fails(monkeypatch):
    from quiz.grader import grade

    monkeypatch.setattr("quiz.store.record_attempt", lambda **kwargs: 1)
    monkeypatch.setattr("quiz.review.update_card", unavailable)
    with pytest.raises(OperationalError):
        grade({"id": "q1", "stem": "test", "answer": "A"}, "A", include_related=False)


def test_due_selector_does_not_fallback_on_storage_failure(monkeypatch):
    from quiz.selector import _pick_due_card

    monkeypatch.setattr("config.ENABLE_FSRS_REVIEW", True)
    monkeypatch.setattr("quiz.review.due_rows", unavailable)
    with pytest.raises(OperationalError):
        _pick_due_card(object(), None, "test-owner")


def test_calibration_review_does_not_hide_storage_failure(monkeypatch):
    from quiz.calibration import _update_confirmed_review_cards

    monkeypatch.setattr("storage.repos.question_attribution", lambda _, **kwargs: None)
    monkeypatch.setattr("quiz.review.update_card", unavailable)
    with pytest.raises(OperationalError):
        _update_confirmed_review_cards("test-owner", {
            "_applied_question_ids": ["q1"],
            "answered_evidence": [{"question_id": "q1", "correct": True}],
        })
