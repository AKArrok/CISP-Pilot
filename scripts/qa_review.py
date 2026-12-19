"""Build a local-only review workbook and validate two independently returned ballots."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.qa_inventory import PRIVATE, ROOT, digest, write


def bundle(questions, chunks):
    cards = [{k: c[k] for k in ("id", "source", "page", "text")} for c in chunks]
    for rows in (questions, cards):
        if not rows or len({r["id"] for r in rows}) != len(rows):
            raise ValueError("Missing or duplicate IDs")
    if any(set(q) != {"id", "question", "options"} or set(q["options"]) != set("ABCD") for q in questions):
        raise ValueError("Unexpected review fields")
    payload = dict(questions=questions, cards=cards)
    payload["version"] = digest(json.dumps(payload, sort_keys=True, ensure_ascii=False))
    return payload


def html(payload):
    template = Path(__file__).with_name("qa_review.html").read_text("utf8")
    return template.replace("__DATA__", json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c"))


def validate(payload, ballot):
    if (ballot.get("version") != payload["version"] or ballot.get("attested") is not True
            or not isinstance(ballot.get("reviewer"), str) or not ballot["reviewer"].strip()):
        raise ValueError("Invalid attestation or packet")
    rows = ballot["rows"]
    if not isinstance(rows, dict) or set(rows) != {q["id"] for q in payload["questions"]}:
        raise ValueError("Question set changed")
    cards = {c["id"]: c["text"] for c in payload["cards"]}
    for row in rows.values():
        if set(row) != {"decision", "note", "source", "quote"} or not all(isinstance(v, str) for v in row.values()):
            raise ValueError("Invalid fields")
        if not row["note"].strip():
            raise ValueError("Missing justification")
        if row["decision"] in list("ABCD"):
            if (len(row["quote"].strip()) < 6 or row["quote"] not in cards.get(row["source"], "")):
                raise ValueError("Quote not found")
        elif row["decision"] not in ("insufficient", "ambiguous") or row["source"] or row["quote"]:
            raise ValueError("Invalid decision")
    return rows


def compare(payload, left, right):
    a, b = validate(payload, left), validate(payload, right)
    if left["reviewer"].strip().casefold() == right["reviewer"].strip().casefold():
        raise ValueError("Distinct reviewers required")
    groups = {}
    for key, item in a.items():
        if item["decision"] != b[key]["decision"]:
            status = "decision_conflict"
        elif item["decision"] in ("insufficient", "ambiguous"):
            status = "shared_gap"
        elif item["source"] != b[key]["source"] or item["quote"] != b[key]["quote"]:
            status = "evidence_conflict"
        else:
            status = "matched_pending_verification"
        groups[key] = status
    counts = Counter(groups.values())
    n = len(groups)
    return dict(n=n, decision_agreement=(n - counts["decision_conflict"]) / n,
                counts=dict(counts), status=groups, verified_gold=0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ballots", type=Path, nargs=2)
    args = parser.parse_args()
    raw = (PRIVATE / "blind.json").read_bytes()
    summary = json.loads((PRIVATE / "summary.json").read_bytes())
    import hashlib

    if hashlib.sha256(raw).hexdigest() != summary["queue_sha256"]:
        raise ValueError("Frozen queue changed")
    data = bundle(json.loads(raw), json.loads((ROOT / "data/kb_chunks.json").read_bytes()))
    if args.ballots:
        result = compare(data, *(json.loads(path.read_bytes()) for path in args.ballots))
        write(PRIVATE / "adjudication.json", result)
        print(result["counts"])
    else:
        with (PRIVATE / "review.html").open("x", encoding="utf8") as f:
            f.write(html(data))
        print(data["version"], len(data["questions"]), len(data["cards"]))


if __name__ == "__main__":
    main()
