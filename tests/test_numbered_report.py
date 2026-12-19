"""Recalculate the paired results using only anonymous records."""

from decimal import Decimal
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs/engineering-delivery"
ROUND = ROOT / "selection-contract-20261220"


def test_paired_numbered():
    rows = json.loads((ROUND / "paired.json").read_bytes())
    old = json.loads((ROOT / "qa-splits-20261219/verdicts.json").read_bytes())["rows"]
    assert [r["index"] for r in rows] == [
        25,
        28,
        37,
        35,
        49,
        55,
        60,
        62,
        11,
        93,
        14,
        19,
        74,
        95,
        48,
    ]
    for r in rows:
        assert r["before"] == old[r["index"] - 1]["guarded"]
        assert r["control"] == bool(r["before"])
        assert bool(r["result"].get("rendered")) == bool(r["after"])
        assert not r["result"].get("invalid_citation")
        if r["after"]:
            v = r["after"]
            assert v["strict"] == (
                v["support"] and v["complete"] and v["citation"] and not v["gap"]
            )
    assert [r["index"] for r in rows if not r["after"]] == [35]
    assert [r["index"] for r in rows if r["result"].get("abstained")] == [25, 28, 37]
    assert [r["index"] for r in rows if (r["after"] or {}).get("strict") and not r["control"]] == [
        49,
        55,
        60,
    ]
    assert sum(r["before"]["strict"] and r["after"]["strict"] for r in rows if r["control"]) == 8


def test_numbered_cost():
    total = Decimal(0)
    for name, n in (("selection", 15), ("review", 14)):
        batch = json.loads((ROUND / f"{name}-calls.json").read_bytes())
        assert [r["index"] for r in batch["calls"]] == list(range(1, n + 1))
        for r in batch["calls"]:
            assert r["finish"] == "stop"
            assert Decimal(r["usd"]) == Decimal(3 * r["input"] + 12 * r["output"]) / 10000000
        cost = sum(Decimal(r["usd"]) for r in batch["calls"]) * Decimal("6.6667")
        assert cost == Decimal(batch["cny"]) <= Decimal(batch["cap"])
        total += cost
    assert total == Decimal("0.09565647828")
