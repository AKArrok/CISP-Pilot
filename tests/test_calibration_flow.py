"""Direct tests for quiz.calibration scheduling and evidence confirmation."""
import time

import pytest
from sqlalchemy import create_engine

import config
from quiz import calibration
from storage import db, repos
from storage.models import (
    Base,
    CalibrationHypothesis,
    KnowledgePoint,
    QuestionAttribution,
)


@pytest.fixture()
def calibration_store(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'calibration-flow.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    db.override_engine(engine)

    monkeypatch.setattr(config, "ENABLE_CALIBRATION", True)
    monkeypatch.setattr(config, "CALIBRATION_MAX_INSERTIONS", 10)
    monkeypatch.setattr(config, "CALIBRATION_MIN_ATTEMPT_GAP", 1)
    monkeypatch.setattr(config, "CALIBRATION_MAX_PENDING", 3)
    yield engine
    engine.dispose()


def test_calibration_lookup_finds_first_match_beyond_queue_page(calibration_store):
    with db.session() as session:
        for i in range(102):
            session.add(CalibrationHypothesis(
                thread_id="owner", knowledge_point_id=f"point-{i}", trigger_question_id="trigger",
                trigger_correct=False, created_at=min(i, 100), updated_at=i,
                evidence_json='[{"question_id":"target"}]' if i >= 100 else '[]',
            ))
        session.commit()
    match = repos.calibration_for_question("owner", "target")
    assert match["knowledge_point_id"] == "point-100"
    assert repos.calibration_for_question("other", "target") is None
    assert repos.calibration_for_question("owner", "missing") is None


def _add_point(point_id: str, domain: str = "信息安全管理") -> None:
    with db.session() as session:
        session.add(KnowledgePoint(
            id=point_id, domain=domain, name=point_id, status="active",
            evidence_count=2, question_count=2,
        ))
        session.commit()


def _confirm(question_id: str, point_id: str, domain: str = "信息安全管理") -> None:
    with db.session() as session:
        session.add(QuestionAttribution(
            question_id=question_id, candidate_point_id=point_id,
            candidate_domain=domain, attribution_status="confirmed",
            agreement_count=2, evidence_json='{"routes": {}}', reason="test",
            classifier_version="test", created_at=1.0, updated_at=1.0,
        ))
        session.commit()


class FakeBank:
    """Deterministic in-memory question bank; ids sort defines scheduling."""

    def __init__(self, questions):
        self._questions = questions

    def all(self, domain=None):
        return [q for q in self._questions if domain is None or q["domain"] == domain]

    def get_by_id(self, question_id):
        return next((q for q in self._questions if q["id"] == question_id), None)


def _question(question_id, *, domain="信息安全管理", needs_review=False, dup_of=None):
    return {
        "id": question_id, "source": "test", "domain": domain,
        "stem": question_id, "options": {"A": "错", "B": "对"},
        "answer": "B", "analysis": "分析",
        "needs_review": needs_review, "dup_of": dup_of,
    }


def _seed_hypothesis(thread_id: str, point_id: str, trigger: str, *,
                     evidence=None, presentation_count=0,
                     with_trigger_attempt=True) -> int:
    """Create a pending hypothesis the way a probable wrong answer does.

    The raw trigger attempt is recorded first: ``attempt_count(since=...)``
    (the CALIBRATION_MIN_ATTEMPT_GAP gate) counts it, so without it a freshly
    presented hypothesis could never be answered and re-scheduled in tests.
    """
    if with_trigger_attempt:
        from quiz.store import record_attempt
        record_attempt(
            thread_id, trigger, "test", "信息安全管理", trigger, "A", False,
            attribution_status="probable", profile_applied=False,
        )
    with db.session() as session:
        row = CalibrationHypothesis(
            thread_id=thread_id, knowledge_point_id=point_id,
            trigger_question_id=trigger, trigger_correct=False,
            status="pending", evidence_json="[]", calibration_reason="probable",
            presentation_count=presentation_count,
            created_at=time.time(), updated_at=time.time(),
        )
        session.add(row)
        session.commit()
        hypothesis_id = row.id
    if evidence:
        for question_id, correct in evidence:
            repos.record_calibration_evidence(hypothesis_id, question_id, correct)
    return hypothesis_id


def _answer(thread_id: str, question_id: str, correct: bool, *,
            attribution_status: str = "confirmed",
            calibration_id: int | None = None) -> int | None:
    """Record a raw learner attempt the way quiz.submit_answer does."""
    from quiz.store import record_attempt
    return record_attempt(
        thread_id, question_id, "test", "信息安全管理",
        question_id, "A", correct,
        attribution_status=attribution_status,
        profile_applied=False,
        calibration_id=calibration_id,
    )


def _evidence_answer(thread_id: str, hypothesis: dict, question_id: str,
                     correct: bool) -> dict | None:
    # A small delay orders answered_at strictly after last_presented_at, the
    # same wall-clock ordering the real asynchronous submit flow provides.
    time.sleep(0.01)
    attempt_id = _answer(
        thread_id, question_id, correct,
        attribution_status="confirmed", calibration_id=hypothesis["id"],
    )
    return calibration.record_answer(
        thread_id, question_id, correct, attempt_id=attempt_id,
    )


def test_next_question_disabled_feature_returns_none(calibration_store, monkeypatch):
    monkeypatch.setattr(config, "ENABLE_CALIBRATION", False)
    _add_point("kp-off")
    _confirm("q-off", "kp-off")
    _seed_hypothesis("t-off", "kp-off", "trigger")
    bank = FakeBank([_question("q-off")])
    assert calibration.next_question("t-off", bank) is None


def test_next_question_picks_lowest_id_confirmed_question_excluding_trigger(calibration_store):
    _add_point("kp-a")
    for question_id in ("trigger", "q-b", "q-a"):
        _confirm(question_id, "kp-a")
    _seed_hypothesis("t-a", "kp-a", "trigger")
    bank = FakeBank([_question("q-b"), _question("q-a"), _question("trigger")])
    result = calibration.next_question("t-a", bank)
    assert result is not None
    question, meta = result
    assert question["id"] == "q-a"  # sorted lowest confirmed id, trigger excluded
    assert meta["calibration_id"]
    assert meta["calibration_progress"]["required"] == config.ATTRIBUTION_CALIBRATION_MIN_EVIDENCE
    assert meta["calibration_progress"]["presented"] == 1


def test_next_question_skips_unreliable_and_domain_filtered_questions(calibration_store):
    _add_point("kp-b")
    _confirm("q-reliable", "kp-b")
    _seed_hypothesis("t-b", "kp-b", "trigger")
    bank = FakeBank([
        _question("q-review", needs_review=True),
        _question("q-dup", dup_of="trigger"),
        _question("q-noanswer", ),
        _question("q-otherdomain", domain="网络安全"),
    ])
    bank._questions[2]["answer"] = ""
    # Other-domain filter leaves no candidate: pending must survive for a later
    # unfiltered scheduling pass, not be silently resolved.
    assert calibration.next_question("t-b", bank, domain="网络安全") is None
    assert repos.pending_calibrations("t-b")[0]["status"] == "pending"
    # Unfiltered: the only reliable question wins.
    bank._questions.append(_question("q-reliable"))
    question, _meta = calibration.next_question("t-b", bank)
    assert question["id"] == "q-reliable"


def test_next_question_resume_does_not_double_present(calibration_store):
    _add_point("kp-c")
    _confirm("q-c1", "kp-c")
    hypothesis_id = _seed_hypothesis("t-c", "kp-c", "trigger")
    bank = FakeBank([_question("q-c1")])
    first = calibration.next_question("t-c", bank)
    assert first is not None and first[0]["id"] == "q-c1"
    # The answer has not been recorded yet (correct is None): refreshing must
    # return the same question without inflating presentation_count.
    again = calibration.next_question("t-c", bank)
    assert again is not None and again[0]["id"] == "q-c1"
    assert again[1]["calibration_progress"]["presented"] == 1
    with db.session() as session:
        row = session.get(CalibrationHypothesis, hypothesis_id)
        assert row.presentation_count == 1


def test_next_question_resolves_inconclusive_when_no_domain_and_no_candidates(calibration_store):
    _add_point("kp-d")
    hypothesis_id = _seed_hypothesis("t-d", "kp-d", "trigger")
    bank = FakeBank([_question("q-anything")])  # not confirmed for the point
    assert calibration.next_question("t-d", bank) is None
    with db.session() as session:
        row = session.get(CalibrationHypothesis, hypothesis_id)
        assert row.status == "inconclusive"


def test_next_question_respects_attempt_gap_after_presentation(calibration_store, monkeypatch):
    _add_point("kp-e")
    _confirm("q-e1", "kp-e")
    hypothesis_id = _seed_hypothesis("t-e", "kp-e", "trigger")
    bank = FakeBank([_question("q-e1")])
    question, _ = calibration.next_question("t-e", bank)
    assert question["id"] == "q-e1"
    attempt_id = _answer("t-e", "q-e1", True, calibration_id=hypothesis_id)
    calibration.record_answer("t-e", "q-e1", True, attempt_id=attempt_id)
    monkeypatch.setattr(config, "CALIBRATION_MIN_ATTEMPT_GAP", 99)
    # With no confirmed alternative question the scheduler legitimately finds
    # nothing; the gap must gate the alternative once it exists.
    assert calibration.next_question("t-e", bank) is None
    _confirm("q-e2", "kp-e")
    bank._questions.append(_question("q-e2"))
    assert calibration.next_question("t-e", bank) is None  # gap=99 still blocks
    monkeypatch.setattr(config, "CALIBRATION_MIN_ATTEMPT_GAP", 1)
    # Gap satisfied: second evidence question can be scheduled.
    assert calibration.next_question("t-e", bank) is not None


def test_record_answer_unknown_question_returns_none(calibration_store):
    _add_point("kp-f")
    _seed_hypothesis("t-f", "kp-f", "trigger")
    assert calibration.record_answer("t-f", "q-unrelated", True) is None


def test_record_answer_confirming_evidence_resolves_hypothesis(calibration_store):
    _add_point("kp-g")
    for question_id in ("trigger", "q-g1", "q-g2"):
        _confirm(question_id, "kp-g")
    hypothesis_id = _seed_hypothesis("t-g", "kp-g", "trigger")
    bank = FakeBank([_question("q-g1"), _question("q-g2")])
    hypothesis = repos.pending_calibrations("t-g")[0]
    calibration.next_question("t-g", bank)
    first = _evidence_answer("t-g", hypothesis, "q-g1", False)
    assert first["calibration_progress"]["answered"] == 1
    assert first["calibration_progress"]["status"] == "pending"
    calibration.next_question("t-g", bank)
    second = _evidence_answer("t-g", hypothesis, "q-g2", False)
    assert second["calibration_progress"]["status"] == "confirmed"
    with db.session() as session:
        assert session.get(CalibrationHypothesis, hypothesis_id).status == "confirmed"


def test_record_answer_inconsistent_evidence_never_confirms(calibration_store):
    _add_point("kp-h")
    for question_id in ("trigger", "q-h1", "q-h2"):
        _confirm(question_id, "kp-h")
    hypothesis_id = _seed_hypothesis("t-h", "kp-h", "trigger")
    bank = FakeBank([_question("q-h1"), _question("q-h2")])
    hypothesis = repos.pending_calibrations("t-h")[0]
    calibration.next_question("t-h", bank)
    _evidence_answer("t-h", hypothesis, "q-h1", True)
    calibration.next_question("t-h", bank)
    updated = _evidence_answer("t-h", hypothesis, "q-h2", False)
    # Opposite outcomes are recorded as evidence but cannot confirm.
    assert updated["calibration_progress"]["status"] == "pending"
    assert updated["calibration_progress"]["consistent"] == 1
    with db.session() as session:
        assert session.get(CalibrationHypothesis, hypothesis_id).status == "pending"
