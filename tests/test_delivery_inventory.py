"""delivery_inventory 只读盘点的固定输入测试。

用 tmp_path 构造四种目录形态：三件套齐全、缺 continuation、缺账本、含未跟踪文件。
盘点半径只到 docs/engineering-delivery 一级子目录，不改任何现有交付目录。
"""

import json
import subprocess
import sys
from pathlib import Path

from scripts.delivery_inventory import build_markdown_summary, scan_delivery_root

README_TEXT = "# 实验记录\n问题描述与验收条件。"
CONTINUATION_TEXT = "{}"
LEDGER_TEXT = "# 账本\n费用记录。"


def git(repo_dir: Path, *args: str) -> str:
    """在临时仓库里跑 git，返回 stdout；失败抛错。"""
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "HOME": str(repo_dir),
    }
    import os

    merged = dict(os.environ, **env)
    out = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=merged,
        check=True,
    )
    return out.stdout


def init_repo(tmp_path: Path) -> Path:
    """创建一个 git 仓库，docs/engineering-delivery 为盘点根目录。"""
    repo = tmp_path / "repo"
    root = repo / "docs" / "engineering-delivery"
    root.mkdir(parents=True)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "commit.gpgsign", "false")
    return root


def add_dir(root: Path, name: str, *, readme=True, continuation=True, ledger=True, commit=True):
    """按需创建一个实验目录并 git add/commit；ledger 固定写进 cost_ledger.md。"""
    d = root / name
    d.mkdir(parents=True)
    if readme:
        (d / "README.md").write_text(README_TEXT, encoding="utf-8")
    if continuation:
        (d / "continuation.json").write_text(CONTINUATION_TEXT, encoding="utf-8")
    if ledger:
        (d / "cost_ledger.md").write_text(LEDGER_TEXT, encoding="utf-8")
    (d / "RESULT.md").write_text("# 结果\n通过。", encoding="utf-8")
    if commit:
        git(root.parent.parent, "add", "--", str(d))
        git(root.parent.parent, "commit", "-q", "-m", "add " + name)


def test_scanner_reports_complete_directory(tmp_path):
    root = init_repo(tmp_path)
    add_dir(root, "full-suite-20261130")
    inventory = scan_delivery_root(root)
    assert len(inventory) == 1
    entry = inventory[0]
    assert entry["name"] == "full-suite-20261130"
    assert entry["file_count"] == 4  # README + continuation + ledger + RESULT.md
    assert entry["readme"] is True
    assert entry["continuation"] is True
    assert entry["ledger"] is True
    assert entry["untracked_files"] == []
    assert entry["has_result_evidence"] is True


def test_scanner_flags_missing_continuation_and_ledger(tmp_path):
    root = init_repo(tmp_path)
    add_dir(root, "no-continuation-20261130", continuation=False)
    add_dir(root, "no-ledger-20261130", ledger=False)
    inventory = scan_delivery_root(root)
    by_name = {e["name"]: e for e in inventory}
    assert by_name["no-continuation-20261130"]["continuation"] is False
    assert by_name["no-continuation-20261130"]["ledger"] is True
    assert by_name["no-ledger-20261130"]["continuation"] is True
    assert by_name["no-ledger-20261130"]["ledger"] is False


def test_scanner_marks_untracked_without_verdict(tmp_path):
    root = init_repo(tmp_path)
    add_dir(root, "tracked-20261130")
    loose = root / "with-untracked-20261130"
    loose.mkdir()
    (loose / "README.md").write_text(README_TEXT, encoding="utf-8")
    (loose / "continuation.json").write_text(CONTINUATION_TEXT, encoding="utf-8")
    (loose / "cost_ledger.md").write_text(LEDGER_TEXT, encoding="utf-8")
    inventory = scan_delivery_root(root)
    by_name = {e["name"]: e for e in inventory}
    assert by_name["with-untracked-20261130"]["untracked_files"] == [
        "README.md",
        "continuation.json",
        "cost_ledger.md",
    ]
    assert by_name["tracked-20261130"]["untracked_files"] == []


def test_scanner_ignores_stray_top_level_files(tmp_path):
    root = init_repo(tmp_path)
    add_dir(root, "only-dir-20261130")
    (root / "stray.json").write_text("{}", encoding="utf-8")
    inventory = scan_delivery_root(root)
    assert len(inventory) == 1
    assert inventory[0]["name"] == "only-dir-20261130"


def test_scanner_reads_tracked_status_from_worktree_index(tmp_path):
    """与主仓行为一致：用 git ls-files 判断跟踪状态。"""
    root = init_repo(tmp_path)
    add_dir(root, "committed-20261130")
    inventory = scan_delivery_root(root)
    assert inventory[0]["untracked_files"] == []


def test_markdown_summary_contains_gap_columns(tmp_path):
    root = init_repo(tmp_path)
    add_dir(root, "full-suite-20261130")
    add_dir(root, "no-continuation-20261130", continuation=False)
    add_dir(root, "no-ledger-20261130", ledger=False)
    inventory = scan_delivery_root(root)
    md = build_markdown_summary(inventory)
    assert "| 目录 | 文件数 | README | continuation | ledger |" in md
    assert "full-suite-20261130" in md
    assert "缺 continuation" in md
    assert "缺账本" in md
    assert "齐全" in md


def test_cli_writes_json_and_markdown(tmp_path):
    root = init_repo(tmp_path)
    add_dir(root, "full-suite-20261130")
    out_dir = tmp_path / "out"
    script = Path(__file__).resolve().parents[1] / "scripts" / "delivery_inventory.py"
    result = subprocess.run(
        [sys.executable, str(script), "--root", str(root), "--out", str(out_dir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    assert "delivery-inventory" in result.stdout or "目录" in result.stdout
    payload = json.loads((out_dir / "inventory_result.json").read_text(encoding="utf-8"))
    assert payload["directory_count"] == 1
    assert payload["directories"][0]["name"] == "full-suite-20261130"
    assert (out_dir / "inventory_result.md").exists()
