"""Public verification of both title ablations, including the failed app route."""

import json
from pathlib import Path

from tests.eval_title_guard import summarize


def test_public_title_results():
    path = (
        Path(__file__).resolve().parents[1]
        / "docs/engineering-delivery/selection-contract-20261220/ranking.json"
    )
    report = json.loads(path.read_bytes())
    for group, n, changed in (("gold", 80, 24), ("holdout", 100, 22), ("exposed", 10, 2)):
        records = report[group]["rows"]
        assert len(records) == n == report[group]["n"]
        assert sum(row["reordered"] for row in records) == changed
        scores = summarize(records)
        assert scores == report[group]["summary"]
        for row in records:
            arms = row["arms"]
            for key in ("hit6", "recall6"):
                assert arms["app"][key] == arms["app_visible"][key]
            for item in arms.values():
                rank = item["first"]
                assert item["hit6"] == (rank is not None and rank <= 6)
                assert item["mrr10"] == (1 / rank if rank and rank <= 10 else 0)
        for key in ("recall5", "mrr10", "ndcg10"):
            assert scores["app_visible"][key] >= scores["app"][key]
    assert report["gold"]["summary"]["app_preferred"]["losses"] == [6, 50]
    assert report["holdout"]["summary"]["promote"]["wins"] == [25, 28, 37]
