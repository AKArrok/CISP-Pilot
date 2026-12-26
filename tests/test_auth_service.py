"""Real password/session storage in an isolated DB; no HTTP enforcement claims."""
from datetime import datetime, timedelta, timezone
import hashlib

import pytest
from sqlalchemy import create_engine, select, update

from storage import auth, db, repos
from storage.models import Base


@pytest.fixture
def identity_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'identity.db'}")
    Base.metadata.create_all(engine)
    previous = (db._engine, db._SessionLocal, db._backend, db._schema_ready)
    db.override_engine(engine)
    yield engine
    db._engine, db._SessionLocal, db._backend, db._schema_ready = previous
    engine.dispose()


def test_password_has_random_salt_and_rejects_wrong_or_malformed_hash():
    password = "correct-horse-battery-密码"
    first, second = auth.hash_password(password), auth.hash_password(password)
    assert first != second and password not in first
    assert auth.verify_password(password, first)
    assert not auth.verify_password("incorrect-password", first)
    assert not auth.verify_password(password, first.replace("131072", "2147483648"))
    assert not auth.verify_password(password, "malformed")
    with pytest.raises(ValueError):
        auth.hash_password("short")


def test_password_work_has_a_process_concurrency_bound(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    import time

    active, peak = 0, 0
    lock = threading.Lock()

    def derive(*args, **kwargs):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return bytes(32)

    monkeypatch.setattr(auth.hashlib, "scrypt", derive)
    with ThreadPoolExecutor(max_workers=6) as executor:
        list(executor.map(auth.hash_password, ["long-enough-password"] * 6))
    assert peak == 2 and active == 0


def test_login_tokens_are_hashed_distinct_and_logout_revokes_only_one(identity_db):
    from storage.models import WebSession

    user = auth.register(" Alice ", "correct-horse-battery-staple")
    assert user["username"] == "alice" and "password_hash" not in user
    first = auth.login("ALICE", "correct-horse-battery-staple")
    second = auth.login("alice", "correct-horse-battery-staple")
    assert first["session_token"] != second["session_token"]
    assert first["csrf_token"] != second["csrf_token"]
    assert auth.current_user(first["session_token"]) == user
    with db.session() as session:
        stored = list(session.scalars(select(WebSession)))
        assert len(stored) == 2
        assert {row.token_hash for row in stored} == {
            hashlib.sha256(result["session_token"].encode("ascii")).hexdigest()
            for result in (first, second)
        }
    assert auth.logout(first["session_token"])
    assert auth.current_user(first["session_token"]) is None
    assert auth.current_user(second["session_token"]) == user


def test_expiry_invalid_credentials_and_duplicate_registration(identity_db):
    from storage.models import WebSession

    auth.register("bob", "correct-horse-battery-staple")
    with pytest.raises(ValueError, match="unavailable"):
        auth.register("BOB", "another-long-password")
    assert auth.login("bob", "incorrect-password") is None
    assert auth.login("unknown", "incorrect-password") is None
    assert auth.current_user("not-a-session-token") is None
    assert auth.logout("not-a-session-token") is False
    result = auth.login("bob", "correct-horse-battery-staple")
    with db.session() as session:
        session.execute(update(WebSession).values(
            expires_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1),
        ))
        session.commit()
    assert auth.current_user(result["session_token"]) is None
    assert repos.get_user_by_username("bob") is not None
