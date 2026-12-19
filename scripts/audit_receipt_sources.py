"""Read-only audit of the closeout and its frozen follow-up. No response bodies or IDs."""
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def audit(root):
    base = root / "data/evaluation/cisp-coverage-20261128"
    raw = (base / "final-closeout-20261130/ledger-reconciliation.json").read_bytes()
    ledger = json.loads(raw)
    logs = list(base.glob("*-run/receipts.jsonl"))
    packets = ["flash-20261215" + suffix for suffix in
               ("", "-identifier", "-remaining", "-guard", "-calibration", "-claims-v2", "-tail")]
    packets.extend(("qa-flash-20261219", "qa-verdict-20261219", "qa-adjacent-20261219", "qa-stability-20261219"))
    packets.extend(("qa-numbered-20261220", "qa-numbered-review-20261220"))
    for packet in packets:
        followup = root / "data/evaluation" / packet
        if not (followup / "ledger-reconciliation.json").exists():
            continue
        logs.append(followup / "receipts.jsonl")
        updated = (followup / "ledger-reconciliation.json").read_bytes()
        current = json.loads(updated)
        prior = ledger.get("unconfirmed_requests", [])
        if (current["parent_sha256"] != digest(raw)
                or current.get("unconfirmed_requests", [])[:len(prior)] != prior
                or current["batches"][:-1] != ledger["batches"]
                or current["unexpected_route"] != ledger["unexpected_route"]):
            raise ValueError("Closeout history mismatch")
        raw, ledger = updated, current
    batches = {b["raw_sha256"]: b for b in ledger["batches"]}
    if len(batches) != len(ledger["batches"]):
        raise ValueError("Duplicate batch hash")
    for source in (root, root / ".worktrees/dispatch-c-20261206"):
        logs.extend((source / ".cisp-closeout-runtime-20261119").glob("*/receipts.jsonl"))
    methods = Counter()
    ids = set()
    verified = set()
    cost = Decimal(0)
    for path in sorted(logs):
        original = path.read_bytes()
        rows = [json.loads(line) for line in original.splitlines() if line.strip()]
        canonical = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
        method, key = "raw", digest(original)
        if key not in batches:
            method, key = "sorted_json", digest(canonical.encode())
        if key not in batches or key in verified:
            continue
        batch = batches[key]
        totals = Counter()
        for row in rows:
            response = row["response"]
            output = response.get("llm_output", response)
            rid = output["id"]
            if not rid or rid in ids:
                raise ValueError("Missing or duplicate receipt ID")
            ids.add(rid)
            usage = output.get("token_usage", output.get("usage"))
            for field in ("prompt_tokens", "completion_tokens"):
                value = usage[field]
                if type(value) is not int or value < 0 or row.get("usage", usage)[field] != value:
                    raise ValueError("Usage mismatch")
                totals[field] += value
        estimated = (3 * totals["prompt_tokens"] + 12 * totals["completion_tokens"]) / Decimal(10_000_000)
        if (len(rows) != batch["receipts"] or any(batch[k] != v for k, v in totals.items())
                or estimated != Decimal(batch["peak_uncached_estimate_usd"])):
            raise ValueError("Batch totals mismatch")
        cost += estimated
        methods[method] += 1
        verified.add(key)
    total = sum(Decimal(b["peak_uncached_estimate_usd"]) for b in batches.values())
    count = sum(b["receipts"] for b in batches.values())
    if total != Decimal(ledger["peak_uncached_estimate_usd"]) or count != ledger["distinct_receipts"]:
        raise ValueError("Ledger rollup mismatch")
    pending = ledger.get("unconfirmed_requests", [])
    return dict(unconfirmed_requests=len(pending),
                reserved_usd=str(sum(Decimal(r["reservation_usd"]) for r in pending)),
                ledger_sha256=digest(raw), ledger_batches=len(batches), ledger_receipts=count,
                verified_by_method=dict(methods), verified_unique_ids=len(ids), verified_usd=str(cost),
                pending_batches=len(batches) - len(verified), pending_receipts=count - len(ids),
                pending_usd=str(total - cost), historic_unknown=ledger["unknown_after_incident"],
                historic_reservation_cny=ledger["unexpected_route"]["conservative_reservation_cny"])


if __name__ == "__main__":
    print(json.dumps(audit(Path(__file__).resolve().parents[1]), indent=2))
