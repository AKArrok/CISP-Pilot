"""Direct tests for storage.diagnostics: scoped, ordered, paginated summaries."""
import json

import pytest
from sqlalchemy import create_engine

from storage import db, diagnostics
from storage.models import Base, DiagnosticSession


@pytest.fixture()
def diagnostics_db(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'diagnostics.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    db.override_engine(engine)
    yield engine
    engine.dispose()


_SESSION_SEQUENCE = iter(f"diag-{index:04d}" for index in range(1000))


def _add_session(thread_id: str, *, status="completed", domains=("信息安全管理",),
                 responses=(), max_questions=12, created_at=1.0) -> str:
    with db.session() as session:
        row = DiagnosticSession(
            id=next(_SESSION_SEQUENCE),
            thread_id=thread_id, status=status,
            selected_domains=json.dumps(list(domains)),
            self_report="{}", question_ids="[]",
            responses=json.dumps(list(responses)),
            max_questions=max_questions,
            created_at=created_at, updated_at=created_at,
        )
        session.add(row)
        session.commit()
        return row.id


def test_list_returns_thread_scoped_summaries(diagnostics_db):
    _add_session("thread-a", created_at=1.0)
    _add_session("thread-a", status="active", created_at=2.0)
    _add_session("thread-b", created_at=3.0)
    result = diagnostics.list_diagnostics("thread-a")
    assert len(result["items"]) == 2
    assert {_session_thread(item["session_id"]) for item in result["items"]} == {"thread-a"}
    for item in result["items"]:
        assert item["selected_domains"] == ["信息安全管理"]
        assert item["progress"]["max_questions"] == 12


def _session_thread(session_id: str) -> str:
    with db.session() as session:
        return session.get(DiagnosticSession, session_id).thread_id


def test_list_orders_newest_first_with_tiebreak_on_id(diagnostics_db):
    older = _add_session("thread-a", created_at=1.0)
    newer = _add_session("thread-a", created_at=9.0)
    result = diagnostics.list_diagnostics("thread-a")
    assert [item["session_id"] for item in result["items"]] == [newer, older]


def test_list_counts_answered_responses(diagnostics_db):
    responses = [{"question_id": f"q{i}"} for i in range(3)]
    _add_session("thread-a", responses=responses, max_questions=12)
    result = diagnostics.list_diagnostics("thread-a")
    assert result["items"][0]["progress"] == {"answered": 3, "max_questions": 12}


def test_list_pagination_reports_has_more_and_next_offset(diagnostics_db):
    ids = [_add_session("thread-a", created_at=float(index)) for index in range(5)]
    page_one = diagnostics.list_diagnostics("thread-a", limit=2, offset=0)
    assert len(page_one["items"]) == 2
    assert page_one["has_more"] is True
    assert page_one["next_offset"] == 2
    assert [item["session_id"] for item in page_one["items"]] == list(reversed(ids))[:2]

    page_two = diagnostics.list_diagnostics("thread-a", limit=2, offset=2)
    assert page_two["has_more"] is True
    assert page_two["next_offset"] == 4

    page_three = diagnostics.list_diagnostics("thread-a", limit=2, offset=4)
    assert len(page_three["items"]) == 1
    assert page_three["has_more"] is False
    assert page_three["next_offset"] is None


def test_list_exact_boundary_has_no_more(diagnostics_db):
    for index in range(3):
        _add_session("thread-a", created_at=float(index))
    result = diagnostics.list_diagnostics("thread-a", limit=3)
    assert len(result["items"]) == 3
    assert result["has_more"] is False
    assert result["next_offset"] is None


def test_list_unknown_thread_returns_empty(diagnostics_db):
    result = diagnostics.list_diagnostics("thread-nobody")
    assert result == {"items": [], "has_more": False, "next_offset": None}


def test_list_empty_session_shows_zero_progress(diagnostics_db):
    _add_session("thread-a", responses=[], max_questions=0)
    result = diagnostics.list_diagnostics("thread-a")
    assert result["items"][0]["progress"] == {"answered": 0, "max_questions": 0}
    assert result["items"][0]["status"] == "completed"
