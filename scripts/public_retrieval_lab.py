"""Inspect exact sparse score contributions on a public offline development corpus."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from retrieval.bm25 import BM25Index

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "evaluation/nist-public-http-full32-final-v1"


def assets(directory=SOURCE):
    manifest = json.loads((directory / "manifest.json").read_bytes())

    def read(name):
        raw = (directory / name).read_bytes()
        lf = raw.replace(b"\r\n", b"\n")
        if manifest["frozen_sha256"][name] not in {
            sha256(b).hexdigest() for b in (lf, lf.replace(b"\n", b"\r\n"))
        }:
            raise ValueError("Unexpected public fixture content")
        return json.loads(raw)

    return read("chunks.json"), read("cases.json")


def reconstruct(explanation, size, muted=()):
    scores = [0.0] * size
    for feature in explanation["features"]:
        if feature["owner"] not in muted:
            for index, value in feature["postings"]:
                scores[index] += value
    return [(i, scores[i]) for i in sorted(range(size), key=lambda i: -scores[i]) if scores[i] > 0]


def distinct(ranked, chunks):
    found = {}
    for i, score in ranked:
        found.setdefault(chunks[i]["locator"], (i, score))
    return found


def inspect(index, question):
    trace = index.explain(question)
    items = index.metadata
    ranked = reconstruct(trace, len(items))
    actual = index.search(question, len(items))
    if [(items[i]["id"], s) for i, s in ranked] != [(r["id"], r["score"]) for r in actual]:
        raise ValueError("Contribution mismatch")
    return trace


def analyze(trace, chunks):
    def order(muted):
        return list(distinct(reconstruct(trace, len(chunks), muted), chunks))

    baseline = order([])
    terms = dict.fromkeys(f["owner"] for f in trace["features"] if f["postings"])
    return baseline, {t: order([t]) for t in terms}


def report():
    chunks, cases = assets()
    index = BM25Index.build(chunks)
    source = BM25Index.build([dict(r, embedding_text=r["text"]) for r in chunks])
    rows = []
    for case in cases:
        q = case["question"]
        trace = inspect(index, q)
        base, masks = analyze(trace, chunks)
        english = list(distinct(reconstruct(inspect(source, q), len(chunks)), chunks))
        rows.append(
            dict(
                id=case["id"],
                question=q,
                kind=case["kind"],
                target=case["target_locator"],
                base=base,
                source=english,
                masks=masks,
                **trace,
            )
        )
    return dict(locators=[r["locator"] for r in chunks], rows=rows)


def summarize(rows):
    def hit(row, arm, k):
        return row["target"] in row[arm][:k]

    output = {
        arm: [sum(hit(r, arm, k) for r in rows) for k in (1, 2)] for arm in ("source", "base")
    }
    masks = [(r, order) for r in rows for order in r["masks"].values()]
    output.update(
        n=len(rows),
        masks=len(masks),
        empty=sum(not order for _, order in masks),
        changed=sum(bool(order) and order[:1] != r["base"][:1] for r, order in masks),
        lost=sum(hit(r, "base", 2) and r["target"] not in order[:2] for r, order in masks),
        vulnerable=sum(
            hit(r, "base", 2) and any(r["target"] not in a[:2] for a in r["masks"].values())
            for r in rows
        ),
    )
    return output


def explain_query(question, muted):
    chunks, _ = assets()
    trace = inspect(BM25Index.build(chunks), question)
    ranked = distinct(reconstruct(trace, len(chunks), muted), chunks)
    results = []
    for name, (index, score) in ranked.items():
        terms = {}
        for f in trace["features"]:
            word = f["owner"]
            if word in muted:
                continue
            for i, value in f["postings"]:
                if i == index:
                    terms[word] = terms.get(word, 0.0) + value
        results.append(dict(locator=name, score=score, contributions=terms))
    return dict(channel=trace["channel"], matches=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query")
    parser.add_argument("--mute", action="append", default=[])
    args = parser.parse_args()
    if args.query is not None:
        result = explain_query(args.query, args.mute)
    else:
        if args.mute:
            parser.error("--mute requires --query")
        rows = report()["rows"]
        result = {
            "all": summarize(rows),
            **{
                kind: summarize([r for r in rows if r["kind"] == kind])
                for kind in sorted({r["kind"] for r in rows})
            },
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))
