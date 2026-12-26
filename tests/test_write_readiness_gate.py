"""Writes require migrated storage and valid assets before auth or route handling."""

from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError

import config
import server
from http_auth_helpers import authenticated_http, isolated_database
from storage import auth, db
from storage.models import Base


POSTS = {
    "/api/auth/register": {"username": "new-user", "password": "a-safe-test-password"},
    "/api/auth/login": {"username": "new-user", "password": "a-safe-test-password"},
    "/api/auth/logout": {},
    "/api/threads": {},
    "/chat/stream": {"thread_id": "owned-thread", "query": "test"},
    "/quiz/next": {"thread_id": "owned-thread"},
    "/quiz/answer": {"thread_id": "owned-thread", "question_id": "q1", "choice": "A", "submission_id": "gate-probe"},
    "/diagnostic/start": {"thread_id": "owned-thread", "selected_domains": ["D1"], "start_id": "gate-probe"},
    "/diagnostic/{session_id}/next": {},
    "/diagnostic/{session_id}/answer": {"question_id": "q1", "choice": "A"},
    "/api/attributions/{question_id}/correction": {
        "thread_id": "owned-thread", "corrected_point_id": "kp1",
    },
}


@pytest.fixture
def engine(tmp_path):
    candidate = create_engine(f"sqlite:///{(tmp_path / 'gate.sqlite').as_posix()}")
    Base.metadata.create_all(candidate)
    with isolated_database(candidate):
        yield candidate
    candidate.dispose()


def _set_revision(engine, revision):
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "create table alembic_version (version_num varchar(32) not null)"
        )
        connection.exec_driver_sql(
            "insert into alembic_version (version_num) values (?)", (revision,),
        )


def _snapshot(engine):
    with engine.connect() as connection:
        return {
            table.name: sorted(tuple(row) for row in connection.execute(select(table)))
            for table in Base.metadata.sorted_tables
        }


@pytest.mark.parametrize("failure", ["missing_revision", "old_revision", "assets", "database"])
def test_unready_posts_stop_before_auth_handlers_or_mutations(engine, monkeypatch, failure):
    if failure != "missing_revision":
        _set_revision(engine, "old-revision" if failure == "old_revision" else db.SCHEMA_HEAD)
    signed_in = authenticated_http(server.app)
    signed_in.own_thread("owned-thread")
    public = TestClient(server.app, base_url=config.CISP_PUBLIC_ORIGIN)
    public.headers["Origin"] = config.CISP_PUBLIC_ORIGIN
    before = _snapshot(engine)

    validate_assets = Mock()
    monkeypatch.setattr("data_ingest.manifest.validate_index", validate_assets)
    secret = "mysql://private-user:private-password@host/db D:/private/index.npz"
    if failure == "assets":
        validate_assets.side_effect = RuntimeError(secret)
    elif failure == "database":
        monkeypatch.setattr(db, "get_engine", Mock(side_effect=RuntimeError(secret)))

    authenticate = Mock(side_effect=AssertionError("authentication ran before readiness"))
    monkeypatch.setattr(auth, "current_user", authenticate)
    handlers = []
    routes = [
        route for route in [*server.app.routes, *server.auth_router.routes]
        if "POST" in getattr(route, "methods", set())
    ]
    assert {route.path for route in routes} == set(POSTS)
    for route in routes:
        handler = Mock(side_effect=AssertionError(f"unready handler ran: {route.path}"))
        monkeypatch.setattr(route.dependant, "call", handler)
        handlers.append(handler)
    for name in ("register", "login", "logout"):
        operation = Mock(side_effect=AssertionError(f"unready auth operation ran: {name}"))
        monkeypatch.setattr(auth, name, operation)
        handlers.append(operation)

    for client in (public, signed_in.client):
        for path, payload in POSTS.items():
            path = path.replace("{session_id}", "diagnostic-1").replace("{question_id}", "q1")
            response = client.post(path, json=payload)
            assert response.status_code == 503, (path, response.text)
            assert response.json() == {"status": "unavailable", "message": "Service unavailable"}
            assert response.headers["Cache-Control"] == "no-store"
            assert "Set-Cookie" not in response.headers
            assert secret not in response.text

    assert _snapshot(engine) == before
    authenticate.assert_not_called()
    for handler in handlers:
        handler.assert_not_called()


def test_database_probe_failure_is_safe_503_for_public_and_authenticated_readiness(engine, monkeypatch):
    signed_in = authenticated_http(server.app)
    secret = "mysql://private-user:private-password@host/db D:/private/index.npz"
    monkeypatch.setattr(db, "get_engine", Mock(side_effect=RuntimeError(secret)))
    validate_assets = Mock()
    monkeypatch.setattr("data_ingest.manifest.validate_index", validate_assets)

    public = signed_in.client.get("/api/ready")
    details = signed_in.client.get("/api/readiness")

    assert public.status_code == 503
    assert public.json() == {"status": "unavailable"}
    assert details.status_code == 503
    assert details.json()["status"] == "database_unavailable"
    assert details.json()["schema"]["migration_current"] is False
    assert details.json()["schema"]["error"] == "Database unavailable"
    assert secret not in public.text + details.text
    validate_assets.assert_not_called()


def test_asset_database_probe_failure_is_redacted(engine, monkeypatch):
    _set_revision(engine, db.SCHEMA_HEAD)
    signed_in = authenticated_http(server.app)
    secret = "mysql://private-user:private-password@host/db D:/private/database.sqlite"
    monkeypatch.setattr(
        "data_ingest.manifest.validate_index",
        Mock(side_effect=OperationalError("select questions", {}, RuntimeError(secret))),
    )

    public = signed_in.client.get("/api/ready")
    details = signed_in.client.get("/api/readiness")
    write = signed_in.client.post("/api/threads")

    assert public.status_code == details.status_code == write.status_code == 503
    assert public.json() == {"status": "unavailable"}
    assert details.json()["status"] == "database_unavailable"
    assert details.json()["assets"] == {"ready": False, "error": "Database unavailable"}
    assert secret not in public.text + details.text + write.text


def test_ready_auth_and_thread_writes_still_work(engine, monkeypatch):
    _set_revision(engine, db.SCHEMA_HEAD)
    monkeypatch.setattr("data_ingest.manifest.validate_index", lambda: None)
    monkeypatch.setattr("storage.cache.rate_limit", lambda *_args: (True, 1))
    client = TestClient(server.app, base_url=config.CISP_PUBLIC_ORIGIN)
    client.headers["Origin"] = config.CISP_PUBLIC_ORIGIN
    credentials = {"username": "healthy-user", "password": "a-safe-test-password"}

    assert client.post("/api/auth/register", json=credentials).status_code == 201
    login = client.post("/api/auth/login", json=credentials)
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    thread = client.post("/api/threads")
    assert thread.status_code == 201
    assert thread.json()["owner_user_id"] == login.json()["user"]["id"]
    assert client.post("/api/auth/logout").status_code == 204

    after = _snapshot(engine)
    assert len(after["users"]) == len(after["web_sessions"]) == len(after["threads"]) == 1
    assert auth.current_user(client.cookies.get("cisp_session", "")) is None


def test_authenticated_readiness_auth_storage_fault_returns_safe_503(engine, monkeypatch):
    signed_in = authenticated_http(server.app)
    monkeypatch.setattr(auth, "current_user", Mock(side_effect=OperationalError(
        "select private", {}, RuntimeError("private-credentials"),
    )))
    response = signed_in.client.get("/api/readiness")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "message": "Service unavailable"}
    assert response.headers["Cache-Control"] == "no-store"
    assert "private" not in response.text


@pytest.mark.parametrize("path", ["/chat/stream", "/quiz/next", "/quiz/answer", "/diagnostic/start"])
def test_ready_business_post_reaches_handler(engine, monkeypatch, path):
    _set_revision(engine, db.SCHEMA_HEAD)
    monkeypatch.setattr("data_ingest.manifest.validate_index", lambda: None)
    signed_in = authenticated_http(server.app)
    signed_in.own_thread("owned-thread")
    route = next(route for route in server.app.routes if getattr(route, "path", None) == path)
    handler = (AsyncMock if path == "/chat/stream" else Mock)(return_value={"accepted": True})
    monkeypatch.setattr(route.dependant, "call", handler)

    response = signed_in.client.post(path, json=POSTS[path])

    assert response.status_code == 200
    assert response.json() == {"accepted": True}
    handler.assert_called_once()


def test_database_failure_after_ready_probe_returns_safe_503(engine, monkeypatch):
    _set_revision(engine, db.SCHEMA_HEAD)
    monkeypatch.setattr("data_ingest.manifest.validate_index", lambda: None)
    signed_in = authenticated_http(server.app)
    signed_in.own_thread("owned-thread")
    route = next(route for route in server.app.routes if getattr(route, "path", None) == "/quiz/answer")
    secret = "mysql://private-user:private-password@host/db D:/private/database.sqlite"
    handler = Mock(side_effect=OperationalError("insert attempt", {}, RuntimeError(secret)))
    monkeypatch.setattr(route.dependant, "call", handler)

    response = signed_in.client.post("/quiz/answer", json=POSTS["/quiz/answer"])

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "message": "Service unavailable"}
    assert response.headers["Cache-Control"] == "no-store"
    assert secret not in response.text
    handler.assert_called_once()
