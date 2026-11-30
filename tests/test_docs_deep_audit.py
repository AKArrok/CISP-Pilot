"""docs_deep_audit 只读判定逻辑的四态单元测试。

用 temp 目录内自造的小文档覆盖判定规则，不用真实 docs/ 冒充。
四态：roadmap_backed / needs_manual_recheck / current_historical / undated。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from scripts import docs_deep_audit as dda

RECENT = "2026-11-29"
OLD = "2026-09-01"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _audit(root: Path) -> list[dict]:
    docs = root / "docs"
    records = dda.audit_docs(docs, loop_path=root / "EVALUATION_LOOP.md" if (root / "EVALUATION_LOOP.md").is_file() else None)
    assert records, "audit_docs 不应返回空清单"
    for rec in records:
        dda.validate_record(rec)
    return records


def _by_path(records: list[dict], name: str) -> dict:
    matches = [r for r in records if Path(r["path"]).name == name]
    assert len(matches) == 1, f"应恰好找到一份 {name}，实际 {len(matches)}"
    return matches[0]


def test_roadmap_backed_wins_when_referenced_by_loop_top(tmp_path, monkeypatch):
    """被 EVALUATION_LOOP.md 顶部引用 → roadmap_backed，即使无日期/无未定项。"""
    _write(
        tmp_path,
        "EVALUATION_LOOP.md",
        "## 总目标与本轮入口\n\n见[报告](docs/recent_live.md)。\n\n---\n\n历史区。见[旧](docs/old.md)。",
    )
    _write(tmp_path, "docs/recent_live.md", "# 实测报告\n\n全部通过，双审确认，已封存。")
    _write(tmp_path, "docs/old.md", "# 旧报告\n\n2026-08-01 已完成。")

    monkeypatch.chdir(tmp_path)
    records = _audit(tmp_path)
    recent = _by_path(records, "recent_live.md")
    old = _by_path(records, "old.md")

    assert recent["status_ref"] == "roadmap_backed"
    assert recent["roadmap_anchor"] == "总目标与本轮入口"
    # 只统计顶部小节内的引用；分隔线后的历史引用不算 roadmap_backed。
    assert old["status_ref"] != "roadmap_backed"
    assert old["roadmap_anchor"] == ""
    # roadmap_backed 也应同时带内容信号，供人工判断可信度。
    assert recent["has_open_terms"] is False
    assert recent["recent_dates"] == []


def test_needs_manual_recheck_when_recent_date_and_open_terms(tmp_path):
    """含近期日期且含未定项词 → needs_manual_recheck。"""
    _write(
        tmp_path,
        "docs/open_now.md",
        f"# 进行中\n\n{RECENT} 实测完成，但整体门槛未过，复测仍待批准，两道题阻塞。",
    )
    records = _audit(tmp_path)
    rec = _by_path(records, "open_now.md")
    assert rec["status_ref"] == "needs_manual_recheck"
    assert rec["dates"] == [RECENT]
    assert rec["recent_dates"] == [RECENT]
    assert rec["has_open_terms"] is True
    assert rec["has_conclusion_terms"] is True  # “完成”也命中结论词
    assert rec["frontmatter"] is False


def test_current_historical_when_recent_date_and_no_open_terms(tmp_path):
    """含近期日期但内容全是历史结论词、无未定项词 → current_historical。"""
    _write(
        tmp_path,
        "docs/sealed.md",
        f"# 封存记录\n\n{RECENT} 已验证通过，全部完成并封存，无待办。",
    )
    records = _audit(tmp_path)
    rec = _by_path(records, "sealed.md")
    assert rec["status_ref"] == "current_historical"
    assert rec["recent_dates"] == [RECENT]
    assert rec["has_open_terms"] is False
    assert rec["has_conclusion_terms"] is True


def test_undated_when_no_date_signals(tmp_path):
    """无任何日期信号 → undated（不管结论词）。"""
    _write(tmp_path, "docs/plain.md", "# 设计说明\n\n结论：自研轻量流水线。本门禁已通过。")
    records = _audit(tmp_path)
    rec = _by_path(records, "plain.md")
    assert rec["status_ref"] == "undated"
    assert rec["dates"] == []
    assert rec["recent_dates"] == []
    assert rec["has_conclusion_terms"] is True


def test_old_date_with_open_terms_falls_to_manual_recheck(tmp_path):
    """有日期但非近期、且含未定项 → 其余规则：needs_manual_recheck（宁可复核）。"""
    _write(
        tmp_path,
        "docs/stale_open.md",
        f"# 旧账\n\n{OLD} 记录：外部 holdout 仍为 blocked，执行未完成。",
    )
    records = _audit(tmp_path)
    rec = _by_path(records, "stale_open.md")
    assert rec["status_ref"] == "needs_manual_recheck"
    assert rec["recent_dates"] == []
    assert rec["has_open_terms"] is True


def test_scope_declaration_detected(tmp_path):
    """范围声明（只覆盖某历史阶段）应被提取并原样保存。"""
    _write(
        tmp_path,
        "docs/scoped.md",
        "# 隔离验收\n\n本记录对应2026-11-01本机工程验收，不是生产迁移、云部署或模型泛化结果。",
    )
    records = _audit(tmp_path)
    rec = _by_path(records, "scoped.md")
    assert rec["scope_claims"], "应至少提取到一条范围声明"
    assert any("本机工程验收" in s for s in rec["scope_claims"])


def test_frontmatter_and_head_date_extracted(tmp_path):
    """frontmatter 存在性、文首声明日期、日期小节标题均应提取。"""
    _write(
        tmp_path,
        "docs/fm.md",
        "---\nstatus: draft\n---\n\n# 有 frontmatter 的文档\n\n执行开始于2026-11-29，从中断现场接续。\n\n## 2026-11-29 小节\n\n待复测。",
    )
    records = _audit(tmp_path)
    rec = _by_path(records, "fm.md")
    assert rec["frontmatter"] is True
    assert rec["head_dates"] == ["2026-11-29"]
    assert rec["section_dates"] == ["2026-11-29"]
    assert rec["status_ref"] == "needs_manual_recheck"


def test_non_md_and_out_of_scope_dirs_ignored(tmp_path):
    """只审 docs/ 顶层 .md（rag-complex-experiment 若存在）；忽略非 md、engineering-delivery 只取 README。"""
    _write(tmp_path, "docs/01-a.md", "# a\n\n2026-08-01 完成。")
    _write(tmp_path, "docs/picture.png", "not markdown")
    _write(tmp_path, "docs/engineering-delivery/round-x/HISTORY.md", "# hist\n\n旧记录。")
    _write(tmp_path, "docs/engineering-delivery/round-x/README.md", "# README\n\n只报告不判历史。")
    _write(tmp_path, "docs/rag-complex-experiment/exp.md", "# exp\n\n2026-11-29 实验。")

    records = _audit(tmp_path)
    # 记录保存绝对路径；按 docs/ 后的相对短名断言，避免平台路径前缀差异。
    names = [Path(r["path"]).as_posix().split("/docs/", 1)[-1] for r in records]
    assert "01-a.md" in names
    assert "rag-complex-experiment/exp.md" in names
    assert "engineering-delivery/round-x/README.md" in names
    # HISTORY.md 在 engineering-delivery 内，不进入判定清单。
    assert all("HISTORY.md" not in n for n in names)
    # engineering-delivery README 仅报告，状态固定 reporting_only。
    readme_rec = _by_path(records, "README.md")
    assert readme_rec["status_ref"] == "reporting_only"


def test_readonly_no_modification(tmp_path):
    """审计前后被审文件字节不变（只读约束）。"""
    _write(tmp_path, "docs/x.md", "# x\n\n2026-11-29 待复测。")
    before = (tmp_path / "docs" / "x.md").read_bytes()
    _audit(tmp_path)
    after = (tmp_path / "docs" / "x.md").read_bytes()
    assert before == after


def test_record_fields_and_sha256(tmp_path):
    """记录字段齐全：路径、SHA256、字节数与真实文件一致。"""
    import hashlib

    p = _write(tmp_path, "docs/hashme.md", "# hash\n\n通过。")
    data = p.read_bytes()
    records = _audit(tmp_path)
    rec = _by_path(records, "hashme.md")
    assert rec["sha256"] == hashlib.sha256(data).hexdigest()
    assert rec["bytes"] == len(data)
    assert Path(rec["path"]).is_absolute()


def test_cli_writes_json_and_markdown(tmp_path, capsys):
    """main 入口输出 JSON 与 Markdown 到指定目录，不写任何被审文件。"""
    _write(tmp_path, "EVALUATION_LOOP.md", "# 路线图\n\n见[报告](docs/live.md)。")
    _write(tmp_path, "docs/live.md", f"# live\n\n{RECENT} 实测完成，门槛未过，复测待批。")
    _write(tmp_path, "docs/plain.md", "# plain\n\n无日期。")
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    code = dda.main(["--docs-root", str(tmp_path / "docs"), "--loop", str(tmp_path / "EVALUATION_LOOP.md"), "--out-dir", str(out_dir)])
    assert code == 0
    data = json.loads((out_dir / "audit_result.json").read_text(encoding="utf-8"))
    assert data["total"] >= 2
    statuses = {r["path"].rsplit("\\", 1)[-1].rsplit("/", 1)[-1]: r["status_ref"] for r in data["records"]}
    assert statuses["live.md"] == "roadmap_backed"
    assert statuses["plain.md"] == "undated"
    md = (out_dir / "audit_report.md").read_text(encoding="utf-8")
    assert "live.md" in md
    assert "roadmap_backed" in md


def test_main_defaults_to_repo_roots_and_runs_as_script(tmp_path, capsys):
    """以 repo 根参数运行时 main 能找到 docs 并退出 0（subprocess 冒烟，用临时仓库形态）。"""
    _write(tmp_path, "docs/only.md", "# only\n\n2026-11-29 完成。")
    code = dda.main(["--docs-root", str(tmp_path / "docs"), "--out-dir", str(tmp_path / "o2")])
    assert code == 0
    data = json.loads((tmp_path / "o2" / "audit_result.json").read_text(encoding="utf-8"))
    assert data["total"] == 1
    assert data["records"][0]["status_ref"] == "current_historical"

    # subprocess 冒烟：脚本可独立运行（python scripts/docs_deep_audit.py --help）。
    repo_root = Path(dda.__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, "-I", str(repo_root / "scripts" / "docs_deep_audit.py"), "--help"],
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    stdout = proc.stdout.decode("utf-8", errors="replace")
    assert "docs" in stdout.lower()
