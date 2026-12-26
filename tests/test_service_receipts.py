"""Remote service receipts describe observed attempts without retaining private payloads."""

import json
import threading
from types import SimpleNamespace

import httpx
import pytest

import config
import llms
from agents.budget import current_budget
from agents.tracing import RequestTrace, current_trace


UNKNOWN = {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None}
SERVICES = ["ark", "dashscope", "rerank"]


@pytest.fixture(autouse=True)
def isolated_services(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "EMBEDDING_CACHE_ENABLED", False)
    monkeypatch.setattr(config, "RERANK_CACHE_ENABLED", False)
    monkeypatch.setattr(config, "EMBEDDING_CACHE_PATH", str(tmp_path / "embedding.json"))
    monkeypatch.setattr(config, "RERANK_CACHE_PATH", str(tmp_path / "rerank.json"))
    monkeypatch.setattr(llms, "_budget_sleep", lambda _: None)
    token = current_budget.set(None)
    try:
        yield
    finally:
        current_budget.reset(token)


@pytest.fixture
def traced():
    trace = RequestTrace("service-test")
    token = current_trace.set(trace)
    try:
        yield trace
    finally:
        current_trace.reset(token)


class ProviderFailure(RuntimeError):
    status_code = 429


class FakeEmbeddingClient:
    def __init__(self, usage, failures=0, response_model="actual-model"):
        self.usage = usage
        self.failures = failures
        self.response_model = response_model
        self.calls = []
        self.embeddings = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) <= self.failures:
            raise ProviderFailure("private provider error secret-key")
        return SimpleNamespace(
            model=self.response_model,
            usage=SimpleNamespace(**self.usage) if self.usage is not None else None,
            data=[SimpleNamespace(embedding=[float(i + 1)]) for i, _ in enumerate(kwargs["input"])],
            headers={"Authorization": "secret-key"},
            private_response="private response",
        )


@pytest.fixture
def service_factory():
    clients = []

    def make(kind, usage=None, failures=0, malformed=False, response_model="actual-model"):
        cls = {"ark": llms.ArkCodingEmbeddings, "dashscope": llms.DashScopeEmbeddings,
               "rerank": llms.DashScopeReranker}[kind]
        service = cls.__new__(cls)
        service.model = "requested-model"
        service.dimension = 1
        service.request_interval = 0
        service.max_retries = failures
        service.max_backoff = 0
        service._last_request_at = 0
        service._cache = {}
        service._cache_lock = threading.Lock()
        if kind != "rerank":
            backend = FakeEmbeddingClient(usage, failures, response_model)
            service.client = backend
        else:
            requests = []

            def respond(request):
                payload = json.loads(request.content)
                requests.append(payload)
                if len(requests) <= failures:
                    return httpx.Response(429, json={"error": "private provider error secret-key"})
                results = [{"index": i, "relevance_score": float(i + 1)}
                           for i, _ in enumerate(payload["input"]["documents"])]
                return httpx.Response(200, json={
                    "model": response_model, "usage": usage,
                    "output": {"results": [{"index": 0}]} if malformed else {"results": results},
                    "private_response": "private response", "api_key": "secret-key",
                })

            client = httpx.Client(transport=httpx.MockTransport(respond))
            clients.append(client)
            service._client = client
            service._url = "https://private.example/services/rerank"
            service._headers = {"Authorization": "Bearer secret-key"}
            backend = SimpleNamespace(calls=requests)
        return service, backend

    try:
        yield make
    finally:
        for client in clients:
            client.close()


def invoke(service, kind, texts=None):
    texts = ["private document"] if texts is None else texts
    if kind == "rerank":
        return service.rerank("private query", texts)
    return service.embed_documents(texts)


@pytest.mark.parametrize("kind", SERVICES)
@pytest.mark.parametrize(("usage", "expected"), [
    ({"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9},
     {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9}),
    ({"input_tokens": 7, "output_tokens": 2, "total_tokens": 9},
     {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9}),
    (None, UNKNOWN),
    ({"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
     {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}),
    ({"prompt_tokens": -1, "completion_tokens": True, "total_tokens": "9"}, UNKNOWN),
    ({"total_tokens": 9}, {"prompt_tokens": None, "completion_tokens": None, "total_tokens": 9}),
])
def test_service_receipt_preserves_reported_usage(kind, usage, expected, traced, service_factory):
    service, backend = service_factory(kind, usage)
    invoke(service, kind)
    call, = traced.snapshot()["service_calls"]
    assert len(backend.calls) == 1
    assert call["kind"] == ("rerank" if kind == "rerank" else "embedding")
    assert call["client_backend"] == ("ark" if kind == "ark" else "dashscope")
    assert call["requested_model"] == "requested-model"
    assert call["response_model"] == "actual-model"
    assert call["status"] == "completed"
    assert call["response_observed"] is True
    assert call["usage"] == expected


@pytest.mark.parametrize("kind", SERVICES)
def test_retry_records_failed_attempt_separately(kind, traced, service_factory):
    service, backend = service_factory(kind, {"total_tokens": 8}, failures=1)
    invoke(service, kind)
    failed, completed = traced.snapshot()["service_calls"]
    assert len(backend.calls) == 2
    assert failed["status"] == "failed"
    assert failed["response_observed"] is False
    assert failed["response_model"] is None
    assert failed["usage"] == UNKNOWN
    assert completed["status"] == "completed"
    assert completed["usage"]["total_tokens"] == 8
    assert "private provider error" not in json.dumps(traced.snapshot())


@pytest.mark.parametrize("kind", SERVICES)
def test_terminal_failure_keeps_usage_unknown(kind, traced, service_factory):
    service, backend = service_factory(kind, failures=1)
    service.max_retries = 0
    with pytest.raises(RuntimeError):
        invoke(service, kind)
    call, = traced.snapshot()["service_calls"]
    assert len(backend.calls) == 1
    assert call["status"] == "failed"
    assert call["response_observed"] is False
    assert call["usage"] == UNKNOWN


@pytest.mark.parametrize("kind", ["dashscope", "rerank"])
@pytest.mark.parametrize("partial", [False, True])
def test_cache_coverage_matches_remote_dispatch(kind, partial, traced, service_factory, monkeypatch):
    service, backend = service_factory(kind)
    monkeypatch.setattr(config, "RERANK_CACHE_ENABLED" if kind == "rerank"
                        else "EMBEDDING_CACHE_ENABLED", True)
    texts = ["cached document", "missing document"] if partial else ["cached document"]
    key = (service._cache_key("private query", texts[0]) if kind == "rerank"
           else service._cache_key(texts[0]))
    service._cache[key] = 0.25 if kind == "rerank" else [0.25]
    result = invoke(service, kind, texts)
    assert result[0] == (0.25 if kind == "rerank" else [0.25])
    assert len(backend.calls) == int(partial)
    snapshot = traced.snapshot()
    assert len(snapshot["service_calls"]) == int(partial)
    assert {"stage": "rerank_cache" if kind == "rerank" else "embedding_cache",
            "outcome": "partial_hit" if partial else "hit"}.items() <= snapshot["events"][0].items()
    if partial:
        sent = (backend.calls[0]["input"]["documents"] if kind == "rerank"
                else backend.calls[0]["input"])
        assert sent == ["missing document"]


@pytest.mark.parametrize("kind", ["dashscope", "rerank"])
@pytest.mark.parametrize("enabled", [False, True])
def test_cache_miss_and_disabled_still_dispatch(kind, enabled, traced, service_factory, monkeypatch):
    service, backend = service_factory(kind)
    monkeypatch.setattr(config, "RERANK_CACHE_ENABLED" if kind == "rerank"
                        else "EMBEDDING_CACHE_ENABLED", enabled)
    invoke(service, kind)
    assert len(backend.calls) == 1
    event, = [event for event in traced.snapshot()["events"]
              if event["stage"] == ("rerank_cache" if kind == "rerank" else "embedding_cache")]
    assert event["outcome"] == ("miss" if enabled else "disabled")


def test_rerank_bad_scores_preserve_received_usage(traced, service_factory):
    service, _ = service_factory("rerank", {"input_tokens": 12}, malformed=True)
    with pytest.raises(KeyError):
        invoke(service, "rerank")
    call, = traced.snapshot()["service_calls"]
    assert call["status"] == "completed"
    assert call["response_observed"] is True
    assert call["usage"] == {"prompt_tokens": 12, "completion_tokens": None, "total_tokens": None}


def test_service_observation_cap_does_not_limit_dispatch(traced, service_factory):
    service, backend = service_factory("ark", {"prompt_tokens": 3})
    for _ in range(34):
        invoke(service, "ark")
    snapshot = traced.snapshot()
    assert len(backend.calls) == 34
    assert len(snapshot["service_calls"]) == 32
    assert snapshot["dropped_service_calls"] == 2
    snapshot["service_calls"][0]["usage"]["prompt_tokens"] = 99
    assert traced.snapshot()["service_calls"][0]["usage"]["prompt_tokens"] == 3


@pytest.mark.parametrize("kind", SERVICES)
def test_service_receipt_drops_private_payloads(kind, traced, service_factory):
    service, _ = service_factory(kind, {"total_tokens": 3}, response_model=None)
    invoke(service, kind)
    call, = traced.snapshot()["service_calls"]
    assert call["response_model"] is None
    serialized = json.dumps(traced.snapshot())
    for private in ("private document", "private query", "private response", "secret-key",
                    "Authorization", "private.example"):
        assert private not in serialized


@pytest.mark.parametrize("kind", SERVICES)
def test_service_runs_without_trace_context(kind, service_factory):
    token = current_trace.set(None)
    try:
        service, backend = service_factory(kind, {"total_tokens": 3})
        assert invoke(service, kind) == ([1.0] if kind == "rerank" else [[1.0]])
        assert len(backend.calls) == 1
    finally:
        current_trace.reset(token)
