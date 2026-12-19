"""Shared cache must not return a prior corpus's text or citation location."""
from types import SimpleNamespace

import pytest

import config
from retrieval.bm25 import BM25Index
from retrieval.hybrid import HybridRetriever
from storage import cache


@pytest.fixture
def isolated_cache(monkeypatch):
    for flag in ("ENABLE_QUERY_REWRITE", "ENABLE_QUERY_VARIANTS", "ENABLE_DENSE_RETRIEVAL",
                 "ENABLE_FEATURE_RERANKING", "ENABLE_LEARNED_RANKING", "ENABLE_RERANKING"):
        monkeypatch.setattr(config, flag, False)
    stored = {}
    monkeypatch.setattr(cache, "get_json", stored.get)
    monkeypatch.setattr(cache, "set_json", lambda key, value, **kw: stored.update({key: value}))
    return stored


def retriever(chunk):
    instance = HybridRetriever.__new__(HybridRetriever)
    instance._dense_degraded = False
    instance._chunks_by_id = {chunk["id"]: chunk}
    instance._bm25 = BM25Index.build([chunk])
    return instance


def test_degraded_pool_size_is_part_of_retrieval_cache(isolated_cache, monkeypatch):
    engine = retriever({"id": "x", "text": "example", "source": "manual", "page": 1})
    for size in (30, 60):
        monkeypatch.setattr(config, "DENSE_DEGRADED_SPARSE_K", size)
        engine.retrieve("example", 1)
    assert len(isolated_cache) == 2


@pytest.mark.parametrize("change", [{"text": "account new source content"}, {"page": 2}])
def test_new_corpus_does_not_reuse_old_text_or_citation(isolated_cache, change):
    original = {"id": "same-id", "source": "synthetic", "page": 1, "domain": "synthetic",
                "text": "account old source content"}
    first = retriever(original).retrieve("account", top_k=1)
    changed = {**original, **change}
    second = retriever(changed).retrieve("account", top_k=1)
    assert first[0]["text"] == original["text"] and first[0]["page"] == 1
    assert second[0]["text"] == changed["text"] and second[0]["page"] == changed["page"]
    assert len(isolated_cache) == 2


def test_same_corpus_reuses_cache_across_instances(isolated_cache):
    chunk = {"id": "same-id", "source": "synthetic", "page": 1, "domain": "synthetic", "text": "account"}
    expected = retriever(chunk).retrieve("account", top_k=1)
    equivalent = retriever(dict(reversed(list(chunk.items()))))

    def unexpected_search(*args):
        raise AssertionError("Equivalent corpus should hit the shared cache")

    equivalent._bm25 = SimpleNamespace(search=unexpected_search)
    assert equivalent.retrieve("account", top_k=1) == expected
    assert len(isolated_cache) == 1


@pytest.mark.parametrize("titles,limit,changes", [(2, 6, True), (6, 8, False), (2, 1, False)])
def test_body_first_respects_visible_window(isolated_cache, monkeypatch, titles, limit, changes):
    chunks = [{"id": str(i), "title": "key" if 0 < i <= titles else "other",
               "text": "key key" if not i else "key filler", "domain": "a"} for i in range(8)]
    engine = retriever(chunks[0])
    engine._chunks_by_id = {r["id"]: r for r in chunks}
    engine._bm25 = BM25Index.build(chunks)
    monkeypatch.setattr(config, "CISP_COURSE_EVIDENCE_MODE", True)
    monkeypatch.setattr(config, "COURSE_SPARSE_BODY_FIRST", False)
    before = engine.retrieve("key", limit)
    assert before[0]["id"] != "0"
    monkeypatch.setattr(config, "COURSE_SPARSE_BODY_FIRST", True)
    after = engine.retrieve("key", limit)
    assert len(isolated_cache) == 2
    assert (after != before) == changes
    assert (after[0]["id"] == "0") == changes
    assert sorted(after[:6], key=lambda c: c["id"]) == sorted(before[:6], key=lambda c: c["id"])
    assert before[6:] == after[6:]
    assert engine.retrieve("key", limit, domain="a") == before
    assert engine.retrieve("key", limit, context_pages=[("source", 1)]) == before
