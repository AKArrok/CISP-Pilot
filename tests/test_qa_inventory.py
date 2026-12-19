from copy import deepcopy

import pytest

from scripts.qa_inventory import clusters, matching_key, partition, review_packet
from scripts.qa_review import bundle, compare, html, validate


def test_numbers_do_not_hide_duplicates_or_drop_real_conditions():
    assert matching_key(dict(question="７．标准 A", num=7)) == matching_key(dict(question="标准 a"))
    assert matching_key(dict(question="7.5 秒", num=7)) == "7.5秒"
    assert matching_key(dict(question="T<5")) != matching_key(dict(question="T>5"))


def test_duplicate_across_threads_keeps_both_conversations_together():
    rows = [dict(question="甲乙丙", thread="one"), dict(question="重复？", thread="one"),
            dict(question="重复", thread="two"), dict(question="另一问", thread="two"),
            dict(question="无关联")]
    assert clusters(rows)[0] == [[0, 1, 2, 3], [4]]


def test_near_duplicate_and_transitive_exposure_are_quarantined():
    q = "please describe the full process for checking a document"
    rows = [dict(question=q, role="train"), dict(question=q + "s", role="regression"),
            dict(question=q, role="bank", domain="a", id="x")]
    stats, details, chosen = partition(rows, ["a"])
    assert not chosen and stats["sampled"] == {"a": 0}
    assert details["historical"] == {"quarantine": [[0, 1]]}
    assert details["near_pairs"] == [[0, 1]]


def test_review_packet_is_blind_and_sampling_stable():
    rows = [dict(question=q, options=dict.fromkeys("ABCD", "x"), role="bank", id=q, domain="a",
                 answer="B", analysis="never emit") for q in ("类型一", "类型二", "类型三")]
    chosen = partition(rows, ["a"], 2)[2]
    assert len(chosen) == 2
    assert partition(rows[::-1], ["a"], 2)[2] == chosen
    assert all(set(row) == {"question", "options", "id"} for row in review_packet(chosen))


@pytest.fixture
def pair():
    data = bundle([dict(id="x", question="</script><script>throw 1</script>", options=dict.fromkeys("ABCD", "x"))],
                  [dict(id="p", source="doc", page=2, text="核实原始证据。")])
    first = dict(version=data["version"], attested=True, reviewer="one",
                 rows={"x": dict(decision="A", source="p", quote="核实原始证据。", note="依据明确")})
    second = deepcopy(first)
    second["reviewer"] = "two"
    return data, first, second


def test_untrusted_text_is_not_executable_and_matching_is_not_gold(pair):
    data, a, b = pair
    assert "<script>throw" not in html(data)
    assert compare(data, a, b)["verified_gold"] == 0
    b["rows"]["x"]["decision"] = "D"
    assert compare(data, a, b)["counts"] == {"decision_conflict": 1}
    b["reviewer"] = "  ONE "
    with pytest.raises(ValueError):
        compare(data, a, b)


@pytest.mark.parametrize("key,value", [("attested", False), ("rows", {}), ("version", "different")])
def test_missing_and_changed_ballots_rejected(pair, key, value):
    data, a, _ = pair
    with pytest.raises(ValueError):
        validate(data, dict(a, **{key: value}))


@pytest.mark.parametrize("key,value", [("decision", ""), ("note", ""), ("source", "other"), ("quote", "这是虚构原文。")])
def test_invalid_evidence_rejected(pair, key, value):
    data, a, _ = pair
    a["rows"]["x"][key] = value
    with pytest.raises(ValueError):
        validate(data, a)


def test_shared_gap_and_evidence_conflict_are_not_automatically_accepted(pair):
    data, a, b = pair
    b["rows"]["x"]["quote"] = "核实原始证据"
    assert compare(data, a, b)["counts"] == {"evidence_conflict": 1}
    for ballot in (a, b):
        ballot["rows"]["x"].update(decision="insufficient", source="", quote="")
    assert compare(data, a, b)["counts"] == {"shared_gap": 1}
