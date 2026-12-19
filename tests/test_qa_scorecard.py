import json

import pytest

from scripts.qa_scorecard import DIRECTORY, indexed, latencies, scorecard


def test_public_dec19_reproduction():
    summary = scorecard()
    assert summary["calls"] == 270
    assert summary["quality"]["guarded_strict"] == 84
    assert summary["http_completed"] == 534
    assert summary["http_questions"] == 96
    assert summary["http_strict"] == 80


def test_duplicate_or_optimistic_latency_fails():
    with pytest.raises(ValueError, match="Repeated"):
        indexed([{"index": 1}, {"index": 1}])
    data = json.loads((DIRECTORY / "loopback.json").read_bytes())["hit"]
    cases = {r["index"]: {"rendered": r["done"]} for r in data["rows"]}
    data["summary"]["first_ms"][1] = 0
    with pytest.raises(ValueError, match="Percentile"):
        latencies(data, cases)
