"""EVALUATION_LOOP.md 顶部路线图与 continuation 账本的一致性只读审计。

只读工具：解析路线图顶部条目，核对每条引用的 engineering-delivery 文件是否存在，
并把行内数字与 cisp-coverage-20261128/continuation.json 的对应字段比对。
发现 missing_file 或 number_mismatch 时以非零退出码结束；行内没有可核对数字
或账本缺字段时标 unverifiable，不编造结论。

用法：
    python scripts/roadmap_consistency_audit.py [--repo-root PATH] [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

ROADMAP_HEADER_LINES = 118
"""路线图顶部待审计的最大行号（含）；其后的按日期记录是历史，不在本轮范围。"""

REF_SECTIONS = ("total-goals", "current-status", "legacy")
"""路线图条目所属的节标识。"""

TOPIC_RE = re.compile(r"^docs/engineering-delivery/cisp-coverage-20261128/")

RECEIPTS_RE = re.compile(r"(?P<n>\d+(?:\.\d+)?)\s*次\s*/\s*(?P<r>\d+(?:\.\d+)?)\s*回执")
ESTIMATE_CNY_RE = re.compile(r"估算(?:新增)?(?P<v>\d+(?:\.\d+)?)\s*元")
CUMULATIVE_CNY_RE = re.compile(r"累计(?:含旧预留)?(?P<v>\d+(?:\.\d+)?)\s*/\s*3\s*元")
NEXT_MAX_RE = re.compile(
    r"最多(?P<v>\d+(?:\.\d+)?)\s*次\s*[、，]\s*(?P<cny>\d+(?:\.\d+)?)\s*元"
)
NEXT_MAX_USD_RE = re.compile(
    r"最多(?P<v>\d+(?:\.\d+)?)\s*次\s*[、，]\s*(?P<usd>\d+(?:\.\d+)?)\s*美元"
)
REMAIN_OPEN_RE = re.compile(r"(?:剩|开放)\s*(?P<n>\d+)\s*(?:道|个|题)")
HOLDOUT_RE = re.compile(r"封存指定块\s*(?P<n>\d+)\s*/\s*10")
PERCENT_RE = re.compile(r"额度剩\s*(?P<n>\d+)\s*%")
N_OF_M_RE = re.compile(r"(?P<num>\d+(?:\.\d+)?)\s*/\s*(?P<den>\d+(?:\.\d+)?)")

# continuation.json 顶层键 → 路线图行识别信号（按行内出现的锚词匹配）。
TOPIC_ANCHORS: dict[str, str] = {
    "final_multiturn_live": "FINAL_REACCEPTANCE_MULTITURN_RESULTS.md",
    "final_original_20_live": "FINAL_REACCEPTANCE_ORIGINAL20_RESULTS.md",
    "projection_open_live": "PROJECTION_OPEN_RESULTS.md",
    "retrieval_pilot_live": "RETRIEVAL_PILOT_RESULTS.md",
    "coverage_bound_live": "COVERAGE_BOUND_RESULTS.md",
    "anchor_open_live": "ANCHOR_OPEN_RESULTS.md",
    "scope_open_live": "SCOPE_OPEN_RESULTS.md",
    "judgment_open_live": "JUDGMENT_OPEN_RESULTS.md",
    "original_open_live": "ORIGINAL_OPEN_RESULTS.md",
    "relation_bound_live": "RELATION_BOUND_RESULTS.md",
    "local_closeout": "LOCAL_CLOSEOUT.md",
    "relation_bound": "RELATION_BOUND.md",
    "relation_recheck": "RELATION_RECHECK_RESULTS.md",
    "final_acceptance": "FINAL_ACCEPTANCE_RESULTS.md",
    "a1_composition": "COMPOSITION_RESULTS.md",
    "a1_qualified_candidate": "QUALIFIED_RESULTS.md",
    "a1_recovered": "RECOVERED_RESULTS.md",
    "gate_probe": "GATE_PROBE_RESULTS.md",
    "followup": "FOLLOWUP_RESULTS.md",
    "real": "REAL_RESULTS.md",
}


class AuditOutcome(str, Enum):
    """单条路线图条目的审计结论。"""

    OK = "ok"
    MISSING_FILE = "missing_file"
    NUMBER_MISMATCH = "number_mismatch"
    UNVERIFIABLE = "unverifiable"


@dataclass
class NumberCheck:
    """一次行内数字与账本字段的核对。"""

    field: str
    roadmap: float
    continuation: float | None
    match: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "field": self.field,
            "roadmap": self.roadmap,
            "continuation": self.continuation,
            "match": self.match,
        }


def _num(value: float) -> float | int:
    """把 30.0 规整成 30，便于 JSON 阅读比较。"""
    if float(value).is_integer():
        return int(value)
    return value


def parse_entries(text: str) -> list[dict[str, object]]:
    """解析路线图顶部的条目行（含 markdown 链接的记录行）。"""
    entries: list[dict[str, object]] = []
    lines = text.splitlines()
    for index, raw in enumerate(lines[:ROADMAP_HEADER_LINES], start=1):
        line = raw.strip()
        if not line.startswith("- "):
            continue
        if "docs/engineering-delivery/" not in line:
            continue
        links = re.findall(r"\]\((docs/engineering-delivery/[^)#\s]+)\)", line)
        if not links:
            continue
        title_match = re.match(r"-\s*\*\*(?P<title>[^*]+)\*\*", line)
        title = title_match.group("title") if title_match else line[:40]
        section = "total-goals" if index < 118 else "legacy"
        entries.append(
            {
                "line": index,
                "section": section,
                "title": title,
                "text": line,
                "links": links,
            }
        )
    return entries


def _is_coverage_entry(entry: dict[str, object]) -> bool:
    """该条目是否属于 cisp-coverage-20261128 账本范围。"""
    return any(
        TOPIC_RE.match(str(link)) for link in entry["links"]  # type: ignore[union-attr]
    )


def _read_continuation(repo_root: Path) -> dict[str, object] | None:
    """读取 cisp-coverage-20261128 的 continuation.json；失败返回 None。"""
    path = (
        repo_root
        / "docs"
        / "engineering-delivery"
        / "cisp-coverage-20261128"
        / "continuation.json"
    )
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def _pick_topic(entry_text: str, links: list[str]) -> str | None:
    """按行内锚词（引用的报告文件名）挑出 continuation 顶层键。"""
    candidates = [
        key
        for key, anchor in TOPIC_ANCHORS.items()
        if any(anchor in link for link in links)
    ]
    if not candidates:
        return None
    # continuation.json 中后写入的键（如 xxx_live）优先；按声明逆序取第一个命中。
    order = list(TOPIC_ANCHORS)
    candidates.sort(key=order.index, reverse=True)
    return candidates[0]


def _float_or_none(data: object, field: str) -> float | None:
    if not isinstance(data, dict):
        return None
    value = data.get(field)
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _open_count(data: object, *fields: str) -> float | None:
    """统计账本中开放案例列表的长度；字段缺失返回 None。"""
    if not isinstance(data, dict):
        return None
    for field in fields:
        value = data.get(field)
        if isinstance(value, list):
            return float(len(value))
    return None


def extract_roadmap_numbers(text: str) -> dict[str, float]:
    """从路线图行内提取可核对数字。

    提取失败不在此报错：未出现的字段由核对阶段按 unverifiable 处理。
    """
    numbers: dict[str, float] = {}
    receipts = RECEIPTS_RE.search(text)
    if receipts:
        numbers["dispatched"] = float(receipts.group("n"))
        numbers["receipts"] = float(receipts.group("r"))
    estimate = ESTIMATE_CNY_RE.search(text)
    if estimate:
        numbers["estimate_cny"] = float(estimate.group("v"))
    next_max = NEXT_MAX_RE.search(text)
    if next_max:
        numbers["max_calls"] = float(next_max.group("v"))
        numbers["max_cny"] = float(next_max.group("cny"))
    next_max_usd = NEXT_MAX_USD_RE.search(text)
    if next_max_usd:
        numbers["max_calls"] = float(next_max_usd.group("v"))
        numbers["max_usd"] = float(next_max_usd.group("usd"))
    cumulative = CUMULATIVE_CNY_RE.search(text)
    if cumulative:
        numbers["cumulative_max_cny"] = float(cumulative.group("v"))
    percent = PERCENT_RE.search(text)
    if percent:
        numbers["five_hour_remaining_percent_at_pause"] = float(percent.group("n"))
    holdout = HOLDOUT_RE.search(text)
    if holdout:
        numbers["holdout_exact_hits"] = float(holdout.group("n"))
    open_match = REMAIN_OPEN_RE.search(text)
    if open_match:
        numbers["open"] = float(open_match.group("n"))
    return numbers


def audit_entry(
    entry: dict[str, object], continuation: dict[str, object] | None, repo_root: Path
) -> dict[str, object]:
    """审计单条路线图条目，返回机器可读的差异记录。"""
    links = entry["links"]  # type: ignore[assignment]
    repo_files = [link for link in links]
    repo_root = repo_root.resolve()
    finding: dict[str, object] = {
        "line": entry["line"],
        "section": entry["section"],
        "title": entry["title"],
        "text": entry["text"],
        "refs": links,
    }
    missing = [link for link in repo_files if not (repo_root / link).exists()]
    finding["missing_files"] = missing
    checks: list[dict[str, object]] = []
    if not _is_coverage_entry(entry):
        # 非 coverage 账本条目：只核对文件存在性。
        if missing:
            finding["outcome"] = AuditOutcome.MISSING_FILE.value
            return finding
        finding["outcome"] = AuditOutcome.OK.value
        finding["number_checks"] = checks
        return finding

    topic = _pick_topic(str(entry["text"]), list(links))
    data = continuation.get(topic, {}) if isinstance(continuation, dict) and topic else None
    if continuation is None or topic is None or not isinstance(data, dict):
        if missing:
            finding["outcome"] = AuditOutcome.MISSING_FILE.value
            return finding
        finding["outcome"] = AuditOutcome.UNVERIFIABLE.value
        finding["reason"] = "continuation.json 缺失、损坏或没有匹配的顶层键"
        finding["number_checks"] = checks
        return finding

    roadmap_numbers = extract_roadmap_numbers(str(entry["text"]))
    if not roadmap_numbers:
        if missing:
            finding["outcome"] = AuditOutcome.MISSING_FILE.value
            return finding
        finding["outcome"] = AuditOutcome.UNVERIFIABLE.value
        finding["reason"] = "行内没有可核对数字"
        finding["number_checks"] = checks
        return finding

    mismatches = 0
    for field, roadmap_value in roadmap_numbers.items():
        ledger_value: float | None
        if field == "open":
            ledger_value = _open_count(data, "open", "local_open", "quality_open", "open_local")
        else:
            ledger_value = _float_or_none(data, field)
        if ledger_value is None:
            checks.append(
                {
                    "field": field,
                    "roadmap": _num(roadmap_value),
                    "continuation": None,
                    "match": False,
                    "note": "账本无该字段，无法核对",
                }
            )
            continue
        match = abs(ledger_value - roadmap_value) <= max(1e-9, abs(ledger_value) * 1e-6)
        if not match:
            mismatches += 1
        checks.append(
            {
                "field": field,
                "roadmap": _num(roadmap_value),
                "continuation": _num(ledger_value),
                "match": match,
            }
        )
    finding["topic"] = topic
    finding["number_checks"] = checks
    if missing:
        finding["outcome"] = AuditOutcome.MISSING_FILE.value
        return finding
    if mismatches:
        finding["outcome"] = AuditOutcome.NUMBER_MISMATCH.value
        return finding
    finding["outcome"] = AuditOutcome.OK.value
    return finding


def audit_roadmap(roadmap_path: Path, repo_root: Path) -> list[dict[str, object]]:
    """对整个路线图顶部做审计，返回差异清单（含 ok 条目）。"""
    text = roadmap_path.read_text(encoding="utf-8")
    entries = parse_entries(text)
    continuation = _read_continuation(repo_root)
    findings = []
    for entry in entries:
        findings.append(audit_entry(entry, continuation, repo_root))
    return findings


def summarize(findings: list[dict[str, object]]) -> dict[str, int]:
    summary = {outcome.value: 0 for outcome in AuditOutcome}
    for finding in findings:
        summary[finding["outcome"]] += 1  # type: ignore[index]
    return summary


def build_report(findings: list[dict[str, object]]) -> dict[str, object]:
    summary = summarize(findings)
    return {
        "roadmap": "EVALUATION_LOOP.md",
        "continuation": "docs/engineering-delivery/cisp-coverage-20261128/continuation.json",
        "summary": summary,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        default=".",
        help="仓库根目录（默认当前目录）",
    )
    parser.add_argument(
        "--roadmap",
        default="EVALUATION_LOOP.md",
        help="路线图文件相对仓库根目录的路径",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="输出 JSON 差异清单（默认人类可读摘要）",
    )
    parser.add_argument(
        "--only-issues",
        action="store_true",
        help="JSON 输出只包含非 ok 条目",
    )
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root)
    roadmap_path = repo_root / args.roadmap
    if not roadmap_path.exists():
        print(f"roadmap not found: {roadmap_path}", file=sys.stderr)
        return 2
    findings = audit_roadmap(roadmap_path, repo_root)
    report = build_report(findings)

    if args.json:
        if args.only_issues:
            report["findings"] = [f for f in findings if f["outcome"] != AuditOutcome.OK.value]
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        summary = report["summary"]
        print(
            "roadmap entries: {total} | ok: {ok} | missing_file: {mf} | "
            "number_mismatch: {nm} | unverifiable: {uv}".format(
                total=len(findings),
                ok=summary["ok"],
                mf=summary["missing_file"],
                nm=summary["number_mismatch"],
                uv=summary["unverifiable"],
            )
        )
        for finding in findings:
            if finding["outcome"] == AuditOutcome.OK.value:
                continue
            print(
                "line {line} [{outcome}] {title}".format(
                    line=finding["line"], outcome=finding["outcome"], title=finding["title"]
                )
            )
            for check in finding.get("number_checks", []):
                if not check["match"]:
                    print(
                        "    {field}: roadmap={roadmap} continuation={continuation}".format(**check)
                    )
            for missing_file in finding.get("missing_files", []):
                print(f"    missing: {missing_file}")

    summary = report["summary"]
    if summary["missing_file"] or summary["number_mismatch"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
