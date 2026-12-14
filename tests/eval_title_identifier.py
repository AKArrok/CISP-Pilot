"""Paired title-ranking replay. Reads frozen local packets, prints aggregate counts only."""
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from retrieval.bm25 import BM25Index
from tests.eval_retrieval_gold import resolve_relevant_parent_ids

BASE = Path("data/evaluation/cisp-coverage-20261128/final-reacceptance/holdout-dispatch-10-v2")


def top_six(rows):
    seen = set()
    result = []
    for row in rows:
        parent = row.get("parent_id", row["id"])
        if parent not in seen:
            seen.add(parent)
            result.append(row)
        if len(result) == 6:
            break
    return result


def main():
    report = {"sha256": {}}

    def read(path):
        raw = path.read_bytes()
        report["sha256"][path.name] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw)

    chunks = read(BASE / "chunks.json")
    bank = BM25Index.build(chunks)
    groups = {"previously_exposed": read(BASE / "egress-plan.json")["cases"]}
    for group in ("gold", "holdout"):
        groups[group] = read(Path(f"tests/fixtures/retrieval_{group}.json"))
    for group, cases in groups.items():
        before, after = [], []
        changed = matches = 0
        for case in cases:
            q = case["question"]
            with patch("retrieval.bm25._preserve_identifiers", lambda q, base, ranked: ranked):
                old = top_six(bank.search_with_titles(q, 30))
            new = top_six(bank.search_with_titles(q, 30))
            changed += old != new
            if "target_chunk_id" in case:
                target = case["target_chunk_id"]
                matches += [r["id"] for r in old] == case["preflight"][0]["context_ids"]
                for scores, rows in ((before, old), (after, new)):
                    scores.append(int(any(r["id"] == target for r in rows)))
            else:
                labels = resolve_relevant_parent_ids(chunks, case)
                if not labels:
                    raise ValueError("Unresolved source")
                for scores, rows in ((before, old), (after, new)):
                    parents = {r.get("parent_id", r["id"]) for r in rows}
                    scores.append(len(labels & parents) / len(labels))
        report[group] = dict(n=len(cases), changed=changed,
                             hits=[sum(bool(v) for v in scores) for scores in (before, after)],
                             mean=[round(sum(scores) / len(scores), 6) for scores in (before, after)],
                             worse=sum(b < a for a, b in zip(before, after, strict=True)))
        if group == "previously_exposed":
            report[group]["exact_baseline_windows"] = matches
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
