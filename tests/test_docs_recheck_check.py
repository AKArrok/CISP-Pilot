"""docs_recheck_check 校验器的测试。

覆盖：65 份清单完整性、必需字段、引文/理由要求与负例（缺文档必须失败）。
"""

import copy
import json
from pathlib import Path

import pytest

from scripts.docs_recheck_check import (
    REQUIRED_FIELDS,
    VERDICTS,
    check_recheck_list,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
# 复核对象是主仓库工作区磁盘上的 docs/ 顶层 65 份（含未跟踪文档），
# 对主仓库全程只读。worktree 只用于保存产出与提交。
MAIN_REPO = REPO_ROOT.parent.parent
DOCS_DIR = MAIN_REPO / "docs"
LIST_PATH = (
    REPO_ROOT
    / "docs"
    / "engineering-delivery"
    / "docs-recheck-20261130"
    / "docs_recheck_list.json"
)

EXPECTED_COUNT = 65


@pytest.fixture(scope="module")
def real_list():
    with LIST_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def _sample_entry(path="docs/01-技术选型.md"):
    return {
        "path": path,
        "bytes": 4131,
        "sha256": "0" * 64,
        "verdict": "historical",
        "basis": [
            {"line": 1, "quote": "01 技术选型"}
        ],
        "notes": "",
    }


def test_required_fields_constant():
    assert REQUIRED_FIELDS == (
        "path",
        "bytes",
        "sha256",
        "verdict",
        "basis",
    )
    assert set(VERDICTS) == {
        "current",
        "needs-recheck",
        "historical",
        "unknown",
    }


def test_real_list_covers_all_65_docs(real_list):
    if len(list(DOCS_DIR.glob("*.md"))) != EXPECTED_COUNT:
        pytest.skip(f"real recheck list requires all {EXPECTED_COUNT} local docs (clean checkout tracks fewer)")
    problems = check_recheck_list(real_list, docs_dir=DOCS_DIR)
    assert problems == []
    disk_docs = sorted(p.name for p in DOCS_DIR.glob("*.md"))
    listed = sorted(e["path"] for e in real_list["entries"])
    assert listed == [f"docs/{name}" for name in disk_docs]
    assert len(real_list["entries"]) == EXPECTED_COUNT


def test_missing_doc_fails(real_list):
    if len(list(DOCS_DIR.glob("*.md"))) != EXPECTED_COUNT:
        pytest.skip(f"real recheck list requires all {EXPECTED_COUNT} local docs (clean checkout tracks fewer)")
    broken = copy.deepcopy(real_list)
    broken["entries"] = broken["entries"][:-1]
    problems = check_recheck_list(broken, docs_dir=DOCS_DIR)
    assert any("缺少" in p or "missing" in p for p in problems), problems


def test_extra_doc_fails(real_list):
    broken = copy.deepcopy(real_list)
    extra = _sample_entry("docs/99-不存在的文档.md")
    broken["entries"].append(extra)
    problems = check_recheck_list(broken, docs_dir=DOCS_DIR)
    assert problems, "清单多出磁盘上不存在的文档时必须报错"


def test_missing_required_field_fails(real_list):
    broken = copy.deepcopy(real_list)
    del broken["entries"][0]["sha256"]
    problems = check_recheck_list(broken, docs_dir=DOCS_DIR)
    assert problems


def test_bad_verdict_fails(real_list):
    broken = copy.deepcopy(real_list)
    broken["entries"][0]["verdict"] = "maybe"
    problems = check_recheck_list(broken, docs_dir=DOCS_DIR)
    assert problems


def test_historical_without_basis_fails(real_list):
    broken = copy.deepcopy(real_list)
    for entry in broken["entries"]:
        if entry["verdict"] == "historical":
            entry["basis"] = []
            break
    else:
        pytest.fail("真实清单应至少包含一条 historical 判定")
    problems = check_recheck_list(broken, docs_dir=DOCS_DIR)
    assert problems


def test_needs_recheck_without_basis_fails(real_list):
    broken = copy.deepcopy(real_list)
    for entry in broken["entries"]:
        if entry["verdict"] == "needs-recheck":
            entry["basis"] = []
            break
    else:
        pytest.fail("真实清单应至少包含一条 needs-recheck 判定")
    problems = check_recheck_list(broken, docs_dir=DOCS_DIR)
    assert problems


def test_unknown_without_reason_fails(real_list):
    broken = copy.deepcopy(real_list)
    entry = broken["entries"][0]
    entry["verdict"] = "unknown"
    entry["basis"] = []
    entry["notes"] = ""
    problems = check_recheck_list(broken, docs_dir=DOCS_DIR)
    assert problems


def test_quote_must_match_source_line(real_list):
    broken = copy.deepcopy(real_list)
    entry = broken["entries"][0]
    entry["verdict"] = "historical"
    entry["basis"] = [{"line": 1, "quote": "这行内容肯定不在文件里 12345"}]
    problems = check_recheck_list(broken, docs_dir=DOCS_DIR)
    assert problems, "引文与原文行不匹配时必须报错"


def test_current_entry_needs_reference_note(real_list):
    """current 判定必须注明被引用位置（notes 非空）。"""
    broken = copy.deepcopy(real_list)
    found = False
    for entry in broken["entries"]:
        if entry["verdict"] == "current":
            if entry.get("notes", ""):
                entry["notes"] = ""
                found = True
                break
    if not found:
        pytest.fail("真实清单应至少包含一条带引用注记的 current 判定")
    problems = check_recheck_list(broken, docs_dir=DOCS_DIR)
    assert problems


def test_synthetic_minimal_list_passes():
    """最小合成清单：两条与磁盘文档一致的记录可通过（用子集目录模拟）。"""
    import hashlib
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        (tmp_dir / "a.md").write_text("第一行\n", encoding="utf-8")
        (tmp_dir / "b.md").write_text("另一行\n", encoding="utf-8")

        def sha_of(path):
            return hashlib.sha256(path.read_bytes()).hexdigest()

        entries = [
            {
                "path": "docs/a.md",
                "bytes": (tmp_dir / "a.md").stat().st_size,
                "sha256": sha_of(tmp_dir / "a.md"),
                "verdict": "historical",
                "basis": [{"line": 1, "quote": "第一行"}],
                "notes": "",
            },
            {
                "path": "docs/b.md",
                "bytes": (tmp_dir / "b.md").stat().st_size,
                "sha256": sha_of(tmp_dir / "b.md"),
                "verdict": "historical",
                "basis": [{"line": 1, "quote": "另一行"}],
                "notes": "",
            },
        ]
        problems = check_recheck_list({"entries": entries}, docs_dir=tmp_dir)
        assert problems == []


def test_synthetic_missing_doc_fails():
    """磁盘有两份文档、清单只记录一份时必须失败。"""
    import hashlib
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        (tmp_dir / "a.md").write_text("第一行\n", encoding="utf-8")
        (tmp_dir / "b.md").write_text("另一行\n", encoding="utf-8")
        entries = [
            {
                "path": "docs/a.md",
                "bytes": (tmp_dir / "a.md").stat().st_size,
                "sha256": hashlib.sha256(
                    (tmp_dir / "a.md").read_bytes()
                ).hexdigest(),
                "verdict": "historical",
                "basis": [{"line": 1, "quote": "第一行"}],
                "notes": "",
            }
        ]
        problems = check_recheck_list({"entries": entries}, docs_dir=tmp_dir)
        assert problems and any("b.md" in p for p in problems)
