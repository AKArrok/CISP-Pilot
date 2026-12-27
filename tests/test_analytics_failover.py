"""No network. Exercise per-worker failover with a deterministic clock."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest

from storage import analytics_failover as routes

PRIMARY, STANDBY = 9071, 9072
READY = "/internal/rollout/ready"
GOAL = "/internal/review/goal"
TREND = "/internal/trends"
KEY = "x" * 32


def ready():
    return httpx.Response(200, json={"ready": True, "draining": False},
                          headers={"X-Analytics-Goals": "true", "Set-Cookie": "secret=x; Path=/"})


def business(method="GET", path=GOAL):
    return httpx.Request(method, f"http://127.0.0.1:{PRIMARY}{path}?thread=test",
                         headers={"X-Owner-Id": "alice", "X-Analytics-Key": KEY},
                         json={"submissionId": "fixed"} if method == "POST" else None)


@pytest.fixture
def scenario(monkeypatch):
    now = [100]
    monkeypatch.setattr(routes, "monotonic", lambda: now[0])
    calls = []
    replies = {}

    def handle(req):
        port, path = req.url.port, req.url.path
        calls.append((port, path))
        assert req.headers["host"] == f"127.0.0.1:{port}"
        assert req.headers["X-Analytics-Key"] == KEY
        assert "cookie" not in req.headers
        if path == READY:
            assert "X-Owner-Id" not in req.headers and not req.url.query
        else:
            assert req.url.query == b"thread=test" and req.headers["X-Owner-Id"] == "alice"
            if req.method == "POST":
                assert req.content == business("POST").content
        reply = replies.get((port, path))
        if reply:
            return reply()
        return ready() if path == READY else httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        yield routes.Failover(client, PRIMARY, STANDBY, KEY, True), calls, replies, now


@pytest.mark.parametrize("status", [302, 400, 403, 404, 409, 429, 500, 503])
def test_no_failover_for_application_or_pool_errors(scenario, status):
    route, calls, replies, _ = scenario
    replies[PRIMARY, GOAL] = lambda: httpx.Response(status, headers={"Location": "http://invalid/"})
    assert route.send(business()).status_code == status
    assert route.send(business("POST")).status_code == status
    assert calls == [(PRIMARY, READY), (PRIMARY, GOAL), (PRIMARY, GOAL)]


@pytest.mark.parametrize("invalid", [
    httpx.Response(403), httpx.Response(503), httpx.Response(200, json={"ready": True, "draining": False}),
    httpx.Response(200, headers={"X-Analytics-Goals": "true"}, content=b"malformed"),
    httpx.Response(200, headers={"X-Analytics-Goals": "true"}, json={"ready": True, "draining": True}),
])
def test_reject_unverified_target_before_sending_owner_or_write(scenario, invalid):
    route, calls, replies, _ = scenario
    replies[PRIMARY, READY] = lambda: invalid
    assert route.send(business("POST")).status_code == 200
    assert calls == [(PRIMARY, READY), (STANDBY, READY), (STANDBY, GOAL)]


@pytest.mark.parametrize("error", [httpx.ReadError, httpx.ReadTimeout, httpx.RemoteProtocolError,
                                   httpx.WriteTimeout, 502, 504])
def test_uncertain_write_is_not_automatically_repeated(scenario, error):
    route, calls, replies, _ = scenario

    def fault():
        if isinstance(error, int):
            return httpx.Response(error)
        raise error("lost")

    replies[PRIMARY, GOAL] = fault
    with pytest.raises(httpx.HTTPError):
        route.send(business("POST"))
    assert calls == [(PRIMARY, READY), (PRIMARY, GOAL)]
    assert route.send(business("POST")).status_code == 200
    assert calls[2:] == [(STANDBY, READY), (STANDBY, GOAL)]


def test_refused_connect_can_switch_before_writing(scenario):
    route, calls, replies, _ = scenario

    def offline():
        raise httpx.ConnectError("refused")

    replies[PRIMARY, GOAL] = offline
    assert route.send(business("POST")).status_code == 200
    assert calls == [(PRIMARY, READY), (PRIMARY, GOAL), (STANDBY, READY), (STANDBY, GOAL)]


def test_single_recovery_probe_does_not_block_standby(scenario):
    route, calls, replies, now = scenario
    started, release = Event(), Event()

    def recovering():
        started.set()
        assert release.wait(4)
        return ready()

    replies[PRIMARY, GOAL] = lambda: httpx.Response(503, headers={"X-Analytics-Draining": "true"})
    assert route.send(business()).status_code == 200
    del replies[PRIMARY, GOAL]
    replies[PRIMARY, READY] = recovering
    calls.clear()
    now[0] += 3
    with ThreadPoolExecutor(max_workers=5) as workers:
        future = workers.submit(route.send, business())
        try:
            assert started.wait(2)
            others = [workers.submit(route.send, business()) for _ in range(4)]
            assert all(f.result(timeout=2).status_code == 200 for f in others)
            assert calls == [(PRIMARY, READY)] + [(STANDBY, GOAL)] * 4
        finally:
            release.set()
        assert future.result().status_code == 200
        assert calls[-1] == (PRIMARY, GOAL)


def test_two_dead_routes_cool_down_and_recover(scenario):
    route, calls, replies, now = scenario
    for port in (PRIMARY, STANDBY):
        replies[port, READY] = lambda: httpx.Response(503)
    for _ in range(4):
        with pytest.raises(httpx.HTTPError):
            route.send(business())
    assert calls == [(PRIMARY, READY), (STANDBY, READY)]
    replies.clear()
    now[0] += 2
    assert route.send(business()).status_code == 200
    assert calls[-2:] == [(PRIMARY, READY), (PRIMARY, GOAL)]


def test_late_failure_cannot_disable_a_new_admission_for_the_same_port(scenario):
    route, calls, replies, now = scenario
    started, finish = Event(), Event()

    def delayed():
        started.set()
        assert finish.wait(4)
        raise httpx.ReadError("old connection")

    replies[PRIMARY, GOAL] = delayed
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(route.send, business("POST"))
        try:
            assert started.wait(2)
            replies[PRIMARY, GOAL] = lambda: httpx.Response(502)
            route.send(business())
            assert calls[-1] == (STANDBY, GOAL)
            now[0] += 3
            replies.clear()
            route.send(business())
            assert calls[-2:] == [(PRIMARY, READY), (PRIMARY, GOAL)]
        finally:
            finish.set()
        with pytest.raises(httpx.TransportError):
            pending.result()
    calls.clear()
    route.send(business())
    assert calls == [(PRIMARY, GOAL)]


def test_no_extra_attempt_when_local_http_pool_is_full(scenario):
    route, calls, replies, _ = scenario

    def busy():
        raise httpx.PoolTimeout("local")

    replies[PRIMARY, GOAL] = busy
    with pytest.raises(httpx.PoolTimeout):
        route.send(business())
    replies.clear()
    route.send(business())
    assert calls == [(PRIMARY, READY), (PRIMARY, GOAL), (PRIMARY, GOAL)]


def test_concurrent_first_callers_share_the_full_admission_check(scenario):
    route, calls, replies, _ = scenario
    started, finish = Event(), Event()

    def unready():
        started.set()
        assert finish.wait(4)
        return httpx.Response(503)

    replies[PRIMARY, READY] = unready
    with ThreadPoolExecutor(max_workers=4) as workers:
        first = workers.submit(route.send, business())
        try:
            assert started.wait(2)
            queued = [workers.submit(route.send, business()) for _ in range(3)]
        finally:
            finish.set()
        assert all(f.result().status_code == 200 for f in [first, *queued])
    assert calls == [(PRIMARY, READY), (STANDBY, READY)] + [(STANDBY, GOAL)] * 4


def test_no_ping_pong_between_two_bad_gateways(scenario):
    route, calls, replies, _ = scenario
    for port in (PRIMARY, STANDBY):
        replies[port, GOAL] = lambda: httpx.Response(504)
    with pytest.raises(httpx.TransportError):
        route.send(business())
    assert calls == [(PRIMARY, READY), (PRIMARY, GOAL), (STANDBY, READY), (STANDBY, GOAL)]


def dependency_failure():
    return httpx.Response(503, headers={"X-Analytics-Dependency": "mysql"})


def readable():
    return httpx.Response(503, json={"ready": False, "draining": False},
                          headers={"X-Analytics-Goals": "true", "X-Analytics-Trends": "true"})


def test_trends_only_opt_in_and_full_standby_preferred(scenario):
    route, calls, replies, now = scenario
    replies[PRIMARY, READY] = readable
    replies[STANDBY, READY] = readable
    with pytest.raises(httpx.TransportError):
        route.send(business(path=TREND))
    assert calls == [(PRIMARY, READY), (STANDBY, READY)]
    route = routes.Failover(route.client, PRIMARY, STANDBY, KEY, True, trend_fallback=True)
    calls.clear()
    for req in (business("POST"), business(path=GOAL + "/history"), business("POST", TREND),
                business(path=TREND + "/"), business(path="/internal/review/outlook")):
        with pytest.raises(httpx.TransportError):
            route.send(req)
    assert route.send(business(path=TREND)).status_code == 200
    assert calls == [(PRIMARY, READY), (STANDBY, READY), (PRIMARY, TREND)]
    replies[STANDBY, READY] = ready
    now[0] += 2
    assert route.send(business("POST")).status_code == 200
    assert calls[3:] == [(PRIMARY, READY), (STANDBY, READY), (STANDBY, GOAL)]
    now[0] += 2
    assert route.send(business("POST")).status_code == 200
    assert calls[6:] == [(PRIMARY, READY), (STANDBY, GOAL)]


@pytest.mark.parametrize("bad", [
    httpx.Response(503, json={"ready": False, "draining": False}, headers={"X-Analytics-Goals": "true"}),
    httpx.Response(503, json={"ready": False, "draining": False}, headers={"X-Analytics-Trends": "true"}),
    httpx.Response(503, headers=readable().headers, json={"ready": False, "draining": True}),
    httpx.Response(503, headers=readable().headers, json={"ready": True, "draining": False}),
    httpx.Response(403, headers=readable().headers, json={"ready": False, "draining": False}),
    httpx.Response(503, headers=readable().headers, content=b"not-json"),
])
def test_failed_recheck_retires_trend_fallback(scenario, bad):
    base, calls, replies, now = scenario
    route = routes.Failover(base.client, PRIMARY, STANDBY, KEY, True, trend_fallback=True)
    replies[PRIMARY, READY] = readable
    replies[STANDBY, READY] = lambda: httpx.Response(503)
    assert route.send(business(path=TREND)).status_code == 200
    replies[PRIMARY, READY] = lambda: bad
    now[0] += 2
    calls.clear()
    for _ in range(3):
        with pytest.raises(httpx.TransportError):
            route.send(business(path=TREND))
    assert calls == [(PRIMARY, READY), (STANDBY, READY)]


def test_only_consecutive_recent_dependency_errors_on_same_operation_count(scenario):
    route, calls, replies, now = scenario
    replies[PRIMARY, GOAL] = dependency_failure
    assert route.send(business("POST")).status_code == 503
    now[0] += routes.FAILURE_WINDOW_SECONDS + 1
    assert route.send(business("POST")).status_code == 503
    replies.clear()
    assert route.send(business("POST")).status_code == 200
    replies[PRIMARY, GOAL] = dependency_failure
    assert route.send(business("POST")).status_code == 503
    assert route.send(business()).status_code == 503
    assert route.send(business("POST")).status_code == 503
    assert calls == [(PRIMARY, READY)] + [(PRIMARY, GOAL)] * 6
    replies.clear()
    assert route.send(business("POST")).status_code == 200
    assert calls[7:] == [(PRIMARY, READY), (PRIMARY, GOAL)]


def test_shared_failure_cooldown_starts_after_slow_peer_check(scenario):
    route, calls, replies, now = scenario
    replies[PRIMARY, GOAL] = dependency_failure
    for _ in range(2):
        assert route.send(business()).status_code == 503

    def slow():
        now[0] += 2
        return httpx.Response(503)

    replies[PRIMARY, READY] = dependency_failure
    replies[STANDBY, READY] = slow
    calls.clear()
    for _ in range(6):
        with pytest.raises(httpx.TransportError):
            route.send(business())
    assert calls == [(PRIMARY, READY), (STANDBY, READY)]
    now[0] += 2
    replies.clear()
    assert route.send(business()).status_code == 200
    assert calls[2:] == [(PRIMARY, READY), (PRIMARY, GOAL)]


def test_late_dependency_error_does_not_poison_recovered_primary(scenario):
    route, calls, replies, _ = scenario
    started, finish = Event(), Event()

    def delayed():
        started.set()
        assert finish.wait(4)
        return dependency_failure()

    replies[PRIMARY, GOAL] = delayed
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(route.send, business())
        try:
            assert started.wait(2)
            replies[PRIMARY, GOAL] = dependency_failure
            for _ in range(3):
                assert route.send(business()).status_code == 503
        finally:
            finish.set()
        assert pending.result().status_code == 503
    replies.clear()
    assert route.send(business()).status_code == 200
    assert calls.count((PRIMARY, READY)) == 2
    assert calls[-2:] == [(PRIMARY, GOAL)] * 2


def test_concurrent_saves_share_revalidation_without_replaying_failed_posts(scenario):
    route, calls, replies, _ = scenario
    replies[PRIMARY, GOAL] = dependency_failure
    for _ in range(2):
        assert route.send(business("POST")).status_code == 503
    assert calls == [(PRIMARY, READY)] + [(PRIMARY, GOAL)] * 2
    started, finish = Event(), Event()

    def denied():
        started.set()
        assert finish.wait(4)
        return dependency_failure()

    replies[PRIMARY, READY] = denied
    calls.clear()
    with ThreadPoolExecutor(max_workers=5) as pool:
        first = pool.submit(route.send, business("POST"))
        try:
            assert started.wait(2)
            others = [pool.submit(route.send, business("POST")) for _ in range(4)]
        finally:
            finish.set()
        assert all(f.result().status_code == 200 for f in [first, *others])
    assert calls == [(PRIMARY, READY), (STANDBY, READY)] + [(STANDBY, GOAL)] * 5
