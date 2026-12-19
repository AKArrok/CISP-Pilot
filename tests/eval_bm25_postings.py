"""Paired warm-query benchmark with an exact scan oracle from 669cc12."""

from collections import Counter
import gc
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
from time import perf_counter_ns
import tracemalloc
from unittest.mock import patch

from retrieval import bm25


class ScanCore:
    """单通道 BM25 打分（词级或 bigram 级共用）。"""

    def __init__(self, docs_tokens: list[list[str]]):
        self.doc_lens = [len(d) for d in docs_tokens]
        self.avgdl = sum(self.doc_lens) / max(len(docs_tokens), 1)
        self.tfs = [Counter(d) for d in docs_tokens]
        df: Counter = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        n = len(docs_tokens)
        # BM25+ 风格平滑 IDF
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def score(self, q_tokens: list[str]) -> list[float]:
        scores = []
        k1, b = 1.5, 0.75
        for i, tf in enumerate(self.tfs):
            if not tf:
                scores.append(0.0)
                continue
            s = 0.0
            dl = self.doc_lens[i]
            for t in q_tokens:
                if t in tf:
                    s += (
                        self.idf.get(t, 0.0)
                        * tf[t]
                        * (k1 + 1)
                        / (tf[t] + k1 * (1 - b + b * dl / self.avgdl))
                    )
            scores.append(s)
        return scores


def build(core, chunks, tokens):
    with patch.object(bm25, "_BM25Core", core):
        bank = bm25.BM25Index(tokens[0], chunks)
        bank._title_index = bm25.BM25Index(tokens[1], chunks)
        return bank


def timing(samples):
    return {
        "p50_ms": median(samples) / 1e6,
        "p95_ms": sorted(samples)[math.ceil(0.95 * len(samples)) - 1] / 1e6,
    }


def benchmark(chunks, queries):
    tokens = [
        [bm25.tokenize(c.get("embedding_text", c["text"])) for c in chunks],
        [bm25.tokenize(c.get("title", "")) for c in chunks],
    ]
    cores = {"scan": ScanCore, "postings": bm25._BM25Core}
    report = {"documents": len(chunks), "queries": len(queries), "build": {}}
    for name, core in cores.items():
        gc.collect()
        tracemalloc.start()
        bank = build(core, chunks, tokens)
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        del bank
        report["build"][name] = {"bytes": current, "peak": peak, "ms": []}
    banks = {}
    for r in range(3):
        for name in list(cores)[:: (-1) ** r]:
            gc.collect()
            start = perf_counter_ns()
            bank = build(cores[name], chunks, tokens)
            report["build"][name]["ms"].append((perf_counter_ns() - start) / 1e6)
            banks[name] = bank

    for method in ("search", "search_with_titles"):
        digest = sha256()
        rounds = []
        functions = {k: getattr(bank, method) for k, bank in banks.items()}
        for r in range(4):
            times = {k: [] for k in banks}
            for i, q in enumerate(queries):
                pair = {}
                for k in list(banks)[:: (-1) ** (r + i)]:
                    start = perf_counter_ns()
                    pair[k] = functions[k](q, 30)
                    times[k].append(perf_counter_ns() - start)
                if pair["scan"] != pair["postings"]:
                    raise ValueError(f"Rank or score drift at {method} {i}")
                if not r:
                    digest.update(json.dumps(pair["scan"], sort_keys=True).encode())
            if r:
                rounds.append({k: dict(**timing(ns), ns=ns) for k, ns in times.items()})
        report[method] = {"sha256": digest.hexdigest(), "rounds": rounds}
    return report


def report():
    paths = [
        Path("data/kb_chunks.json"),
        Path("tests/fixtures/retrieval_gold.json"),
        Path("tests/fixtures/retrieval_holdout.json"),
    ]
    raw = [p.read_bytes() for p in paths]
    results = benchmark(
        json.loads(raw[0]), [case["question"] for b in raw[1:] for case in json.loads(b)]
    )
    results["inputs"] = {p.name: sha256(b).hexdigest() for p, b in zip(paths, raw, strict=True)}
    return results


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
