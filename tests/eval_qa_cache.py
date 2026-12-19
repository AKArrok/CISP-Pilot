"""Local retrieval-only timings. Does not contact Redis, embeddings or the model."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import random
from time import perf_counter, time
from unittest.mock import patch

import config
from retrieval.bm25 import BM25Index
from retrieval.hybrid import HybridRetriever
from storage import cache
from tests.eval_retrieval_gold import resolve_relevant_parent_ids

SETTINGS = dict(ENABLE_DENSE_RETRIEVAL=False, ENABLE_FEATURE_RERANKING=False, ENABLE_QUERY_REWRITE=False,
                ENABLE_LEARNED_RANKING=False, ENABLE_RERANKING=False, CISP_COURSE_EVIDENCE_MODE=True,
                DENSE_DEGRADED_SPARSE_K=30, RRF_K=20, RETRIEVAL_CACHE_TTL=600)


def read(path):
    return json.loads(Path(path).read_bytes())


def benchmark():
    chunks = read("data/kb_chunks.json")
    questions = read("tests/fixtures/retrieval_holdout.json")
    windows = read("data/evaluation/qa-flash-20261219/ids.json")
    labels = [resolve_relevant_parent_ids(chunks, q) for q in questions]
    engine = HybridRetriever.__new__(HybridRetriever)
    engine._chunks_by_id = {c["id"]: c for c in chunks}
    engine._bm25 = BM25Index.build(chunks)
    engine._dense_degraded = False
    client = cache._MemClient()
    client._data = {}
    fingerprints = {}

    def request(i):
        start = perf_counter()
        rows = engine.retrieve(questions[i]["question"], top_k=6)
        return i, rows, (perf_counter() - start) * 1000

    def measure(indices, workers):
        start = perf_counter()
        if workers == 1:
            results = list(map(request, indices))
        else:
            with ThreadPoolExecutor(workers) as pool:
                results = list(pool.map(request, indices))
        elapsed = perf_counter() - start
        times = sorted(ms for _, _, ms in results)
        hits = 0
        for i, rows, _ in results:
            if [r["id"] for r in rows] != windows[i]:
                raise ValueError(f"Ranking changed: {i}")
            value = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
            if fingerprints.setdefault(i, value) != value:
                raise ValueError(f"Results changed: {i}")
            hits += bool({r.get("parent_id", r["id"]) for r in rows} & labels[i])
        return dict(n=len(results), hits=hits, qps=round(len(results) / elapsed, 1),
                    p50_ms=round(times[math.ceil(.5 * len(times)) - 1], 4),
                    p95_ms=round(times[math.ceil(.95 * len(times)) - 1], 4))

    trials = []
    with patch.multiple(config, **SETTINGS), patch.object(cache, "_client", client):
        request(0)
        for seed in range(3):
            order = list(range(len(questions)))
            random.Random(seed).shuffle(order)
            for size in (0, 30000):
                deadline = time() + 3600
                client._data = {f"fixture-{i}": (deadline, b"0") for i in range(size)}
                cold = measure(order, 1)
                if len(client._data) != size + len(order):
                    raise ValueError("Unexpected key count")
                trials.append(dict(seed=seed, background=size, cold=cold,
                                   warm=measure(order, 1), warm8=measure(order, 8)))
    return dict(config=SETTINGS, trials=trials,
                content_sha256=hashlib.sha256(json.dumps(fingerprints, sort_keys=True).encode()).hexdigest())


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
