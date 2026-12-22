"""Offline contract for the optional analytics boundary."""

from threading import BoundedSemaphore

import httpx

import config
from storage import trends_http as api
from test_http_identity import accounts as accounts


def test_default_disabled_and_ownership_first(accounts, monkeypatch):
    _, (owner, other), (thread, _) = accounts

    def unexpected(*args, **kwargs):
        raise AssertionError("unexpected analytics call")

    monkeypatch.setattr(api.httpx, "get", unexpected)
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
    users, (owner, _), (thread, _) = accounts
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

    def get(url, **options):
        assert url == "http://127.0.0.1:9071/internal/trends"
        assert options["headers"] == {"X-Owner-Id": users[0]["id"], "X-Analytics-Key": "s" * 32}
        assert options["params"] == dict(thread=thread, days=7)
        assert not options["follow_redirects"] and not options["trust_env"]
        payload = next(replies)
        if payload is None:
            raise httpx.ReadTimeout("internal")
        return httpx.Response(200, json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(api.httpx, "get", get)
    monkeypatch.setattr(api, "_slots", BoundedSemaphore(1))
    url = f"/api/stats/trend?thread_id={thread}"
    for _ in range(5):
        result = owner.get(url)
        assert result.status_code == 503 and "internal" not in result.text
    result = owner.get(url, headers={"X-Owner-Id": users[1]["id"], "X-Analytics-Key": "spoof"})
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert result.json() == dict(daily=days, domains=domains)
