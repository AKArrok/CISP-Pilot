import json
from pathlib import Path

import pytest

from retrieval.bm25 import BM25Index
from scripts.public_retrieval_lab import (
    SOURCE,
    assets,
    explain_query,
    inspect,
    reconstruct,
    report,
    summarize,
)


def test_public_report_matches_browser():
    path = (
        Path(__file__).resolve().parents[1]
        / "docs/engineering-delivery/retrieval-lab-20261220/lab.html"
    )
    saved = json.loads(path.read_text("utf8").split('id="dataset">', 1)[1].split("</script>", 1)[0])
    rebuilt = report()
    assert summarize(rebuilt["rows"]) == dict(
        source=[1, 1], base=[31, 32], n=32, masks=205, empty=0, changed=12, lost=7, vulnerable=5
    )
    # Native math.log can differ in the final bit across OSes. Local reconstruction is exact.
    for left, right in zip(rebuilt["rows"], saved["rows"], strict=True):
        for a, b in zip(left["features"], right["features"], strict=True):
            for (i, x), (j, y) in zip(a.pop("postings"), b.pop("postings"), strict=True):
                assert i == j and x == pytest.approx(y, abs=1e-12, rel=0)
    assert saved == rebuilt


def test_control_masking_and_empty_query():
    _, cases = assets()
    q = cases[15]["question"]
    assert explain_query(q, [])["matches"][0]["locator"] == "ia-2"
    assert explain_query(q, ["员工"])["matches"][0]["locator"] == "at-2"
    assert explain_query(q, ["培训"])["matches"][3]["locator"] == "at-2"
    assert not explain_query("", [])["matches"]


def test_owner_groups_keep_duplicates_ties_and_mixed_terms():
    bank = BM25Index.build([dict(id=i, text="培训") for i in [2, 1, 0]])
    plain = inspect(bank, "培训 培训")
    assert plain["channel"] == "word" and len(plain["features"]) == 2
    assert [i for i, _ in reconstruct(plain, 3)] == [0, 1, 2]
    mixed = inspect(bank, "培训 培训 unknown")
    assert mixed["channel"] == "mixed"
    assert sum(f["owner"] == "培训" for f in mixed["features"]) == 4
    assert not reconstruct(mixed, 3, ["培训"])
    assert inspect(BM25Index.build([]), "")["features"] == []


def test_reject_fixture_drift_and_allow_git_newlines(tmp_path):
    for name in ["manifest.json", "chunks.json", "cases.json"]:
        (tmp_path / name).write_bytes((SOURCE / name).read_bytes().replace(b"\r\n", b"\n"))
    assert assets(tmp_path) == assets()
    (tmp_path / "cases.json").write_bytes(b"[]")
    with pytest.raises(ValueError, match="Unexpected public fixture"):
        assets(tmp_path)
