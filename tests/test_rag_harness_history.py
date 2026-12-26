"""TEMP toy history and test-only human declarations, never real human review evidence."""
import hashlib
import json
import sys
from types import SimpleNamespace

import pytest

from scripts import rag_harness_contract as contract


HISTORY = (
    "tests/fixtures/retrieval_gold.json",
    "tests/fixtures/retrieval_holdout.json",
    "docs/rag-complex-experiment/cases.json",
    "docs/rag-complex-experiment/offline-selector-audit/cases.json",
)


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def freeze(dataset):
    for field, hash_field in (
        ("cases", "frozen_cases_sha256"),
        ("review_annotations", "review_annotations_sha256"),
    ):
        content = json.dumps(dataset[field], ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
        dataset[hash_field] = hashlib.sha256(content).hexdigest()
    return dataset


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    # No repository fixtures, config/.env, git commands, providers or DB are read.
    monkeypatch.setattr(contract, "__file__", str(tmp_path / "scripts/rag_harness_contract.py"))
    monkeypatch.setitem(sys.modules, "config", SimpleNamespace())
    monkeypatch.setattr(contract, "_git_value", lambda *args: None)
    for index, name in enumerate(HISTORY):
        rows = [{"id": f"toy-history-{index}", "question": f"Historical toy question {index}",
                 "evidence": [{"source": f"toy-history-source-{index}", "page": index}]}]
        write_json(tmp_path / name, rows if index < 2 else {"cases": rows})
    write_json(tmp_path / "tests/fixtures/retrieval_gold_split.json",
               {"train": ["toy-history-0"], "dev": []})
    # These synthetic declarations satisfy the gate only for this isolated unit test.
    reviewers = [{"reviewer_id": f"test-only-{index}", "independent_human": True,
                  "blinded_to_predictions": True, "blinded_to_other_reviewer": True,
                  "reviewed_at_utc": "2026-10-14T00:00:00Z"} for index in (1, 2)]
    dataset = freeze({
        "dataset_role": "locked_test", "independent_from_development": True,
        "scope": "TEMP toy; human declarations are test-only, not actual human review",
        "separation": {"case_ids_disjoint": True, "question_content_disjoint": True,
                       "source_groups_disjoint": True},
        "review_provenance": {"reviewers": reviewers, "adjudication": {
            "completed": True, "adjudicator_id": "test-only-adjudicator",
            "completed_at_utc": "2026-10-14T00:00:00Z"}},
        "cases": [{"id": "toy-locked", "question": "Locked toy?", "requirements": [{
            "id": "toy-goal", "evidence": [{"source": "toy-independent", "page": 99}]}]}],
        "review_annotations": [{"case_id": "toy-locked", "requirement_id": "toy-goal",
            "reviewer_labels": {"test-only-1": {"toy_label": True},
                                "test-only-2": {"toy_label": True}},
            "adjudicated_label": {"toy_label": True}}],
    })
    dataset_path = tmp_path / "locked/cases.json"
    write_json(dataset_path, dataset)
    return tmp_path, dataset, dataset_path


def manifest(root, dataset_path, role="locked_test", **kwargs):
    return contract.build_run_manifest(root, mode="test-only", dataset_path=dataset_path,
                                       dataset_role=role, safe_config={}, **kwargs)


@pytest.mark.parametrize("name", HISTORY)
def test_missing_required_history_blocks_validation_and_manifest(isolated, name):
    root, dataset, dataset_path = isolated
    (root / name).unlink()
    with pytest.raises(ValueError, match="development input"):
        contract.validate_dataset_role(dataset, dataset_path)
    with pytest.raises(ValueError, match="development input"):
        manifest(root, dataset_path)


@pytest.mark.parametrize("content", [
    b"", b"{", b"\xff", b"[]", b"{}", b'{"train": ["toy-id"]}',
    b'[{"id": "toy-bad", "question": 5}]',
    b'[{"id": "toy-bad", "question": "?!"}]',
    b'[{"question": "No comparable ID"}]',
])
def test_invalid_history_cannot_be_silently_skipped(isolated, content):
    root, dataset, dataset_path = isolated
    (root / HISTORY[2]).write_bytes(content)
    with pytest.raises(ValueError, match="development input"):
        contract.validate_dataset_role(dataset, dataset_path)


@pytest.mark.parametrize("content", [b"{", b"\xff", b"[]"])
def test_extra_discovered_history_is_also_required_to_be_comparable(isolated, content):
    root, dataset, dataset_path = isolated
    (root / "tests/fixtures/retrieval_extra.json").write_bytes(content)
    with pytest.raises(ValueError, match="development input"):
        contract.validate_dataset_role(dataset, dataset_path)


def test_unreadable_history_fails_closed(isolated, monkeypatch):
    root, dataset, dataset_path = isolated
    path_type = type(root)
    original = path_type.read_bytes

    def read_bytes(path):
        if path == root / HISTORY[0]:
            raise PermissionError("test-only unreadable history")
        return original(path)

    monkeypatch.setattr(path_type, "read_bytes", read_bytes)
    with pytest.raises(ValueError, match="development input"):
        contract.validate_dataset_role(dataset, dataset_path)


@pytest.mark.parametrize("name", HISTORY)
def test_dataset_path_cannot_exclude_required_history(isolated, name):
    root, dataset, _ = isolated
    # Include '..' to exercise resolved-path identity rather than spelling.
    excluded = root / "locked/.." / name
    with pytest.raises(ValueError, match="cannot exclude"):
        contract.validate_dataset_role(dataset, excluded)
    write_json(root / name, dataset)
    with pytest.raises(ValueError, match="cannot exclude"):
        manifest(root, root / name)


@pytest.mark.parametrize("row, message", [
    ({"id": "toy-locked", "question": "Different toy question"}, "IDs overlap"),
    ({"id": "different-toy", "question": "ＬＯＣＫＥＤ　ＴＯＹ!!"}, "normalized question"),
    ({"id": "different-toy", "question": "Different toy question",
      "evidence": [{"source": "TOY-INDEPENDENT", "page": "99"}]}, "evidence pages overlap"),
])
def test_real_overlap_is_rejected_by_validation_and_manifest(isolated, row, message):
    root, dataset, dataset_path = isolated
    write_json(root / HISTORY[1], [row])
    with pytest.raises(ValueError, match=message):
        contract.validate_dataset_role(dataset, dataset_path)
    with pytest.raises(ValueError, match=message):
        manifest(root, dataset_path)


def test_disjoint_history_passes_and_manifest_binds_all_checked_bytes(isolated, monkeypatch):
    root, dataset, dataset_path = isolated
    extra = "tests/fixtures/retrieval_extra.json"
    write_json(root / extra, [{"id": "extra-toy", "question": "Extra historical toy"}])
    assert contract.validate_dataset_role(dataset, dataset_path) == "locked_test"
    expected = {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                for name in (*HISTORY, extra, "locked/cases.json")}
    # Generic manifest hashing must not reread/re-hash any already checked input.
    monkeypatch.setattr(contract, "sha256_file", lambda path: pytest.fail(
        f"unexpected second hash read: {path}"))
    result = manifest(root, dataset_path)
    assert result["input_sha256"] == expected
    assert "tests/fixtures/retrieval_gold_split.json" not in result["input_sha256"]


def test_manifest_uses_history_bytes_that_were_actually_compared(isolated, monkeypatch):
    root, _, dataset_path = isolated
    history_path = root / HISTORY[0]
    checked_hash = hashlib.sha256(history_path.read_bytes()).hexdigest()
    path_type = type(root)
    original = path_type.read_bytes

    def read_bytes(path):
        content = original(path)
        if path == history_path:
            write_json(path, [{"id": "toy-locked", "question": "Locked toy?"}])
        return content

    monkeypatch.setattr(path_type, "read_bytes", read_bytes)
    result = manifest(root, dataset_path)
    assert result["input_sha256"][HISTORY[0]] == checked_hash
    assert hashlib.sha256(original(history_path)).hexdigest() != checked_hash
    # A subsequent check sees the changed bytes and refuses the overlap.
    with pytest.raises(ValueError, match="IDs overlap"):
        manifest(root, dataset_path)


@pytest.mark.parametrize("change, message", [
    ({"dataset_role": "development"}, "dataset_role"),
    ({"review_provenance": {}}, "two distinct human reviewers"),
    ({"frozen_cases_sha256": "wrong"}, "frozen_cases_sha256"),
    ({"review_annotations_sha256": "wrong"}, "review_annotations_sha256"),
])
def test_locked_manifest_reuses_existing_dataset_and_human_gates(isolated, change, message):
    root, dataset, dataset_path = isolated
    dataset.update(change)
    write_json(dataset_path, dataset)
    with pytest.raises(ValueError, match=message):
        manifest(root, dataset_path)


def test_manifest_missing_dataset_fails(isolated):
    root, _, dataset_path = isolated
    dataset_path.unlink()
    with pytest.raises(ValueError, match="readable dataset"):
        manifest(root, dataset_path)


def test_development_does_not_require_history_and_preserves_optional_nulls(tmp_path, monkeypatch):
    monkeypatch.setattr(contract, "__file__", str(tmp_path / "scripts/rag_harness_contract.py"))
    monkeypatch.setitem(sys.modules, "config", SimpleNamespace())
    monkeypatch.setattr(contract, "_git_value", lambda *args: None)
    dataset = {"cases": []}
    dataset_path = tmp_path / "development.json"
    write_json(dataset_path, dataset)
    assert contract.validate_dataset_role(dataset, dataset_path) == "development"
    result = manifest(tmp_path, dataset_path, role="development")
    assert result["input_sha256"]["tests/fixtures/retrieval_gold.json"] is None
    assert result["input_sha256"]["development.json"] is not None


@pytest.mark.parametrize("extra_exists", [False, True])
def test_locked_external_basename_collision_cannot_replace_dataset_hash(isolated, extra_exists):
    root, dataset, _ = isolated
    external_dataset = root.parent / (root.name + "-external") / "cases.json"
    extra = root.parent / (root.name + "-extra") / "cases.json"
    write_json(external_dataset, dataset)
    if extra_exists:
        write_json(extra, {"toy_extra": "different bytes, not a reviewed dataset"})
    with pytest.raises(ValueError, match="input labels collide"):
        manifest(root, external_dataset, extra_inputs=(extra,))
