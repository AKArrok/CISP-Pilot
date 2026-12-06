"""Direct tests for storage.submissions thread serialization primitives."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from storage import db
from storage.models import Base, Thread
from storage.submissions import (
    answer_transaction,
    lock_thread,
    thread_transaction,
)


def _now(offset_seconds: float = 0.0) -> datetime:
    return datetime.fromtimestamp(1000.0 + offset_seconds, tz=timezone.utc)


@pytest.fixture()
def submissions_db(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'submissions.db'}",
        connect_args={"check_same_thread": False, "timeout": 1},
    )
    Base.metadata.create_all(engine)
    db.override_engine(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def thread_row(submissions_db):
    with db.session() as session:
        session.add(Thread(id="thread-1", owner_user_id="user-1", created_at=_now()))
        session.commit()
    return "thread-1"


def test_answer_transaction_commits_and_rollback_on_error(submissions_db, thread_row):
    with answer_transaction(thread_row) as session:
        session.add(Thread(id="thread-2", owner_user_id="user-1", created_at=_now(1)))
    with db.session() as check:
        assert check.get(Thread, "thread-2") is not None

    with pytest.raises(RuntimeError, match="injected failure"):
        with answer_transaction(thread_row) as session:
            session.add(Thread(id="thread-3", owner_user_id="user-1", created_at=_now(2)))
            raise RuntimeError("injected failure")
    with db.session() as check:
        assert check.get(Thread, "thread-3") is None


def test_lock_thread_acquire_then_same_transaction_reentry(submissions_db, thread_row):
    with answer_transaction(thread_row) as session:
        first_transaction = session.get_transaction()
        lock_thread(session, thread_row)
        assert session.info["thread_lock_transaction"] is first_transaction

        # Re-locking the same thread inside the same transaction is a no-op
        # and must not try to BEGIN IMMEDIATE again (would fail: already active).
        lock_thread(session, thread_row)
        assert session.info["locked_threads"] == {thread_row}


def test_lock_thread_requires_transaction_to_precede_reads(submissions_db, thread_row):
    # The guard: SQLite must not allow reads inside the transaction before the lock.
    from sqlalchemy import text

    with answer_transaction(thread_row):
        pass
    with db.session() as session:
        session.execute(text("BEGIN"))
        with pytest.raises(RuntimeError, match="Thread lock must precede SQLite transaction reads"):
            lock_thread(session, thread_row)


def test_sqlite_lock_is_immediate_not_deferred(submissions_db, thread_row):
    # BEGIN IMMEDIATE takes the write lock up front, so a second connection
    # cannot even read past its own deferred transaction into a stale snapshot:
    # its write must block/fail while the lock holder is active.
    import threading

    holder_ready = threading.Event()
    release = threading.Event()
    holder_error = []

    def holder():
        try:
            with answer_transaction(thread_row) as session:
                lock_thread(session, thread_row)
                holder_ready.set()
                release.wait(timeout=5)
        except Exception as error:  # pragma: no cover - diagnostic path
            holder_error.append(error)
        finally:
            holder_ready.set()

    thread = threading.Thread(target=holder)
    thread.start()
    try:
        assert holder_ready.wait(timeout=5)
        contender = create_engine(
            submissions_db.url,
            connect_args={"check_same_thread": False, "timeout": 0.2},
        )
        try:
            with contender.connect() as connection:
                with pytest.raises(OperationalError):
                    connection.exec_driver_sql("BEGIN IMMEDIATE")
        finally:
            contender.dispose()
    finally:
        release.set()
        thread.join(timeout=5)
    assert holder_error == []


def test_thread_transaction_owns_commit_without_explicit_session(submissions_db, thread_row):
    with thread_transaction(thread_row) as session:
        session.add(Thread(id="thread-owned", owner_user_id="user-1", created_at=_now(3)))
    with db.session() as check:
        assert check.get(Thread, "thread-owned") is not None


def test_thread_transaction_reuses_caller_session_and_locks_once(submissions_db, thread_row):
    with db.session() as session:
        with thread_transaction(thread_row, session=session) as reused:
            assert reused is session
            assert session.info["locked_threads"] == {thread_row}
        # Caller-owned session: the context manager must not commit or close it.
        assert session.in_transaction()
        session.add(Thread(id="thread-caller", owner_user_id="user-1", created_at=_now(4)))
        session.commit()
    with db.session() as check:
        assert check.get(Thread, "thread-caller") is not None


def test_thread_transaction_rolls_back_caller_failure(submissions_db, thread_row):
    with pytest.raises(ValueError, match="injected submit failure"):
        with thread_transaction(thread_row) as session:
            session.add(Thread(id="thread-dropped", owner_user_id="user-1", created_at=_now(5)))
            raise ValueError("injected submit failure")
    with db.session() as check:
        assert check.get(Thread, "thread-dropped") is None
