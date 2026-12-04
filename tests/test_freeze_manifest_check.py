"""冻结清单校验器的单元测试（freeze-prep-20261130）。"""

import json

from scripts.freeze_manifest_check import (
    REQUIRED_ENTRY_FIELDS,
    REQUIRED_MANIFEST_FIELDS,
    check_manifest,
)


def _write(tmp_path, name, payload):
    path = tmp_path / name
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_bytes(payload)
    return path


def _good_manifest(tmp_path):
    frozen = _write(tmp_path, "frozen-input.txt", "已冻结输入内容\n")
    entry = {
        "id": "CASE-01",
        "status": "frozen-ready",
        "evidence_ref": "合成课件 第1页",
        "inputs": [{"path": str(frozen), "sha256": _sha256_of(frozen)}],
    }
    return {
        "group": "test-group",
        "description": "测试用冻结清单",
        "status_summary": {"frozen-ready": 1, "blocked-missing": 0},
        "entries": [entry],
    }


def _sha256_of(path):
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_manifest_required_fields_present(tmp_path):
    manifest = _good_manifest(tmp_path)
    result = check_manifest(manifest)
    assert result.ok
    assert result.errors == []
    assert result.entries_ok == 1
    assert result.entries_blocked == 0
    for field in REQUIRED_MANIFEST_FIELDS:
        assert field in manifest


def test_manifest_missing_required_field_is_error(tmp_path):
    manifest = _good_manifest(tmp_path)
    del manifest["group"]
    result = check_manifest(manifest)
    assert not result.ok
    assert any("group" in e for e in result.errors)


def test_manifest_must_be_json_object(tmp_path):
    path = _write(tmp_path, "bad.json", "[1, 2, 3]")
    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)
    result = check_manifest(payload)
    assert not result.ok


def test_entry_missing_required_field_is_error(tmp_path):
    manifest = _good_manifest(tmp_path)
    del manifest["entries"][0]["evidence_ref"]
    result = check_manifest(manifest)
    assert not result.ok
    assert any("evidence_ref" in e for e in result.errors)


def test_entry_input_file_missing_is_error(tmp_path):
    manifest = _good_manifest(tmp_path)
    manifest["entries"][0]["inputs"][0]["path"] = str(tmp_path / "no-such-file.txt")
    result = check_manifest(manifest)
    assert not result.ok
    assert any("no-such-file.txt" in e for e in result.errors)


def test_entry_input_sha256_mismatch_is_error(tmp_path):
    manifest = _good_manifest(tmp_path)
    manifest["entries"][0]["inputs"][0]["sha256"] = "0" * 64
    result = check_manifest(manifest)
    assert not result.ok
    assert any("sha256" in e for e in result.errors)


def test_blocked_entry_without_reason_is_error(tmp_path):
    manifest = _good_manifest(tmp_path)
    manifest["entries"].append({
        "id": "CASE-02",
        "status": "blocked-missing",
        "evidence_ref": "合成课件 第2页",
        "inputs": [],
    })
    result = check_manifest(manifest)
    assert not result.ok
    assert any("CASE-02" in e and "missing_reason" in e for e in result.errors)


def test_blocked_entry_with_reason_is_allowed_and_flagged(tmp_path):
    manifest = _good_manifest(tmp_path)
    manifest["entries"].append({
        "id": "CASE-02",
        "status": "blocked-missing",
        "evidence_ref": "合成课件 第2页",
        "inputs": [],
        "missing_reason": "本机未定位到对应冻结输入文件",
    })
    result = check_manifest(manifest)
    assert result.ok
    assert result.entries_blocked == 1
    assert result.entries_ok == 1
    assert result.blocked_ids == ["CASE-02"]
    # 校验器不得把 blocked 美化为 frozen-ready
    assert "CASE-02" not in result.frozen_ids


def test_frozen_entry_requires_at_least_one_input(tmp_path):
    manifest = _good_manifest(tmp_path)
    manifest["entries"][0]["inputs"] = []
    result = check_manifest(manifest)
    assert not result.ok


def test_entry_status_must_be_known(tmp_path):
    manifest = _good_manifest(tmp_path)
    manifest["entries"][0]["status"] = "probably-frozen"
    result = check_manifest(manifest)
    assert not result.ok


def test_entry_id_must_be_unique(tmp_path):
    manifest = _good_manifest(tmp_path)
    manifest["entries"].append(dict(manifest["entries"][0]))
    result = check_manifest(manifest)
    assert not result.ok
    assert any("重复" in e for e in result.errors)


def test_entry_fields_contract():
    assert set(REQUIRED_ENTRY_FIELDS) >= {"id", "status", "evidence_ref", "inputs"}
    assert set(REQUIRED_MANIFEST_FIELDS) >= {"group", "description", "entries"}


def test_resolve_default_root_prefers_main_workspace_from_worktree(tmp_path):
    from scripts.freeze_manifest_check import resolve_default_root

    main_ws = tmp_path / "CISP"
    worktree = main_ws / ".worktrees" / "freeze-prep"
    (worktree / "scripts").mkdir(parents=True)
    assert resolve_default_root(worktree / "scripts" / "check.py") == main_ws.resolve()
    # 非 worktree 检出：返回调用者给的根，不做替换
    plain = tmp_path / "plain-repo" / "scripts" / "check.py"
    assert resolve_default_root(plain) == plain.resolve()


def test_real_manifests_in_delivery_dir_are_valid():
    import pathlib

    import pytest

    from scripts.freeze_manifest_check import resolve_default_root

    repo_root = pathlib.Path(__file__).resolve().parents[1]
    base = repo_root / "docs" / "engineering-delivery" / "freeze-prep-20261130" / "manifests"
    files = sorted(base.glob("*.json"))
    assert files, "应至少存在一份冻结清单"
    data_root = resolve_default_root(repo_root)
    if not (data_root / "data" / "evaluation").exists():
        pytest.skip("real manifests reference untracked local data/ assets; clean checkout has none")
    for path in files:
        with open(path, encoding="utf-8") as fh:
            manifest = json.load(fh)
        result = check_manifest(manifest, root=data_root)
        assert result.ok, f"{path.name}: {result.errors}"
