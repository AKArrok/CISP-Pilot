"""engineering-delivery 目录级只读结构盘点。

扫描 docs/engineering-delivery 下每个一级子目录，盘点：
- 文件数、README/continuation(.json/.md)/费用账本是否齐全；
- 结果/证据文件清单（结果类 .md/.json 之外的文件作为补充证据列出并附 SHA256）；
- git 跟踪状态（git ls-files 对比，未跟踪文件只标注、不判罪）。

输出 JSON 全量清单（inventory_result.json）与 Markdown 汇总表
（inventory_result.md）。本脚本只读：不写入、不移动、不删除任何现有
交付目录内容；盘点半径只到一级子目录，不递归子目录里的嵌套结构。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

LEDGER_HINTS = ("ledger", "budget", "费用", "账本")
CONTINUATION_NAMES = ("continuation.json", "continuation.md")
RESULT_MARKS = ("RESULT", "RESULTS", "结果")


def _detect_from_names(names: list[str], *, hints: tuple[str, ...], exact: tuple[str, ...] = ()) -> bool:
    for name in names:
        lowered = name.lower()
        if lowered in exact:
            return True
        if any(hint in lowered for hint in hints):
            return True
    return False


def _git_tracked_files(root: Path) -> set[str]:
    """返回 root 下 git 已跟踪的相对路径集合；非仓库时返回空集并记为无 git。"""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--", "."],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return set()
    if out.returncode != 0:
        return set()
    return {line.strip() for line in out.stdout.splitlines() if line.strip()}


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_directory(directory: Path, tracked: set[str]) -> dict:
    """盘点单个一级子目录，返回一条机器可读清单记录。"""
    names = sorted(p.name for p in directory.iterdir() if p.is_file())
    files = sorted(p for p in directory.iterdir() if p.is_file())
    lowered = [n.lower() for n in names]

    readme = "readme.md" in lowered
    continuation = any(n in lowered for n in CONTINUATION_NAMES)
    ledger = _detect_from_names(lowered, hints=LEDGER_HINTS)
    has_result_evidence = any(any(mark in n.upper() for mark in RESULT_MARKS) for n in names)

    tracked_set = {name for name in names if f"{directory.name}/{name}" in tracked}
    untracked = [name for name in names if name not in tracked_set]

    extra_evidence = []
    for path in files:
        if path.suffix.lower() in {".md", ".json"}:
            continue
        extra_evidence.append(
            {"file": path.name, "sha256": _sha256_of(path), "tracked": path.name in tracked_set}
        )

    return {
        "name": directory.name,
        "file_count": len(names),
        "readme": readme,
        "continuation": continuation,
        "ledger": ledger,
        "has_result_evidence": has_result_evidence,
        "files": names,
        "result_files": [n for n in names if any(mark in n.upper() for mark in RESULT_MARKS)],
        "untracked_files": untracked,
        "extra_evidence_files": extra_evidence,
    }


def scan_delivery_root(root: Path) -> list[dict]:
    """扫描盘点根目录的一级子目录，返回按目录名排序的清单。"""
    if not root.is_dir():
        raise SystemExit(f"盘点根目录不存在：{root}")
    tracked = _git_tracked_files(root)
    entries = []
    for directory in sorted(root.iterdir()):
        if not directory.is_dir():
            continue
        entries.append(scan_directory(directory, tracked))
    return entries


def _mark(flag: bool, present_text: str, missing_text: str) -> str:
    return present_text if flag else missing_text


def _note(entry: dict) -> str:
    notes = []
    if not (entry["readme"] and entry["continuation"] and entry["ledger"]):
        notes.append("缺口")
    if entry["untracked_files"]:
        notes.append(f"未跟踪 {len(entry['untracked_files'])} 个文件（仅标注）")
    if not entry["has_result_evidence"]:
        notes.append("未见结果/证据文件")
    return "；".join(notes) if notes else "—"


def build_markdown_summary(entries: list[dict]) -> str:
    """把清单渲染成 Markdown 汇总表：按目录列三件套、文件数与备注。"""
    complete = sum(1 for e in entries if e["readme"] and e["continuation"] and e["ledger"])
    no_continuation = sum(1 for e in entries if not e["continuation"])
    no_ledger = sum(1 for e in entries if not e["ledger"])
    no_readme = sum(1 for e in entries if not e["readme"])
    lines = [
        "# delivery 目录全量结构盘点",
        "",
        f"- 目录总数：{len(entries)}",
        f"- 三件套（README/continuation/ledger）齐全：{complete}",
        f"- 缺 README：{no_readme}；缺 continuation：{no_continuation}；缺账本：{no_ledger}",
        "",
        "| 目录 | 文件数 | README | continuation | ledger | 备注 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for entry in entries:
        lines.append(
            "| {name} | {count} | {readme} | {cont} | {ledger} | {note} |".format(
                name=entry["name"],
                count=entry["file_count"],
                readme=_mark(entry["readme"], "有", "缺"),
                cont=_mark(entry["continuation"], "有", "缺"),
                ledger=_mark(entry["ledger"], "有", "缺"),
                note=_note(entry),
            )
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="engineering-delivery 目录级只读结构盘点")
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parents[1] / "docs" / "engineering-delivery"),
        help="盘点根目录（默认：仓库内 docs/engineering-delivery）",
    )
    parser.add_argument("--out", default=None, help="输出目录（默认只打印汇总）")
    args = parser.parse_args(argv)

    root = Path(args.root)
    entries = scan_delivery_root(root)
    summary = build_markdown_summary(entries)

    complete = sum(1 for e in entries if e["readme"] and e["continuation"] and e["ledger"])
    print(f"delivery-inventory：目录总数 {len(entries)}，三件套齐全 {complete}")
    print(summary)

    if args.out:
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "root": str(root),
            "directory_count": len(entries),
            "complete_count": complete,
            "missing": {
                "readme": [e["name"] for e in entries if not e["readme"]],
                "continuation": [e["name"] for e in entries if not e["continuation"]],
                "ledger": [e["name"] for e in entries if not e["ledger"]],
                "result_evidence": [e["name"] for e in entries if not e["has_result_evidence"]],
            },
            "directories": entries,
        }
        (out_dir / "inventory_result.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (out_dir / "inventory_result.md").write_text(summary, encoding="utf-8")
        print(f"已写出 {out_dir / 'inventory_result.json'} 与 inventory_result.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
