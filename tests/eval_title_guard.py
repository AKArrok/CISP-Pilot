"""Offline title fusion ablation with fixed relevance labels and no answer generation."""

from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from unittest.mock import patch

import config
from retrieval.hybrid import HybridRetriever

from retrieval.bm25 import BM25Index
from tests.eval_cached_retrieval import metrics
from tests.eval_retrieval_gold import resolve_relevant_parent_ids
from tests.eval_title_identifier import BASE


def promote(bank, q, k):
    base = bank.search(q, len(bank.metadata))
    ranked = bank.rank_with_titles(q, max(k, 30), base)
    if not base:
        return ranked[:k]
    return ([base[0]] + [r for r in ranked if r["id"] != base[0]["id"]])[:k]


def application(bank, chunks):
    service = HybridRetriever.__new__(HybridRetriever)
    service._bm25 = bank
    service._dense_degraded = False
    service._chunks_by_id = {c["id"]: c for c in chunks}

    def run(q, preferred):
        with (
            patch.multiple(
                config,
                COURSE_SPARSE_BODY_FIRST=preferred,
                CISP_COURSE_EVIDENCE_MODE=True,
                ENABLE_DENSE_RETRIEVAL=False,
                DENSE_DEGRADED_SPARSE_K=60,
                RRF_K=20,
                ENABLE_QUERY_REWRITE=True,
                ENABLE_FEATURE_RERANKING=True,
                ENABLE_LEARNED_RANKING=False,
                ENABLE_RERANKING=False,
            ),
            patch("storage.cache.get_json", return_value=None),
            patch("storage.cache.set_json"),
        ):
            return service.retrieve(q, top_k=10)

    return run


def summarize(rows):
    result = {}
    for arm in rows[0]["arms"]:
        scores = [row["arms"][arm] for row in rows]
        old = [row["arms"]["app" if arm.startswith("app") else "title"] for row in rows]
        result[arm] = {
            **{k: round(mean(s[k] for s in scores), 6) for k in ("recall5", "mrr10", "ndcg10")},
            "hit6": sum(s["hit6"] for s in scores),
            "wins": [
                i
                for i, (a, b) in enumerate(zip(old, scores, strict=True), 1)
                if b["hit6"] and not a["hit6"]
            ],
            "losses": [
                i
                for i, (a, b) in enumerate(zip(old, scores, strict=True), 1)
                if a["hit6"] and not b["hit6"]
            ],
            "unit_losses": sum(
                b["recall6"] < a["recall6"] for a, b in zip(old, scores, strict=True)
            ),
        }
    return result


def report():
    hashes = {}

    def read(path):
        raw = path.read_bytes()
        hashes[path.name] = sha256(raw).hexdigest()
        return json.loads(raw)

    chunks = read(Path("data/kb_chunks.json"))
    frozen = read(BASE / "chunks.json")
    results = {"sha256": hashes}
    for group in ["gold", "holdout", "exposed"]:
        source = frozen if group == "exposed" else chunks
        cases = (
            read(BASE / "egress-plan.json")["cases"]
            if group == "exposed"
            else read(Path(f"tests/fixtures/retrieval_{group}.json"))
        )
        bank = BM25Index.build(source)
        run = application(bank, source)
        rows = []
        for case in cases:
            q = case["question"]
            labels = (
                {case["target_chunk_id"]}
                if group == "exposed"
                else resolve_relevant_parent_ids(source, case)
            )
            if not labels:
                raise ValueError("Missing labels")
            base = bank.search(q, 30)
            ranked = bank.search_with_titles(q, 30)
            arms = {"body": base, "title": ranked, "promote": promote(bank, q, 30)}
            arms.update(app=run(q, False), app_visible=run(q, True))
            with patch.object(bank, "search_with_titles", partial(promote, bank)):
                arms["app_preferred"] = run(q, False)
            before, after = arms["app"], arms["app_visible"]
            if (
                sorted(before[:6], key=lambda c: c["id"])
                != sorted(after[:6], key=lambda c: c["id"])
                or before[6:] != after[6:]
            ):
                raise ValueError("Evidence window drift")
            scores = {}
            for arm, items in arms.items():
                ids = list(dict.fromkeys(c.get("parent_id", c["id"]) for c in items))
                if group == "exposed":
                    unique = {}
                    for c in items:
                        unique.setdefault(c.get("parent_id", c["id"]), c["id"])
                    ids = list(unique.values())
                hits = labels.intersection(ids[:6])
                scores[arm] = dict(
                    **metrics(ids, labels),
                    hit6=bool(hits),
                    recall6=len(hits) / len(labels),
                    first=next((i for i, idx in enumerate(ids, 1) if idx in labels), None),
                )
            rows.append({"arms": scores, "reordered": before != after})
        results[group] = dict(n=len(rows), summary=summarize(rows), rows=rows)
    return results


if __name__ == "__main__":
    data = report()
    for group in ("gold", "holdout", "exposed"):
        print(group, data[group]["summary"])
