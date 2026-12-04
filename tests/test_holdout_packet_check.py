"""组③ HOLDOUT-EGRESS-PACKET 执行包校验的单元测试（holdout-packet-20261205）。

新增校验协议：
- 执行包 manifest 除既有 freeze-prep 字段协议外，还需满足：
  1. questions 字段必须等于 10，且 10 个条目 id 唯一、以 NEXT-SEALED-01..10 编号；
  2. 每题条目必须带 retrieval_options（k=6、dense/query_variants/vector_memory 全 false）；
  3. 每题条目必须引用包内两件 docs 侧文件（egress-plan-boundary.json / questions-reference.json）且哈希一致；
  4. 输入哈希与 group3 冻结清单逐字一致（questions/rubric/inventory 三件）；
  5. egress-plan-boundary 的 allowed_context_pool 每段必须带 text_sha256 锚（哈希锚定的外发边界），
     且每题 preflight.context_ids 全部在池内；
  6. 已知缺口条目（如 NEXT-SEALED-02 目标页不在 k=6 窗内）必须显式声明，不得静默美化。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.freeze_manifest_check import (
    check_holdout_packet,
    check_manifest,
    resolve_default_root,
)

EXPECTED_QUESTION_IDS = [f"NEXT-SEALED-{i:02d}" for i in range(1, 11)]
GROUP3_FROZEN_HASHES = {
    "questions": "822e1a977fb45399bf8e566889f98cc69f9e7eed2934756b392589e3fc09ee0b",
    "rubric": "6e24f6dca16bd532897c303ee9b966f3ef94c0a3432cf90fc4e540e742baeb65",
    "inventory": "da2d29f91b01ea942c17d7a9946a9ed16e1b0b81dc132b8f0e5b7bdddde233f5",
}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_real_packet():
    """加载真实执行包（worktree 检出内）。不存在时跳过——干净检出没有 docs 交付外的本机件。"""
    repo_root = Path(__file__).resolve().parents[1]
    packet_dir = repo_root / "docs" / "engineering-delivery" / "holdout-packet-20261205"
    manifest_path = packet_dir / "manifest.json"
    if not manifest_path.is_file():
        pytest.skip("holdout packet not generated in this checkout")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    boundary = json.loads((packet_dir / "egress-plan-boundary.json").read_text(encoding="utf-8"))
    return repo_root, packet_dir, manifest, boundary


def test_check_holdout_packet_missing_on_older_module_raises_helpfully():
    """Red 前置：新协议函数必须存在于校验器（不存在时本测试在旧代码上失败）。"""
    assert callable(check_holdout_packet)


def test_real_packet_manifest_passes_freeze_protocol(tmp_path):
    """执行包 manifest 必须先满足既有 freeze-prep 字段/哈希协议。

    inputs 混有两种相对路径：docs/ 侧在 worktree 检出内解析，data/ 侧相对
    主工作区解析（data/ 属未跟踪本机证据）。故按前缀分流到对应根核对，
    两个根各自报出的错误都不得存在。
    """
    repo_root, packet_dir, manifest, _boundary = _load_real_packet()
    data_root = resolve_default_root(repo_root)
    if not (data_root / "data" / "evaluation").exists():
        pytest.skip("real packet references untracked local data/ assets; clean checkout has none")
    entries = manifest["entries"]
    for entry in entries:
        entry["inputs"] = [
            dict(item, path=(str(data_root / item["path"]) if item["path"].startswith("data/") else str(repo_root / item["path"])))
            for item in entry["inputs"]
        ]
    result = check_manifest(manifest, root=Path("."))
    assert result.ok, f"freeze protocol errors: {result.errors}"
    assert result.entries_ok == 10


def test_real_packet_has_ten_unique_sealed_ids():
    repo_root, _packet_dir, manifest, _boundary = _load_real_packet()
    assert manifest["questions"] == 10
    ids = [entry["id"] for entry in manifest["entries"]]
    assert ids == EXPECTED_QUESTION_IDS


def test_real_packet_entries_declare_retrieval_options():
    repo_root, _packet_dir, manifest, _boundary = _load_real_packet()
    for entry in manifest["entries"]:
        options = entry.get("retrieval_options")
        assert isinstance(options, dict), f"{entry['id']}: 缺 retrieval_options"
        assert options.get("k") == 6, f"{entry['id']}: k 必须冻结为 6"
        for flag in ("dense", "query_variants", "vector_memory"):
            assert options.get(flag) is False, f"{entry['id']}: {flag} 必须为 false"


def test_real_packet_inputs_match_group3_frozen_hashes():
    repo_root, _packet_dir, manifest, _boundary = _load_real_packet()
    data_root = resolve_default_root(repo_root)
    if not (data_root / "data" / "evaluation").exists():
        pytest.skip("real packet references untracked local data/ assets; clean checkout has none")
    declared = {
        "data/evaluation/cisp-coverage-20261128/next-final-author-local/sealed/sealed-questions.json": GROUP3_FROZEN_HASHES["questions"],
        "data/evaluation/cisp-coverage-20261128/next-final-author-local/sealed/private-rubric.json": GROUP3_FROZEN_HASHES["rubric"],
        "data/evaluation/cisp-coverage-20261128/next-final-author-source-inventory.json": GROUP3_FROZEN_HASHES["inventory"],
    }
    for entry in manifest["entries"]:
        seen = {item["path"]: item["sha256"] for item in entry["inputs"]}
        for path, expected in declared.items():
            assert seen.get(path) == expected, f"{entry['id']}: {path} 哈希与 group3 冻结清单不一致"
            actual = _sha256_file(data_root / path)
            assert actual == expected, f"{entry['id']}: {path} 实际哈希漂移"


def test_real_packet_boundary_pool_anchored_and_closed(tmp_path):
    repo_root, packet_dir, _manifest, boundary = _load_real_packet()
    pool = boundary["allowed_context_pool"]
    assert pool, "上下文池不能为空"
    for chunk_id, meta in pool.items():
        assert meta.get("text_sha256"), f"{chunk_id}: 池内每段必须有 text_sha256 锚"
        assert chunk_id.startswith("chunk_")
    for case in boundary["cases"]:
        assert case["id"] in EXPECTED_QUESTION_IDS
        for attempt in case["preflight"]:
            for chunk_id in attempt["context_ids"]:
                assert chunk_id in pool, f"{case['id']}: 上下文 {chunk_id} 越出冻结池"


def test_real_packet_declares_known_gap_for_missing_target():
    """NEXT-SEALED-02 目标页不在 k=6 窗内，必须显式 known_gaps，不得美化。"""
    repo_root, _packet_dir, manifest, boundary = _load_real_packet()
    gap_ids = {gap["id"] for gap in boundary.get("known_gaps", [])}
    for case in boundary["cases"]:
        if not case["target_in_frozen_k6"]:
            assert case["id"] in gap_ids, f"{case['id']}: 目标页不在窗内却未声明 known_gaps"
    assert manifest["known_gaps"], "manifest 必须携带 known_gaps 声明"


def test_check_holdout_packet_synthetic_red(tmp_path):
    """合成负例：哈希漂移 / 池越界 / 缺口未声明都必须被新协议判失败。"""
    repo_root, packet_dir, manifest, boundary = _load_real_packet()
    data_root = resolve_default_root(repo_root)
    if not (data_root / "data" / "evaluation").exists():
        pytest.skip("real packet references untracked local data/ assets; clean checkout has none")

    # 基线：真实包通过新协议
    ok_result = check_holdout_packet(manifest, boundary, packet_dir=packet_dir, data_root=data_root)
    assert ok_result.ok, f"真实包应通过: {ok_result.errors}"
    assert ok_result.entries_ok == 10

    # 负例 1：questions 数量不符
    bad = json.loads(json.dumps(manifest))
    bad["questions"] = 9
    assert not check_holdout_packet(bad, boundary, packet_dir=packet_dir, data_root=data_root).ok

    # 负例 2：某题 retrieval_options.k 漂移
    bad = json.loads(json.dumps(manifest))
    bad["entries"][0]["retrieval_options"]["k"] = 8
    assert not check_holdout_packet(bad, boundary, packet_dir=packet_dir, data_root=data_root).ok

    # 负例 3：包内 docs 侧文件哈希漂移
    bad = json.loads(json.dumps(manifest))
    for item in bad["entries"][0]["inputs"]:
        if item["path"].endswith("questions-reference.json"):
            item["sha256"] = "0" * 64
    result = check_holdout_packet(bad, boundary, packet_dir=packet_dir, data_root=data_root)
    assert not result.ok

    # 负例 4：上下文池缺 text_sha256 锚
    bad_boundary = json.loads(json.dumps(boundary))
    first = next(iter(bad_boundary["allowed_context_pool"]))
    del bad_boundary["allowed_context_pool"][first]["text_sha256"]
    assert not check_holdout_packet(manifest, bad_boundary, packet_dir=packet_dir, data_root=data_root).ok

    # 负例 5：context_ids 越出池
    bad_boundary = json.loads(json.dumps(boundary))
    bad_boundary["cases"][0]["preflight"][0]["context_ids"].append("chunk_outside_pool_0000")
    assert not check_holdout_packet(manifest, bad_boundary, packet_dir=packet_dir, data_root=data_root).ok

    # 负例 6：目标页不在窗内且未声明缺口
    bad_boundary = json.loads(json.dumps(boundary))
    bad_boundary["cases"][0]["target_in_frozen_k6"] = False
    bad_boundary["known_gaps"] = [g for g in bad_boundary["known_gaps"] if g["id"] != "NEXT-SEALED-01"]
    result = check_holdout_packet(manifest, bad_boundary, packet_dir=packet_dir, data_root=data_root)
    assert not result.ok

    # 负例 7：条目 id 不齐（缺 NEXT-SEALED-10）
    bad = json.loads(json.dumps(manifest))
    bad["entries"] = bad["entries"][:9]
    result = check_holdout_packet(bad, boundary, packet_dir=packet_dir, data_root=data_root)
    assert not result.ok
