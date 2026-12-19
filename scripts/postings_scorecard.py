"""Recompute the paired retrieval and loopback timings from anonymous measurements."""

import json
from math import ceil
from random import Random
from statistics import median

from scripts.qa_scorecard import DIRECTORY, indexed, latencies, require

ROUND = DIRECTORY.parent / "selection-contract-20261220"
METHODS = ("scan", "postings")


def retrieval(data):
    require(data["queries"] == 180 and data["documents"] == 1077, "Wrong retrieval cohort")
    output = {}
    for route in ("search", "search_with_titles"):
        rounds = data[route]["rounds"]
        require(len(rounds) == 3, "Missing timings")
        output[route] = {}
        for method in METHODS:
            timings = []
            for record in rounds:
                row = record[method]
                ordered = sorted(row["ns"])
                require(
                    len(ordered) == 180 and all(type(t) is int and t > 0 for t in ordered),
                    "Invalid timing",
                )
                p50, p95 = median(ordered) / 1e6, ordered[ceil(0.95 * len(ordered)) - 1] / 1e6
                require([p50, p95] == [row["p50_ms"], row["p95_ms"]], "Percentile mismatch")
                timings.append((p50, p95))
            output[route][method] = [median(col) for col in zip(*timings, strict=True)]
        old, new = (output[route][m][1] for m in METHODS)
        output[route]["p95_reduction_percent"] = round((1 - new / old) * 100, 2)
    return output


def http(runs, windows):
    cases = indexed([r for r in windows["rows"] if not r["relation"]])
    require(len(cases) == 96 and len(runs) == 3, "Wrong HTTP cohort")
    output = {}
    for status in ("miss", "hit"):
        output[status] = {}
        for method in METHODS:
            timings = []
            for seed, run in enumerate(runs):
                group = run[method][status]
                order = sorted(cases)
                if seed:
                    Random(seed).shuffle(order)
                require(order == [r["index"] for r in group["rows"]], "Wrong paired order")
                values = latencies(group, cases)
                summary = group["summary"]
                require(
                    (summary["n"], summary["done"], summary["protocol_rejections"]) == (96, 89, 7),
                    "Wrong outcomes",
                )
                throughput = round(len(order) / sum(r["total_ms"] / 1000 for r in group["rows"]), 2)
                require(throughput == summary["serial_per_second"], "Throughput mismatch")
                timings.append([*values["first_ms"], *values["total_ms"], throughput])
            output[status][method] = dict(
                zip(
                    ("first_p50", "first_p95", "total_p50", "total_p95", "serial_qps"),
                    (median(col) for col in zip(*timings, strict=True)),
                    strict=True,
                )
            )
    return output


def scorecard():
    def read(name):
        return json.loads((ROUND / name).read_bytes())

    scan = read("postings-v1.json")
    compact = read("postings.json")
    for route in ("search", "search_with_titles"):
        require(scan[route]["sha256"] == compact[route]["sha256"], "Retrieval mismatch")
    ranking = read("ranking.json")
    require(
        compact["inputs"] == scan["inputs"]
        and all(ranking["sha256"][k] == v for k, v in compact["inputs"].items()),
        "Asset mismatch",
    )
    windows = json.loads((DIRECTORY / "windows.json").read_bytes())
    return dict(
        first_trial=retrieval(scan),
        compact=retrieval(compact),
        http=http(read("http.json"), windows),
    )


if __name__ == "__main__":
    print(json.dumps(scorecard(), indent=2))
