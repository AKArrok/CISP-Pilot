import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.docs_status_index import (
    build_report,
    compare_with_baseline,
    load_seeds,
    parse_frontmatter_status,
    scan_docs,
)


ROOT = Path(__file__).resolve().parents[1]


def write_doc(tree: Path, rel: str, content: str) -> Path:
    path = tree / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def snapshot_tree(tree: Path) -> dict:
    snapshot = {}
    for path in sorted(tree.rglob("*")):
        rel = path.relative_to(tree).as_posix()
        if path.is_file():
            data = path.read_bytes()
            stat = path.stat()
            snapshot[rel] = ("file", len(data), stat.st_mtime_ns,
                             hashlib.sha256(data).hexdigest())
        else:
            snapshot[rel] = ("dir",)
    return snapshot


def scan_report(roots, base_dir, seeds=None):
    entries = scan_docs(roots, base_dir, seeds=seeds)
    return build_report(entries, roots, seeds=seeds)


@pytest.fixture()
def docs_tree(tmp_path):
    write_doc(tmp_path, "docs/current.md",
              "---\nstatus: current\nstatus_justification: 本轮验收通过\n---\n\n正文\n")
    write_doc(tmp_path, "docs/plain.md", "# 无状态文档\n")
    write_doc(tmp_path, "docs/sub/nested.md", "---\ntitle: 示例\n---\n正文\n")
    write_doc(tmp_path, "AGENTS.md", "# 规则\n")
    return tmp_path


def test_parse_frontmatter_status_recognizes_only_declared_block():
    parsed = parse_frontmatter_status(
        "---\nstatus: historical\nstatus_justification: 旧记录\n---\n正文")
    assert parsed == {"status": "historical", "raw": "historical",
                      "justification": "旧记录"}
    assert parse_frontmatter_status("# 没有 frontmatter\n正文") is None
    assert parse_frontmatter_status("---\nstatus: current\n没有闭合标记") is None
    no_status = parse_frontmatter_status("---\ntitle: x\n---\n正文")
    assert no_status == {"status": None, "raw": None, "justification": None}
    invalid = parse_frontmatter_status("---\nstatus: bogus\n---\n正文")
    assert invalid == {"status": None, "raw": "bogus", "justification": None}


def test_frontmatter_status_and_justification_are_parsed(docs_tree):
    entries = scan_docs([docs_tree / "docs", docs_tree / "AGENTS.md"], docs_tree)
    entry = next(e for e in entries if e["path"] == "docs/current.md")
    assert entry["status"] == "current"
    assert entry["status_source"] == "frontmatter"
    assert entry["frontmatter_status"] == "current"
    assert "本轮验收通过" in entry["justification"]
    path = docs_tree / "docs/current.md"
    assert entry["bytes"] == path.stat().st_size
    assert entry["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_doc_without_status_is_honestly_unknown(docs_tree):
    entries = scan_docs([docs_tree / "docs"], docs_tree)
    by_path = {e["path"]: e for e in entries}
    plain = by_path["docs/plain.md"]
    assert plain["status"] == "unknown"
    assert plain["status_source"] == "none"
    assert plain["frontmatter_status"] is None
    assert "unknown" in plain["justification"]
    nested = by_path["docs/sub/nested.md"]
    assert nested["status"] == "unknown"
    assert nested["frontmatter_status"] is None


def test_seed_labels_doc_without_frontmatter(docs_tree):
    seeds = {"docs/plain.md": {"status": "needs-recheck",
                               "justification": "依据X：AGENTS.md《每轮必须先读》第3条"}}
    entries = scan_docs([docs_tree / "docs"], docs_tree, seeds=seeds)
    entry = next(e for e in entries if e["path"] == "docs/plain.md")
    assert entry["status"] == "needs-recheck"
    assert entry["status_source"] == "seed"
    assert entry["justification"] == "依据X：AGENTS.md《每轮必须先读》第3条"


def test_frontmatter_declaration_wins_over_seed(docs_tree):
    seeds = {"docs/current.md": {"status": "historical", "justification": "种子建议历史"}}
    entries = scan_docs([docs_tree / "docs"], docs_tree, seeds=seeds)
    entry = next(e for e in entries if e["path"] == "docs/current.md")
    assert entry["status"] == "current"
    assert entry["status_source"] == "frontmatter"
    assert "historical" in entry["justification"]


def test_invalid_frontmatter_status_is_rejected_not_guessed(docs_tree):
    write_doc(docs_tree, "docs/bogus.md", "---\nstatus: bogus\n---\n正文\n")
    entries = scan_docs([docs_tree / "docs"], docs_tree)
    entry = next(e for e in entries if e["path"] == "docs/bogus.md")
    assert entry["status"] == "unknown"
    assert entry["frontmatter_status"] is None
    assert "bogus" in entry["justification"]
    seeds = {"docs/bogus.md": {"status": "historical", "justification": "依据Y"}}
    entries = scan_docs([docs_tree / "docs"], docs_tree, seeds=seeds)
    entry = next(e for e in entries if e["path"] == "docs/bogus.md")
    assert entry["status"] == "historical"
    assert entry["status_source"] == "seed"


def test_scan_output_is_deterministic(docs_tree):
    seeds = {"docs/plain.md": {"status": "historical", "justification": "依据Z"},
             "docs/missing.md": {"status": "current", "justification": "未命中"}}
    runs = [json.dumps(scan_report([docs_tree / "docs"], docs_tree, seeds=seeds),
                       ensure_ascii=False, sort_keys=True) for _ in range(2)]
    assert runs[0] == runs[1]


def test_unmatched_seed_is_reported(docs_tree):
    seeds = {"docs/missing.md": {"status": "current", "justification": "目标不在扫描范围"}}
    report = scan_report([docs_tree / "docs"], docs_tree, seeds=seeds)
    assert report["summary"]["unmatched_seeds"] == ["docs/missing.md"]
    assert report["summary"]["by_status"]["unknown"] >= 1


def test_scan_never_writes_scanned_files(docs_tree):
    before = snapshot_tree(docs_tree)
    scan_docs([docs_tree / "docs", docs_tree / "AGENTS.md"], docs_tree)
    assert snapshot_tree(docs_tree) == before


def test_check_flags_hash_change_and_stale_label_risk(docs_tree):
    write_doc(docs_tree, "docs/labeled.md", "---\nstatus: current\n---\n正文\n")
    seeds = {"docs/labeled.md": {"status": "current", "justification": "入口"}}
    roots = [docs_tree / "docs"]
    baseline = scan_report(roots, docs_tree, seeds=seeds)
    write_doc(docs_tree, "docs/labeled.md", "---\nstatus: current\n---\n正文已改\n")
    write_doc(docs_tree, "docs/plain.md", "# 无状态文档（已修改）\n")
    drift = compare_with_baseline(scan_docs(roots, docs_tree, seeds=seeds), baseline)
    changed = {item["path"]: item for item in drift["changed"]}
    assert set(changed) == {"docs/labeled.md", "docs/plain.md"}
    assert changed["docs/labeled.md"]["label_stale_risk"] is True
    assert changed["docs/plain.md"]["label_stale_risk"] is False
    assert drift["summary"]["label_stale_candidates"] == 1
    assert drift["clean"] is False
    write_doc(docs_tree, "docs/new.md", "新文档\n")
    (docs_tree / "docs/sub/nested.md").unlink()
    drift = compare_with_baseline(scan_docs(roots, docs_tree, seeds=seeds), baseline)
    assert [item["path"] for item in drift["added"]] == ["docs/new.md"]
    assert [item["path"] for item in drift["removed"]] == ["docs/sub/nested.md"]


def test_check_clean_when_no_drift(docs_tree):
    roots = [docs_tree / "docs"]
    baseline = scan_report(roots, docs_tree)
    drift = compare_with_baseline(scan_docs(roots, docs_tree), baseline)
    assert drift["clean"] is True
    assert drift["changed"] == []
    assert drift["added"] == []
    assert drift["removed"] == []


def test_compare_with_baseline_rejects_index_without_docs():
    with pytest.raises(ValueError):
        compare_with_baseline([], {"schema": "docs-status-index/1"})


def test_load_seeds_rejects_invalid_status_or_empty_justification(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"statuses": {
        "a.md": {"status": "bogus", "justification": "x"}}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_seeds(bad)
    bad.write_text(json.dumps({"statuses": {
        "a.md": {"status": "current", "justification": " "}}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_seeds(bad)


def test_repo_seeds_only_cover_endorsed_entry_documents():
    seeds = load_seeds(ROOT / "scripts/docs_status_seeds.json")
    assert set(seeds) == {"AGENTS.md", "EVALUATION_LOOP.md",
                          "docs/56-四题拒答证据复查与追踪改进.md"}
    assert seeds["AGENTS.md"]["status"] == "current"
    assert seeds["EVALUATION_LOOP.md"]["status"] == "current"
    assert seeds["docs/56-四题拒答证据复查与追踪改进.md"]["status"] == "historical"
    for seed in seeds.values():
        assert seed["justification"].strip()


def test_cli_json_stdout_run_writes_nothing(docs_tree):
    seed_path = docs_tree / "seeds.json"
    seed_path.write_text(json.dumps({"statuses": {}}), encoding="utf-8")
    before = snapshot_tree(docs_tree)
    run = subprocess.run([sys.executable, "-m", "scripts.docs_status_index",
                          "--root", str(docs_tree / "docs"), "--seeds", str(seed_path),
                          "--json"], cwd=ROOT, capture_output=True, text=True,
                         check=False)
    assert run.returncode == 0
    report = json.loads(run.stdout)
    assert report["schema"] == "docs-status-index/1"
    assert report["summary"]["total"] == len(
        list((docs_tree / "docs").rglob("*.md")))
    assert snapshot_tree(docs_tree) == before


def test_cli_check_reports_drift_and_exits_nonzero(docs_tree):
    seed_path = docs_tree / "seeds.json"
    seed_path.write_text(json.dumps({"statuses": {}}), encoding="utf-8")
    baseline_path = docs_tree / "baseline.json"
    base_cmd = [sys.executable, "-m", "scripts.docs_status_index",
                "--root", str(docs_tree / "docs"), "--seeds", str(seed_path)]
    first = subprocess.run(base_cmd + ["--output", str(baseline_path)],
                           cwd=ROOT, capture_output=True, text=True, check=False)
    assert first.returncode == 0
    write_doc(docs_tree, "docs/plain.md", "# 改动后的正文\n")
    drift = subprocess.run(base_cmd + ["--check", str(baseline_path), "--json"],
                           cwd=ROOT, capture_output=True, text=True, check=False)
    assert drift.returncode == 2
    payload = json.loads(drift.stdout)
    assert payload["clean"] is False
    assert payload["summary"]["changed"] == 1
    assert payload["changed"][0]["path"] == "docs/plain.md"
    rebased = subprocess.run(base_cmd + ["--output", str(baseline_path)],
                             cwd=ROOT, capture_output=True, text=True, check=True)
    assert rebased.returncode == 0
    clean = subprocess.run(base_cmd + ["--check", str(baseline_path), "--json"],
                           cwd=ROOT, capture_output=True, text=True, check=False)
    assert clean.returncode == 0
    assert json.loads(clean.stdout)["clean"] is True


def test_cli_check_human_readable_output_does_not_crash(docs_tree):
    write_doc(docs_tree, "docs/labeled.md", "---\nstatus: current\n---\n正文\n")
    seed_path = docs_tree / "seeds.json"
    seed_path.write_text(json.dumps({"statuses": {
        "docs/labeled.md": {"status": "current", "justification": "入口"}}}),
        encoding="utf-8")
    baseline_path = docs_tree / "baseline.json"
    base_cmd = [sys.executable, "-m", "scripts.docs_status_index",
                "--root", str(docs_tree / "docs"), "--seeds", str(seed_path)]
    first = subprocess.run(base_cmd + ["--output", str(baseline_path)],
                           cwd=ROOT, capture_output=True, text=True, check=False)
    assert first.returncode == 0

    # 干净基线：人类可读输出必须正常退出 0，不崩溃。
    clean = subprocess.run(base_cmd + ["--check", str(baseline_path)],
                          cwd=ROOT, capture_output=True, text=True, check=False)
    assert clean.returncode == 0, clean.stderr
    assert "KeyError" not in clean.stderr
    assert "Traceback" not in clean.stderr
    assert "clean: true" in clean.stdout

    # 有漂移：人类可读输出必须打印差异报告并以退出码 2 结束，不崩溃。
    # labeled.md 有标签且被改写，须提示“标签可能已过期”；plain.md 无标签
    # 也被改写，计入 changed 但不带过期提示；新增文档计入 added。
    write_doc(docs_tree, "docs/plain.md", "# 改动后的正文\n")
    write_doc(docs_tree, "docs/labeled.md", "---\nstatus: current\n---\n正文已改\n")
    write_doc(docs_tree, "docs/new.md", "新文档\n")
    drift = subprocess.run(base_cmd + ["--check", str(baseline_path)],
                           cwd=ROOT, capture_output=True, text=True, check=False)
    assert drift.returncode == 2, drift.stderr
    assert "KeyError" not in drift.stderr
    assert "Traceback" not in drift.stderr
    assert "changed: 2" in drift.stdout
    assert "added: 1" in drift.stdout
    assert "changed: docs/plain.md\n" in drift.stdout
    assert "changed: docs/labeled.md 标签可能已过期" in drift.stdout
    assert "added: docs/new.md" in drift.stdout
    assert "label_stale_candidates: 1" in drift.stdout
