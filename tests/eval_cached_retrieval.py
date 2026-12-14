"""Offline, paired retrieval replay. Run python -m tests.eval_cached_retrieval."""
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np

from retrieval.bm25 import BM25Index
from retrieval.hybrid import _rrf_fuse
from retrieval.rank_features import fold_near_duplicate_pages, rerank_with_features
from retrieval.vector_store import VectorStore
from tests.eval_retrieval_gold import _dcg, resolve_relevant_parent_ids, validate_gold


def metrics(ranked, relevant):
    if not relevant:
        raise ValueError("Unresolved evidence")
    seen = set()
    gains = []
    for parent in ranked[:10]:
        gains.append(int(parent in relevant and parent not in seen))
        seen.add(parent)
    return {
        "hit5": int(any(gains[:5])),
        "recall5": sum(gains[:5]) / len(relevant),
        "mrr10": 1 / (1 + gains.index(1)) if any(gains) else 0,
        "ndcg10": _dcg(gains) / _dcg([1] * min(10, len(relevant))),
    }


def parents(items, chunks):
    result = {}
    for item in items:
        chunk = chunks[item["id"]]
        key = chunk.get("parent_id", chunk["id"])
        result.setdefault(key, {**chunk, "score": item.get("rrf_score", item.get("score"))})
    return list(result.values())


def loss_kind(before, after, evidence, relevant):
    def normalize(text):
        return re.sub(r"\s+", "", text).lower()

    originals = {normalize(c["text"]) for c in before if c.get("parent_id", c["id"]) in relevant}
    texts = {normalize(c["text"]) for c in after}
    if originals & texts:
        return "same_normalized_text"
    if any(all(normalize(t) in text for t in evidence["must_contain"]) for text in texts):
        return "terms_only"
    return "terms_missing"


def main():
    hashes = {}

    def read(path):
        raw = Path(path).read_bytes()
        hashes[path] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw)

    chunks = read("data/kb_chunks.json")
    by_id = {c["id"]: c for c in chunks}
    meta = read("data/vectors.npz.meta.json")
    model = read("data/manifest.json")["embedding_model"]
    backend, name, dim = model.split(":")
    cache = read("data/embedding_cache.json")
    path = Path("data/vectors.npz")
    hashes[path.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    with np.load(path) as data:
        vectors = data["vectors"]
    if (backend != "dashscope" or vectors.shape != (len(meta), int(dim))
            or len(meta) != len(chunks) or len(by_id) != len(meta)
            or {m["id"] for m in meta} != set(by_id)):
        raise ValueError("Vector assets do not match corpus")
    dense = VectorStore(vectors, meta)
    sparse = BM25Index.build(chunks)
    report = {"sha256": hashes, "model": model, "chunks": len(chunks)}
    questions = set()
    for group in ("gold", "holdout"):
        cases = read(f"tests/fixtures/retrieval_{group}.json")
        validate_gold(cases, chunks)
        losses = Counter()
        rows = {key: [] for key in ("bm25", "dense", "rrf", "rerank", "legacy_fold", "features")}
        changes = Counter()
        for case in cases:
            q = case["question"]
            if q in questions:
                raise ValueError("Duplicate question")
            questions.add(q)
            key = hashlib.md5(f"{name}|{dim}|{q}".encode()).hexdigest()
            if key not in cache:
                continue
            relevant = resolve_relevant_parent_ids(chunks, case)
            units = [resolve_relevant_parent_ids(chunks, {"evidence": [item]})
                     for item in case["evidence"]]
            for mode, scores in rows.items():
                start = perf_counter()
                d = dense.search(cache[key], 10) if mode != "bm25" else []
                s = sparse.search(q, 20) if mode != "dense" else []
                pool = _rrf_fuse(d, s, 20) if d and s else d or s
                ranked = parents(pool, by_id)
                if mode in ("rerank", "legacy_fold", "features"):
                    ranked = rerank_with_features(q, ranked)
                if mode == "legacy_fold":
                    ranked = fold_near_duplicate_pages(ranked)
                if mode == "features":
                    before = ranked[:5]
                    ranked = fold_near_duplicate_pages(ranked, preserve_expansions=True)
                ms = (perf_counter() - start) * 1000
                if mode == "features":
                    previous = {c.get("parent_id", c["id"]) for c in before}
                    kept = {c.get("parent_id", c["id"]) for c in ranked[:5]}
                    for label, unit in zip(case["evidence"], units, strict=True):
                        if previous & unit and not kept & unit:
                            losses[loss_kind(before, ranked[:5], label, unit)] += 1
                ids = [c.get("parent_id", c["id"]) for c in ranked]
                covered = all(unit.intersection(ids[:5]) for unit in units)
                scores.append(dict(metrics(ids, relevant), all_labels5=int(covered), ms=ms))
            for field in ("hit5", "recall5", "all_labels5", "mrr10"):
                delta = rows["features"][-1][field] - rows["legacy_fold"][-1][field]
                change = "better" if delta > 0 else "worse" if delta < 0 else "same"
                changes[f"{field}_{change}"] += 1
        n = len(rows["bm25"])
        if not n:
            raise ValueError("No cached queries")
        summary = {"total": len(cases), "paired": n, "lost_labels5": dict(losses),
                   "vs_legacy_fold": dict(changes)}
        for mode, scores in rows.items():
            summary[mode] = {k: round(mean(row[k] for row in scores), 5)
                             for k in scores[0] if k != "ms"}
            summary[mode]["p95_ms"] = round(sorted(row["ms"] for row in scores)[math.ceil(.95 * n) - 1], 3)
        report[group] = summary
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
