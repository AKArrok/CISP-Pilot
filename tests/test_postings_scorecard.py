import json

import pytest

from scripts.postings_scorecard import ROUND, scorecard, retrieval, http, DIRECTORY


def test_anonymous_postings_results():
    results = scorecard()
    for key in ("search", "search_with_titles"):
        assert results["compact"][key]["p95_reduction_percent"] >= 20
    assert set(results["http"]) == {"miss", "hit"}


def test_partial_measurement_rejected():
    data = json.loads((ROUND / "postings.json").read_bytes())
    data["search"]["rounds"][0]["scan"]["ns"].pop()
    with pytest.raises(ValueError, match="Invalid timing"):
        retrieval(data)


def test_unpaired_http_rejected():
    runs = json.loads((ROUND / "http.json").read_bytes())
    cases = json.loads((DIRECTORY / "windows.json").read_bytes())
    rows = runs[2]["postings"]["miss"]["rows"]
    rows[0], rows[1] = rows[1], rows[0]
    with pytest.raises(ValueError, match="Wrong paired order"):
        http(runs, cases)
