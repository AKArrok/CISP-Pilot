"""Run pytest explicitly on this file with local frozen QA receipts. No provider."""

import pytest

from retrieval import bm25
from tests import eval_qa_http as loopback
from tests.eval_bm25_postings import ScanCore
from test_http_identity import accounts as accounts


@pytest.mark.parametrize(
    "seed,method",
    [(0, "scan"), (0, "postings"), (1, "postings"), (1, "scan"), (2, "scan"), (2, "postings")],
)
def test_paired(accounts, monkeypatch, seed, method):
    folder = loopback.ROOT / "data/evaluation/qa-title-20261220" / method
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(loopback, "PRIVATE", folder)
    monkeypatch.setenv("CISP_LOOPBACK_SEED", str(seed))
    monkeypatch.setattr(loopback.config, "COURSE_SPARSE_BODY_FIRST", False)
    if method == "scan":
        monkeypatch.setattr(bm25, "_BM25Core", ScanCore)
    loopback.test_loopback(accounts, monkeypatch)
