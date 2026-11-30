"""Read-only completeness check for AGENTS.md-mandated delivery record sections.

Checks that a delivery round's main report contains every required section from
AGENTS.md (problem/goal, tuning hypothesis, frozen inputs and hashes, baseline,
actions, commands and evidence, results, failure attribution, limits, cost,
next steps, stop reason). Matching is keyword-based and tolerant of case and
Chinese/English punctuation variants. The tool never modifies the checked
record: historical directories keep their gaps, they are only reported.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REQUIRED_SECTIONS = (
    ("问题与目标", ("问题与目标", "problem")),
    ("调优方向及假设", ("调优方向", "假设", "hypothesis")),
    ("输入与源码版本及哈希", ("输入", "哈希", "sha256", "hash")),
    ("基线", ("基线", "baseline")),
    ("实际动作", ("实际动作", "action")),
    ("命令与原始证据", ("命令", "证据", "evidence")),
    ("结果", ("结果", "result")),
    ("失败归因", ("失败归因", "归因", "failure")),
    ("局限", ("局限", "limitation", "limit")),
    ("费用", ("费用", "cost")),
    ("下一步", ("下一步", "next")),
    ("停止原因", ("停止原因", "stop")),
)


def _normalize(text: str) -> str:
    """Lowercase, unify full-width colon and slash variants so matching is punctuation-tolerant."""
    lowered = text.lower()
    for src, dst in (("：", ":"), ("／", "/"), ("（", "("), ("）", ")")):
        lowered = lowered.replace(src, dst)
    return lowered


def _section_keyword_hit(heading: str, keywords: tuple[str, ...]) -> bool:
    normalized = _normalize(heading)
    return any(keyword.lower() in normalized for keyword in keywords)


def missing_sections(text: str) -> list[str]:
    """Return names of required sections that have no matching markdown heading."""
    headings = re.findall(r"^\s*#{1,6}\s+(.+?)\s*$", text, re.MULTILINE)
    found = set()
    for heading in headings:
        for name, keywords in REQUIRED_SECTIONS:
            if name not in found and _section_keyword_hit(heading, keywords):
                found.add(name)
    return [name for name, _ in REQUIRED_SECTIONS if name not in found]


def validate_directory(record_dir: Path, report_file: str = "README.md") -> dict:
    main_report = record_dir / report_file
    if not main_report.is_file():
        return {"directory": str(record_dir), "file": report_file, "missing": list(
            name for name, _ in REQUIRED_SECTIONS), "error": "main report file not found"}
    missing = missing_sections(main_report.read_text(encoding="utf-8"))
    return {"directory": str(record_dir), "file": report_file, "missing": missing}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delivery_dir", type=Path, help="docs/engineering-delivery/<本轮目录>")
    parser.add_argument("--report", type=Path, help="write the JSON gap report to this path")
    parser.add_argument("--file", default="README.md",
                        help="main report file name inside the directory (default: README.md)")
    args = parser.parse_args()
    if args.report is not None and args.report.resolve() == (args.delivery_dir / args.file).resolve():
        parser.error("--report output must not overwrite the record being checked")
    result = validate_directory(args.delivery_dir, args.file)
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    if result["missing"]:
        print(f"missing {len(result['missing'])} required section(s): "
              + ", ".join(result["missing"]), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
