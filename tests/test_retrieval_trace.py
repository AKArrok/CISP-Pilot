"""Retrieval observations with fixed substitutes, no index or database access."""
import json
from types import SimpleNamespace

import pytest

import config
import llms
import retrieval.reranker as reranker_module
from agents.tracing import RequestTrace, current_trace
from retrieval.hybrid import HybridRetriever
from storage import cache


@pytest.fixture
def retrieval(monkeypatch):
    for name, value in {
        "ENABLE_QUERY_REWRITE": False,
        "ENABLE_QUERY_VARIANTS": False,
        "ENABLE_DENSE_RETRIEVAL": True,
        "ALLOW_DENSE_DEGRADATION": True,
        "ENABLE_FEATURE_RERANKING": False,
        "ENABLE_LEARNED_RANKING": False,
        "ENABLE_RERANKING": False,
    }.items():
        monkeypatch.setattr(config, name, value)
    calls = {"embedding": [], "dense": [], "sparse": [], "rerank": [], "reads": [], "writes": []}
    retriever = HybridRetriever.__new__(HybridRetriever)
    retriever._dense_degraded = False
    retriever._chunks_by_id = {
        "a": {"id": "a", "domain": "fixture", "source": "private source", "page": 1,
              "text": "private document"},
    }

    def embed(query):
        calls["embedding"].append(query)
        return [1.0]

    def dense(vector, k):
        calls["dense"].append((vector, k))
        return [{"id": "a", "score": 0.75}]

    def sparse(query, k):
        calls["sparse"].append((query, k))
        return [{"id": "a", "score": 1.0}]

    def rerank(query, candidates, top_k):
        calls["rerank"].append((query, candidates, top_k))
        return [{**item, "rerank_score": 0.5} for item in candidates[:top_k]]

    def read(key):
        calls["reads"].append(key)
        return None

    retriever._vector = SimpleNamespace(search=dense)
    retriever._bm25 = SimpleNamespace(search=sparse)
    monkeypatch.setattr(llms, "get_embeddings", lambda: SimpleNamespace(embed_query=embed))
    monkeypatch.setattr(reranker_module, "rerank", rerank)
    monkeypatch.setattr(cache, "get_json", read)
    monkeypatch.setattr(cache, "set_json", lambda *args, **kwargs: calls["writes"].append((args, kwargs)))
    trace = RequestTrace("fixed-request-id")
    token = current_trace.set(trace)
    try:
        yield retriever, trace, calls
    finally:
        current_trace.reset(token)


def observations(trace):
    return [(event["stage"], event["outcome"]) for event in trace.snapshot()["events"]]


def test_cache_hit_short_circuits_retrieval(retrieval, monkeypatch):
    retriever, trace, calls = retrieval
    cached = [{"id": "cached"}]
    monkeypatch.setattr(cache, "get_json", lambda key: cached)

    assert retriever.retrieve("private query") is cached
    assert observations(trace) == [("retrieval_cache", "hit")]
    assert all(not values for values in calls.values())


def test_cache_miss_dense_success_and_write_attempt(retrieval):
    retriever, trace, calls = retrieval
    results = retriever.retrieve("private query", top_k=1)

    assert results[0]["id"] == "a"
    assert results[0]["dense_score"] == 0.75
    assert observations(trace) == [
        ("retrieval_cache", "miss"), ("retrieval_dense", "started"),
        ("retrieval_dense", "completed"), ("retrieval_rerank", "disabled"),
        ("retrieval_cache_write", "attempted"),
    ]
    assert len(calls["writes"]) == 1
    assert calls["writes"][0] == ((calls["reads"][0], results), {"ttl": config.RETRIEVAL_CACHE_TTL})
    serialized = json.dumps(trace.snapshot())
    for secret in ("private query", "private source", "private document", calls["reads"][0]):
        assert secret not in serialized
    assert "durable" not in serialized


@pytest.mark.parametrize("enabled,degraded,outcome", [
    (False, False, "disabled_by_config"),
    (False, True, "disabled_by_config"),
    (True, True, "previously_degraded"),
])
def test_dense_skips_have_distinct_reasons(retrieval, monkeypatch, enabled, degraded, outcome):
    retriever, trace, calls = retrieval
    monkeypatch.setattr(config, "ENABLE_DENSE_RETRIEVAL", enabled)
    retriever._dense_degraded = degraded

    assert retriever.retrieve("private query", top_k=1)[0]["dense_score"] is None
    assert ("retrieval_dense", outcome) in observations(trace)
    assert ("retrieval_dense", "started") not in observations(trace)
    assert calls["embedding"] == calls["dense"] == []
    assert calls["sparse"] == [("private query", config.DENSE_DEGRADED_SPARSE_K)]
    assert ("retrieval_cache_write", "attempted") in observations(trace)
    assert retriever._dense_degraded is degraded


def test_embedding_failure_skips_old_key_and_next_call_uses_degraded_key(retrieval, monkeypatch):
    retriever, trace, calls = retrieval

    def fail(query):
        raise RuntimeError("private exception with private query")

    monkeypatch.setattr(llms, "get_embeddings", lambda: SimpleNamespace(embed_query=fail))
    results = retriever.retrieve("private query", top_k=1)
    assert results[0]["dense_score"] is None
    assert retriever._dense_degraded is True
    assert calls["writes"] == []
    assert observations(trace) == [
        ("retrieval_cache", "miss"), ("retrieval_dense", "started"),
        ("retrieval_dense", "embedding_failed_degraded"), ("retrieval_rerank", "disabled"),
        ("retrieval_cache_write", "skipped_degradation"),
    ]
    assert "private exception" not in json.dumps(trace.snapshot())

    retriever.retrieve("private query", top_k=1)
    assert calls["reads"][0] != calls["reads"][1]
    assert calls["writes"][0][0][0] == calls["reads"][1]
    assert ("retrieval_dense", "previously_degraded") in observations(trace)


def test_embedding_strict_failure_propagates_without_cache_write(retrieval, monkeypatch):
    retriever, trace, calls = retrieval
    monkeypatch.setattr(config, "ALLOW_DENSE_DEGRADATION", False)
    error = RuntimeError("private exception")

    def fail(query):
        raise error

    monkeypatch.setattr(llms, "get_embeddings", lambda: SimpleNamespace(embed_query=fail))
    with pytest.raises(RuntimeError) as caught:
        retriever.retrieve("private query")
    assert caught.value is error
    assert retriever._dense_degraded is False
    assert calls["sparse"] == calls["writes"] == []
    assert observations(trace) == [
        ("retrieval_cache", "miss"), ("retrieval_dense", "started"),
        ("retrieval_dense", "strict_failure"),
    ]
    assert "private exception" not in json.dumps(trace.snapshot())


def test_rerank_return_is_observed_without_changing_results(retrieval, monkeypatch):
    retriever, trace, calls = retrieval
    monkeypatch.setattr(config, "ENABLE_RERANKING", True)

    results = retriever.retrieve("private query", top_k=1)
    assert results[0]["rerank_score"] == 0.5
    assert len(calls["rerank"]) == 1
    assert observations(trace)[-3:] == [
        ("retrieval_rerank", "started"), ("retrieval_rerank", "completed"),
        ("retrieval_cache_write", "attempted"),
    ]


def test_rerank_propagated_failure_is_observed(retrieval, monkeypatch):
    retriever, trace, calls = retrieval
    monkeypatch.setattr(config, "ENABLE_RERANKING", True)
    error = RuntimeError("private rerank failure")

    def fail(*args):
        raise error

    monkeypatch.setattr(reranker_module, "rerank", fail)
    with pytest.raises(RuntimeError) as caught:
        retriever.retrieve("private query")
    assert caught.value is error
    assert observations(trace)[-2:] == [
        ("retrieval_rerank", "started"), ("retrieval_rerank", "failed"),
    ]
    assert calls["writes"] == []
    assert "private rerank failure" not in json.dumps(trace.snapshot())


def test_variant_after_embedding_failure_observes_existing_degradation(retrieval, monkeypatch):
    retriever, trace, calls = retrieval
    monkeypatch.setattr(config, "ENABLE_QUERY_VARIANTS", True)

    def fail(query):
        calls["embedding"].append(query)
        raise RuntimeError("private exception")

    monkeypatch.setattr(llms, "get_embeddings", lambda: SimpleNamespace(embed_query=fail))
    results = retriever.retrieve("private query", query_variants=["private variant"], top_k=1)
    assert results[0]["id"] == "a"
    assert calls["embedding"] == ["private query"]
    assert [query for query, k in calls["sparse"]] == ["private query", "private variant"]
    assert ("retrieval_dense", "embedding_failed_degraded") in observations(trace)
    assert ("retrieval_dense", "previously_degraded") in observations(trace)
    assert ("retrieval_cache_write", "skipped_degradation") in observations(trace)
    assert "private variant" not in json.dumps(trace.snapshot())


def test_observations_do_not_require_request_trace(retrieval):
    retriever, trace, calls = retrieval
    token = current_trace.set(None)
    try:
        assert retriever.retrieve("private query", top_k=1)[0]["id"] == "a"
    finally:
        current_trace.reset(token)
    assert observations(trace) == []
    assert len(calls["writes"]) == 1
