"""Recompute the Dec 19 quality, cost and timing claims from public aggregate records."""
from collections import Counter
from decimal import Decimal
import json
from math import ceil
from pathlib import Path
from statistics import median

DIRECTORY = Path(__file__).resolve().parents[1] / "docs/engineering-delivery/qa-splits-20261219"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def indexed(rows):
    result = {row["index"]: row for row in rows}
    require(len(result) == len(rows), "Repeated question")
    return result


def latencies(group, cases):
    rows = indexed(group["rows"])
    require(rows.keys() == cases.keys(), "Incomplete HTTP cohort")
    for i, row in rows.items():
        require(row["done"] is cases[i].get("rendered", False), "Unexpected completion")
        require((row["first_ms"] is not None) == row["done"], "Unexpected first event")
        require(0 <= (row["first_ms"] or 0) <= row["total_ms"], "Invalid event order")
    good = [row for row in rows.values() if row["done"]]
    require(good and group["summary"]["done"] == len(good), "Completion count mismatch")
    result = {}
    for k in ("first_ms", "total_ms"):
        times = sorted(row[k] for row in good)
        pair = [times[ceil(len(times) * p) - 1] for p in (.50, .95)]
        require(pair == group["summary"][k], "Percentile mismatch")
        result[k] = pair
    return result


def scorecard(directory=DIRECTORY):
    def load(name):
        return json.loads((directory / f"{name}.json").read_bytes())

    records = indexed(load("windows")["rows"])
    reviews = indexed(load("verdicts")["rows"])
    require(set(records) == set(reviews) == set(range(1, 101)), "Changed denominator")
    totals = Counter()
    for i, row in records.items():
        require(row.get("guarded", False) == reviews[i]["changed"], "Variant mismatch")
        for key in ("retrieved", "rendered", "selected", "guarded", "rejected"):
            totals[key] += bool(row.get(key))
        for arm in ("original", "guarded"):
            result = reviews[i][arm]
            if result is None:
                require(row.get("rejected"), "Unexplained missing verdict")
                continue
            require(row.get("rendered"), "Unrendered response")
            strict = all(result[k] is True for k in ("support", "complete", "citation")) and result["gap"] is False
            require(result["strict"] is strict, "Strict verdict mismatch")
            totals[arm + "_strict"] += strict
    stable = load("stability")
    flips = sorted(k for k, (a, b) in stable["paired"].items() if a["strict"] != b["strict"])
    require(flips == stable["flips"] and len(stable["paired"]) == stable["repeated"], "Replication mismatch")

    calls, usd = 0, Decimal(0)
    for stage in ("select", "verdict", "adjacent", "stability"):
        batch = load(stage + "-calls")
        amounts = []
        for i, call in enumerate(batch["calls"], 1):
            amount = Decimal(call["input"] * 3 + call["output"] * 12) / 10_000_000
            require(i == call["index"] and Decimal(call["usd"]) == amount, "Call mismatch")
            amounts.append(amount)
        require(sum(amounts) * Decimal("6.6667") == Decimal(batch["cny"]), "Cost mismatch")
        calls += len(amounts)
        usd += sum(amounts)

    before, after = load("cache-before"), load("cache-after")
    require(before["content_sha256"] == after["content_sha256"] and before["config"] == after["config"],
            "Cache returned different content or config")
    p95 = []
    for bench in (before, after):
        warm = []
        for row in bench["trials"]:
            for mode in ("cold", "warm", "warm8"):
                require(row[mode]["hits"] == totals["retrieved"] and row[mode]["n"] == len(records),
                        "Retrieval drift")
            if row["background"] == 30000:
                warm.append(row["warm"]["p95_ms"])
        require(len(warm) == 3, "Missing trial")
        p95.append(median(warm))

    cases = {i: row for i, row in records.items() if not row["relation"]}
    strict = sum(bool(reviews[i]["guarded"] and reviews[i]["guarded"]["strict"]) for i in cases)
    samples = []
    for trial in ("loopback", "loopback-1", "loopback-2"):
        data = load(trial)
        require([r["index"] for r in data["miss"]["rows"]] == [r["index"] for r in data["hit"]["rows"]],
                "Unpaired timing")
        samples.append({mode: latencies(data[mode], cases) for mode in ("miss", "hit")})
    return dict(questions=len(records), quality=dict(totals), repeated=stable["repeated"], flips=len(flips),
                calls=calls, estimated_cny=str(usd * Decimal("6.6667")),
                cache_warm_p95_ms=p95, http_questions=len(cases), http_strict=strict,
                http_requests=2 * len(samples) * len(cases),
                http_completed=2 * len(samples) * sum(bool(r.get("rendered")) for r in cases.values()),
                http_first_p95_ms={k: [t[k]["first_ms"][1] for t in samples] for k in ("miss", "hit")})


if __name__ == "__main__":
    print(json.dumps(scorecard(), indent=2))
