"""Offline contract for the optional analytics boundary."""

from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Event

import httpx
import pytest

import config
from storage import trends_http as api
from test_http_identity import accounts as accounts


def test_database_unavailable_during_authentication_is_not_a_missing_goal(accounts, monkeypatch):
    from unittest.mock import Mock

    from sqlalchemy.exc import OperationalError, ProgrammingError, TimeoutError

    _, (owner, _), (thread, _) = accounts
    unavailable = OperationalError("private statement", {}, Exception("internal address"))
    paths = ("stats/trend", "review/plan", "review/outlook", "review/goal/history")
    for error in (unavailable, TimeoutError("pool exhausted")):
        monkeypatch.setattr("storage.auth.current_user", Mock(side_effect=error))
        for path in paths:
            response = owner.get(f"/api/{path}", params={"thread_id": thread})
            assert response.status_code == 503
            assert response.headers["Cache-Control"] == "no-store"
            assert response.json() == {"status": "unavailable", "message": "Service unavailable"}
    error = ProgrammingError("bad query", {}, Exception("bad column"))
    monkeypatch.setattr("storage.auth.current_user", Mock(side_effect=error))
    with pytest.raises(ProgrammingError):
        owner.get("/api/stats/trend", params={"thread_id": thread})


def test_default_disabled_and_ownership_first(accounts, monkeypatch):
    _, (owner, other), (thread, _) = accounts

    def unexpected(*args, **kwargs):
        raise AssertionError("unexpected analytics call")

    monkeypatch.setitem(owner.app_state, "trend_client", httpx.MockTransport(unexpected))
    monkeypatch.setattr(config, "ANALYTICS_PORT", 9071)
    monkeypatch.setattr(config, "ANALYTICS_TOKEN", "x" * 32)
    url = f"/api/stats/trend?thread_id={thread}"
    assert not api.enabled()  # SQLite even with both settings
    assert owner.get(url).status_code == 503
    monkeypatch.setattr(api, "enabled", lambda: True)
    assert other.get(url).status_code == 404
    assert owner.get(url + "&days=31").status_code == 422
    slots = BoundedSemaphore(1)
    monkeypatch.setattr(api, "_slots", slots)
    with slots:
        assert owner.get(url).status_code == 503


def test_only_session_identity_and_valid_projection(accounts, monkeypatch):
    users, (owner, other), (thread, second) = accounts
    monkeypatch.setattr(api, "enabled", lambda: True)
    monkeypatch.setattr(config, "ANALYTICS_PORT", 9071)
    monkeypatch.setattr(config, "ANALYTICS_TOKEN", "s" * 32)
    days = [dict(date=f"2026-12-0{i}", attempts=1, correct=1) for i in range(1, 8)]
    domains = [dict(name="test", attempts=7, correct=7)]
    replies = iter(
        [
            None,
            [],
            dict(daily=days[:6], domains=[]),
            dict(daily=days, domains=[]),
            dict(daily=days[:1] * 7, domains=domains),
            dict(daily=days, domains=domains, debug="internal"),
        ]
    )

    def get(req):
        assert str(req.url).split("?")[0] == "http://127.0.0.1:9071/internal/trends"
        assert "cookie" not in req.headers
        assert req.headers["X-Analytics-Key"] == "s" * 32
        assert req.url.params["days"] == "7"
        if req.url.params["thread"] == second:
            assert req.headers["X-Owner-Id"] == users[1]["id"]
            return httpx.Response(302, headers={"Location": "http://invalid.invalid/"})
        assert req.url.params["thread"] == thread
        assert req.headers["X-Owner-Id"] == users[0]["id"]
        payload = next(replies)
        if payload is None:
            raise httpx.ReadTimeout("internal")
        return httpx.Response(200, json=payload, headers={"Set-Cookie": "probe=alice; Path=/"})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda self, req: get(req))
    monkeypatch.setattr(api, "_slots", BoundedSemaphore(1))
    url = f"/api/stats/trend?thread_id={thread}"
    with api.client_scope() as pool:
        for browser in (owner, other):
            monkeypatch.setitem(browser.app_state, "trend_client", pool)
        for _ in range(5):
            result = owner.get(url)
            assert result.status_code == 503 and "internal" not in result.text
        result = owner.get(url, headers={"X-Owner-Id": users[1]["id"], "X-Analytics-Key": "spoof"})
        assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
        assert result.json() == dict(daily=days, domains=domains)
        assert pool.cookies.get("probe") == "alice"
        assert other.get(f"/api/stats/trend?thread_id={second}").status_code == 503
    assert pool.is_closed


def test_outlook_ownership_projection_and_clearance_witness(accounts, monkeypatch):
    users, (owner, other), (thread, _) = accounts
    path = f"/api/review/outlook?thread_id={thread}"
    monkeypatch.setattr(api, "review_enabled", lambda: False)
    assert owner.get(path).status_code == 503
    assert other.get(path).status_code == 404
    monkeypatch.setattr(api, "review_enabled", lambda: True)
    projections = [
        dict(capacity=n, remaining=[0] * 6 + [max(0, 12 - n)]) for n in (5, 10, 12, 20)
    ]
    valid = dict(start="2026-12-29", dueNow=2, arrivals=[0] * 6 + [12],
                 minimumDaily=12, limitingDay="2027-01-04", projections=projections)
    bad = [
        dict(valid, arrivals=[0] * 6),
        dict(valid, dueNow=-1),
        dict(valid, minimumDaily=0, limitingDay=None, projections=projections[:2] + projections[3:]),
        dict(valid, projections=projections[::-1]),
        dict(valid, projections=[dict(projections[0], remaining=[0] * 7), *projections[1:]]),
        dict(valid, limitingDay="2027-01-05"),
        dict(valid, limitingDay="2026-12-29"),
    ]
    results = iter([*bad, dict(valid, private="excluded")])

    def fetch(request, response, user, endpoint, **params):
        assert user["id"] == users[0]["id"] and endpoint == "review/outlook"
        assert params == {"thread": thread}
        return httpx.Response(200, json=next(results)).content

    monkeypatch.setattr(api, "_fetch", fetch)
    for _ in bad:
        assert owner.get(path).status_code == 503
    assert owner.get(path, headers={"X-Owner-Id": users[1]["id"]}).json() == dict(valid, goal=None)


def test_goal_auth_csrf_validation_and_receipt_binding(accounts, monkeypatch):
    users, (owner, other), (thread, _) = accounts
    path = "/api/review/goal"
    change = dict(expectedVersion=0, capacity=10, submissionId="demo-first")
    payload = dict(change, thread_id=thread)
    monkeypatch.setattr(api, "review_enabled", lambda: True)
    monkeypatch.setattr(config, "ANALYTICS_GOALS_ENABLED", False)
    assert owner.post(path, json=payload).status_code == 503
    monkeypatch.setattr(config, "ANALYTICS_GOALS_ENABLED", True)
    assert other.post(path, json=payload).status_code == 404
    assert owner.post(path, json=payload, headers={"X-CSRF-Token": "bad"}).status_code == 403
    for invalid in [dict(capacity=-1), dict(capacity=True), dict(capacity=1.5),
                    dict(expectedVersion=-1), dict(submissionId="a b")]:
        assert owner.post(path, json={**payload, **invalid}).status_code == 422
    monkeypatch.setattr(api, "enabled", lambda: True)
    monkeypatch.setattr(config, "ANALYTICS_PORT", 9071)
    monkeypatch.setattr(config, "ANALYTICS_TOKEN", "s" * 32)
    replies = iter([(409, {}), (200, dict(version=2, capacity=10)),
                    (200, dict(version=1, capacity=20)), (200, dict(version=1, capacity=10, private=1))])

    def send(req):
        import json
        assert req.method == "POST" and req.url.path == "/internal/review/goal"
        assert req.headers["X-Owner-Id"] == users[0]["id"]
        assert "cookie" not in req.headers and req.url.params["thread"] == thread
        assert json.loads(req.content) == change
        status, data = next(replies)
        return httpx.Response(status, json=data)

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        monkeypatch.setitem(owner.app_state, "trend_client", client)
        for status in (409, 503, 503):
            assert owner.post(path, json=payload).status_code == status
        saved = owner.post(path, json=dict(payload, owner="spoof"))
        assert saved.json() == dict(version=1, capacity=10)
        assert saved.headers["Cache-Control"] == "no-store"


def test_transport_honors_configured_parallelism(monkeypatch):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Barrier, BrokenBarrierError, Thread

    gate = Barrier(6, timeout=2.5)

    class Probe(BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                gate.wait()
                self.send_response(204)
            except BrokenBarrierError:
                self.send_response(503)
            self.end_headers()

        def log_message(self, *args):
            pass

    monkeypatch.setattr(config, "ANALYTICS_MAX_IN_FLIGHT", 6)
    with ThreadingHTTPServer(("127.0.0.1", 0), Probe) as server:
        monkeypatch.setattr(config, "ANALYTICS_PORT", server.server_port)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/"
            with api.client_scope() as client, ThreadPoolExecutor(max_workers=6) as pool:
                responses = list(pool.map(client.get, [url] * 6))
                assert [r.status_code for r in responses] == [204] * 6
        finally:
            server.shutdown()
            thread.join()


def test_read_queue_is_bounded_and_releases_on_timeout(monkeypatch):
    slots = BoundedSemaphore(1)
    queue = BoundedSemaphore(1)
    monkeypatch.setattr(api, "_read_waiters", queue)
    entered = Event()

    def contend():
        with api._reserve(slots, allow_read_wait=True):
            entered.set()

    with slots, queue:
        with pytest.raises(api.HTTPException) as full:
            contend()
        assert full.value.status_code == 503 and not entered.is_set()
    with slots:
        with pytest.raises(api.HTTPException) as timed_out:
            contend()
        assert timed_out.value.status_code == 503 and not entered.is_set()
    assert queue.acquire(blocking=False)
    queue.release()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with slots:
            future = pool.submit(contend)
        future.result(timeout=2)
    assert entered.is_set()
    assert slots.acquire(blocking=False)
    slots.release()


def test_goal_pressure_preserves_read_slots_and_returns_permits(accounts, monkeypatch):
    _, (owner, other), (thread, _) = accounts
    monkeypatch.setattr(api, "enabled", lambda: True)
    monkeypatch.setattr(api, "review_enabled", lambda: True)
    monkeypatch.setattr(config, "ANALYTICS_GOALS_ENABLED", True)
    monkeypatch.setattr(config, "ANALYTICS_PORT", 9071)
    monkeypatch.setattr(config, "ANALYTICS_TOKEN", "s" * 32)
    all_slots, goals = BoundedSemaphore(1), BoundedSemaphore(1)
    monkeypatch.setattr(api, "_slots", all_slots)
    monkeypatch.setattr(api, "_goal_slots", goals)
    path = "/api/review/goal"
    body = dict(thread_id=thread, expectedVersion=0, capacity=10, submissionId="pressure")
    days = [dict(date=f"2026-12-0{i}", attempts=0, correct=0) for i in range(1, 8)]
    failures = iter([True, False])

    def send(req):
        if req.url.path == "/internal/trends":
            return httpx.Response(200, json=dict(daily=days, domains=[]))
        assert req.method == "POST"
        if next(failures):
            raise httpx.ReadTimeout("internal details")
        return httpx.Response(200, json=dict(version=1, capacity=10))

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        monkeypatch.setitem(owner.app_state, "trend_client", client)
        with goals:
            assert other.post(path, json=body).status_code == 404
            assert owner.get(path + "/history", params={"thread_id": thread}).status_code == 503
            busy = owner.post(path, json=body)
            assert busy.status_code == 503 and busy.headers["Retry-After"] == "1"
            assert busy.headers["Cache-Control"] == "no-store"
            assert owner.get("/api/stats/trend", params={"thread_id": thread}).status_code == 200
        with all_slots:
            assert owner.post(path, json=body).status_code == 503
        timeout = owner.post(path, json=body)
        assert timeout.status_code == 503 and "internal" not in timeout.text
        assert owner.post(path, json=body).json() == dict(version=1, capacity=10)


def test_goal_page_rejects_repeats_skips_and_invalid_cursors(accounts, monkeypatch):
    _, (owner, other), (thread, _) = accounts
    path = f"/api/review/goal/history?thread_id={thread}"
    monkeypatch.setattr(api, "review_enabled", lambda: True)
    monkeypatch.setattr(config, "ANALYTICS_GOALS_ENABLED", True)
    assert other.get(path).status_code == 404
    assert owner.get(path + "&before=0").status_code == 422
    rows = [dict(version=i, capacity=5, changedAt=1) for i in range(6, 0, -1)]
    good = dict(items=rows[:5], nextBefore=2)
    bad = [
        dict(good, items=rows), dict(good, items=[rows[0]] * 5),
        dict(good, items=[*rows[:3], *rows[4:]]), dict(good, nextBefore=1),
        dict(good, items=rows[:4]), dict(good, items=[dict(rows[0], version=7), *rows[1:5]]),
    ]
    replies = iter([*bad, dict(good, items=[dict(r, submissionId="private") for r in rows[:5]])])

    def fetch(request, response, user, endpoint, **params):
        assert endpoint == "review/goal/history" and params == {"thread": thread, "before": 7}
        return httpx.Response(200, json=next(replies)).content

    monkeypatch.setattr(api, "_fetch", fetch)
    for _ in bad:
        assert owner.get(path + "&before=7").status_code == 503
    assert owner.get(path + "&before=7").json() == good


def test_review_requires_enabled_fsrs_and_filters_private_fields(accounts, monkeypatch):
    from quiz.selector import QuestionBank

    users, (owner, other), (thread, _) = accounts
    path = f"/api/review/plan?thread_id={thread}"
    monkeypatch.setattr(api, "enabled", lambda: True)
    monkeypatch.setattr(config, "ANALYTICS_REVIEW_ENABLED", False)
    assert owner.get(path).status_code == 503
    assert other.get(path).status_code == 404
    monkeypatch.setattr(config, "ANALYTICS_REVIEW_ENABLED", True)
    monkeypatch.setattr(config, "ENABLE_FSRS_REVIEW", False)
    assert owner.get(path).status_code == 503
    monkeypatch.setattr(config, "ENABLE_FSRS_REVIEW", True)
    assert owner.get(path + "&order=typo").status_code == 422

    card = dict(id="card", domain="A", overdueMinutes=0, lapses=1, due=140.25)

    def bank_question(self, qid):
        if qid == "missing":
            return None
        return dict(
            id=qid,
            stem="sample",
            source="fixture",
            options={"A": "one", "B": "two"},
            answer="B",
            analysis="hidden",
            needs_review=qid == "hidden",
            dup_of="card" if qid == "dup" else None,
        )

    monkeypatch.setattr(QuestionBank, "_instance", object.__new__(QuestionBank))
    monkeypatch.setattr(QuestionBank, "get_by_id", bank_question)
    results = iter(
        [
            [card, card],
            [card] * 6,
            [dict(card, lapses=-1)],
            [dict(card, id=qid, answer="A") for qid in ("missing", "hidden", "dup", "card")],
        ]
    )

    def fetch(request, response, user, endpoint, **params):
        assert user["id"] == users[0]["id"] and endpoint == "review"
        assert params == dict(thread=thread, order="OLDEST")
        return httpx.Response(200, json={"items": next(results)}).content

    monkeypatch.setattr(api, "_fetch", fetch)
    for _ in range(3):
        assert owner.get(path + "&order=oldest").status_code == 503
    assert owner.get(path + "&order=oldest").json() == [
        dict(card, source="fixture", stem="sample", options={"A": "one", "B": "two"})
    ]


def test_upstream_400_and_404_do_not_masquerade_as_503_and_disabled_sets_no_store(accounts, monkeypatch):
    _, (owner, _), (thread, _) = accounts
    monkeypatch.setattr(api, "enabled", lambda: False)
    disabled = owner.get(f"/api/stats/trend?thread_id={thread}")
    assert disabled.status_code == 503
    assert disabled.headers["Cache-Control"] == "no-store"

    monkeypatch.setattr(api, "enabled", lambda: True)
    monkeypatch.setattr(api, "review_enabled", lambda: True)
    monkeypatch.setattr(config, "ANALYTICS_GOALS_ENABLED", True)
    monkeypatch.setattr(config, "ANALYTICS_PORT", 9071)
    monkeypatch.setattr(config, "ANALYTICS_TOKEN", "s" * 32)

    too_large = owner.post(
        "/api/review/goal",
        json=dict(thread_id=thread, expectedVersion=0, capacity=api.MAX_GOAL_CAPACITY + 1, submissionId="too-big"),
    )
    assert too_large.status_code == 422

    replies = iter([404, 400, 502])

    def send(req):
        return httpx.Response(next(replies), json={"error": "upstream"})

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        monkeypatch.setitem(owner.app_state, "trend_client", client)
        r404 = owner.get(f"/api/review/goal/history?thread_id={thread}")
        assert r404.status_code == 404 and r404.headers["Cache-Control"] == "no-store"
        r400 = owner.get(f"/api/review/goal/history?thread_id={thread}")
        assert r400.status_code == 400 and r400.headers["Cache-Control"] == "no-store"
        r502 = owner.get(f"/api/review/goal/history?thread_id={thread}")
        assert r502.status_code == 503 and r502.headers["Cache-Control"] == "no-store"
        assert r502.headers["Retry-After"] == "1"

