"""Evidence matching and equal-context caps, independent of DB/network/providers."""
from pathlib import Path

import pytest

import config
from scripts.probe_complex_rag import cap_contexts, coverage, prepare, read, validate_selection


def piece(text, *, source="book", page=1, parent="p1", child="c1"):
    return {"id": child, "parent_id": parent, "source": source, "page": page,
            "domain": "业务连续性", "text": text}


def case():
    return {"requirements": [{"id": "rto", "evidence": [
        {"source": "book", "page": 1, "must_contain": ["RTO", "恢复时间"]}]}]}


def test_equivalent_content_on_another_page_is_not_a_proven_miss():
    result = coverage(case(), [piece("RTO 是恢复时间目标", source="summary", page=9)])
    assert result["anchor_fraction"] == 0
    assert result["content_proxy_fraction"] == 1
    assert not result["requirements"][0]["candidate_missing"]


def test_retrieving_correct_page_without_required_content_does_not_pass():
    result = coverage(case(), [piece("这一页讨论备份")])
    assert result["anchor_fraction"] == 0 and result["content_proxy_fraction"] == 0


def test_exact_evidence_and_normalized_terms_match():
    result = coverage(case(), [piece("r t o 是恢复 时间目标")])
    assert result["anchor_fraction"] == 1


def test_context_budget_enforces_unique_parents_and_character_cap():
    contexts = [piece("a" * 2000, parent=f"p{i}", child=f"c{i}") for i in range(7)]
    contexts.insert(1, piece("duplicate parent", parent="p0", child="other"))
    capped = cap_contexts(contexts, "query", rank=False)
    assert len(capped) == 3
    assert sum(len(c["text"]) for c in capped) == 6000
    assert len({c["parent_id"] for c in capped}) == len(capped)
    assert len(cap_contexts([piece("a", parent=f"p{i}") for i in range(7)], "query", rank=False)) == 5


@pytest.mark.skipif(
    not Path(config.KB_CHUNKS_PATH).is_file(), reason="requires local knowledge corpus",
)
def test_case_freeze_resolves_every_requirement_in_real_corpus(tmp_path):
    prepare(tmp_path)
    dataset = read(tmp_path / "cases.json")
    assert len(dataset["cases"]) == 8
    for item in dataset["cases"]:
        proof = [c for values in item["corpus_proof"].values() for c in values]
        assert coverage(item, proof)["anchor_fraction"] == 1
    assert dataset["budgets"]["answer_characters_max"] == 6000


def test_invalid_baseline_cannot_enter_answer_comparison():
    screening = {"cases": [{"id": "x", "status": "invalid"}]}
    selection = {"selected_ids": ["x"], "semantic_review_complete": True}
    with pytest.raises(ValueError, match="invalid full-RAG"):
        validate_selection(selection, screening)


def test_semantic_review_required_and_case_limit_enforced():
    screening = {"cases": [{"id": "x", "status": "valid"}]}
    with pytest.raises(ValueError, match="semantic review"):
        validate_selection({"selected_ids": ["x"]}, screening)
    with pytest.raises(ValueError, match="one and three"):
        validate_selection({"selected_ids": [], "semantic_review_complete": True}, screening)
    validate_selection({"selected_ids": ["x"], "semantic_review_complete": True}, screening)
