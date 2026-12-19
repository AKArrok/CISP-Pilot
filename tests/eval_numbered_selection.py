"""Offline paired audit of the numbered selection experiment. No paid calls."""

import hashlib
import json
from pathlib import Path

from agents.numbered_selection import bind, messages
from scripts.course_excerpt_answer import CourseSelectionRejected
from tests.eval_qa_verdict import VERDICTS, evaluate, judge_messages, verdict
from tests.eval_qa_windows import PACKET, load, replay, resolve_relevant_parent_ids, selection

SELECT = Path("data/evaluation/qa-numbered-20261220")
REVIEW = Path("data/evaluation/qa-numbered-review-20261220")


def receipt(packet, stamp, expected):
    fingerprint = hashlib.sha256(
        (packet / "requests.json").read_bytes() + (packet / "run.py").read_bytes()
    )
    if fingerprint.hexdigest() != stamp or load(packet / "requests.json") != expected:
        raise ValueError("Packet drift")
    for j, req in enumerate(expected, 1):
        if load(packet / f"{j}-sent.json") != req["body"]:
            raise ValueError("Sent content drift")
        result = load(packet / f"{j}-receipt.json")["choices"][0]
        yield result["message"]["content"] if result["finish_reason"] == "stop" else None


def cohort(rows):
    failed = [i for i, row in enumerate(rows, 1) if row[2].get("rejected")]
    controls = [
        i for i, row in enumerate(rows, 1) if row[2].get("rendered") and not row[2]["relation"]
    ]
    controls.sort(
        key=lambda i: hashlib.sha256(("20261220" + rows[i - 1][0]["id"]).encode()).digest()
    )
    order = [25, 28, 37, 35, 49, 55, 60]
    if failed != sorted(order):
        raise ValueError("Changed failure set")
    return order + controls[:8]


def report():
    rows = list(replay())
    baseline = evaluate()["rows"]
    ids = cohort(rows)
    old = load(PACKET / "requests.json")
    requests = [
        dict(
            id=f"{i}-numbered",
            body=dict(
                old[i - 1]["body"], messages=messages(rows[i - 1][0]["question"], rows[i - 1][1])
            ),
        )
        for i in ids
    ]
    chunks = load(Path("data/kb_chunks.json"))
    results, reviews, awaiting = [], [], []
    template = load(VERDICTS / "requests.json")[0]["body"]
    responses = receipt(
        SELECT, "fe3bfe082b40848b96ba3feb346947aad5932a162cdfd036e93b6f37ed68f52f", requests
    )
    for i, raw in zip(ids, responses, strict=True):
        case, cs, flags, _ = rows[i - 1]
        q = case["question"]
        try:
            normalized = bind(raw, q)
        except CourseSelectionRejected:
            new, answer = dict(rejected=True), None
        else:
            new, answer = selection(normalized, q, cs, resolve_relevant_parent_ids(chunks, case))
        new.pop("error", None)
        row = dict(
            index=i,
            control=bool(flags.get("rendered")),
            before=baseline[i - 1]["guarded"],
            result=new,
            after=None,
        )
        results.append(row)
        if answer:
            reviews.append(
                dict(
                    id=f"{i}-numbered-review",
                    body=dict(template, messages=judge_messages(q, cs, answer)),
                )
            )
            awaiting.append(row)
    responses = receipt(
        REVIEW, "94a2451c2dd641a586ac16ae42b963e74350e7fe6eb46f2a28e5e257ba03de9c", reviews
    )
    for row, raw in zip(awaiting, responses, strict=True):
        row["after"] = verdict(raw) if raw else None
    return results


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
