"""只读深度审计 docs/ 顶层文档的新鲜度与可信度信号。

对每份文档提取路径、SHA256、字节数、日期信号（正文日期/文首声明日期/日期小节）、
内容信号（frontmatter、结论词、未定项词、EVALUATION_LOOP.md 顶部引用）、范围声明，
并给出保守可解释的四态判定：

- roadmap_backed：被 EVALUATION_LOOP.md 顶部（第一个 ``---`` 分隔线之前）引用；
- needs_manual_recheck：含近期日期（>= --recent-cutoff，默认 2026-11-28）且含未定项词，
  或有日期但无法确证仍有效（宁可多归入复核，不猜）；
- current_historical：含近期日期但内容全部是结论词、无未定项词；
- undated：无任何日期信号。

engineering-delivery 子目录的 README 仅报告（reporting_only），不参与历史判定。
本脚本只读：不修改、不移动、不删除任何被审计文件。

用法::

    python scripts/docs_deep_audit.py \\
        --docs-root docs --loop EVALUATION_LOOP.md \\
        --out-dir docs/engineering-delivery/docs-deep-audit-20261130
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

# 结论词：文档自称已验证/通过/完成类结论。匹配时排除前置“未”（如“未通过”）。
CONCLUSION_TERMS = (
    "已验证",
    "通过",
    "完成",
    "已确认",
    "封存",
    "已执行",
    "成功",
)
# 未定项词：尚未定论、待办、阻塞、失败类未定状态。
OPEN_TERMS = (
    "未验证",
    "未完成",
    "未通过",
    "待批",
    "待批准",
    "待授权",
    "待验证",
    "待复测",
    "待裁决",
    "待人工",
    "待执行",
    "待补",
    "待核",
    "待确认",
    "阻塞",
    "blocked",
    "失败",
    "仍开放",
    "仍待",
)
# 范围声明：文档显式声明只覆盖某历史阶段/某类验证。
SCOPE_PATTERNS = (
    "本记录对应",
    "本闭环",
    "本门禁",
    "本轮",
    "本节只",
    "不是生产",
    "不替代",
    "不能外推",
    "不证明",
    "仅覆盖",
    "只覆盖",
    "只报告",
)

# 不用 \b：中文也是 \w，\b 会漏掉紧贴汉字的日期（如“执行开始于2026-11-29”）。
DATE_RE = re.compile(r"(20\d{2})-(\d{2})-(\d{2})")
HEADING_DATE_RE = re.compile(r"^#{1,6}\s*(20\d{2}-\d{2}-\d{2})", re.MULTILINE)
FRONTMATTER_STATUS_RE = re.compile(r"^status:\s*(\S+)", re.MULTILINE)
SCOPE_SENTENCE_RE = re.compile(r"[^\n。；]{0,80}(?:%s)[^\n。；]{0,120}" % "|".join(SCOPE_PATTERNS))


def _term_patterns(terms: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile("(?<!未)" + re.escape(term)) for term in terms)


CONCLUSION_PATTERNS = _term_patterns(CONCLUSION_TERMS)
OPEN_PATTERNS = _term_patterns(OPEN_TERMS)

ROADMAP_BACKED = "roadmap_backed"
NEEDS_MANUAL_RECHECK = "needs_manual_recheck"
CURRENT_HISTORICAL = "current_historical"
UNDATED = "undated"
REPORTING_ONLY = "reporting_only"


def _to_date(token: str) -> date:
    year, month, day = (int(p) for p in token.split("-"))
    return date(year, month, day)


def _extract_dates(text: str) -> list[str]:
    """按出现顺序去重提取全部可解析为真实日期的 20xx-xx-xx 日期。"""
    seen: list[str] = []
    for match in DATE_RE.finditer(text):
        token = match.group(0)
        if token in seen:
            continue
        try:
            _to_date(token)
        except ValueError:
            continue  # 如 2026-99-99，不是日期信号
        seen.append(token)
    return seen


def _head_dates(text: str, limit_chars: int = 400) -> list[str]:
    """文首声明日期：正文开头一小段内出现的日期（文首通常是执行/声明日期）。"""
    return _extract_dates(text[:limit_chars])[:3]


def _frontmatter_present(text: str) -> bool:
    # 接受 CRLF（Windows 编辑器常见）与 LF 两种换行。
    return text.startswith("---\n") or text.startswith("---\r\n")


def _frontmatter_status(text: str) -> str:
    """若存在 frontmatter，提取其 status 字段值（A 代理的机器可读状态标签）。"""
    if not _frontmatter_present(text):
        return ""
    parts = re.split(r"\r?\n---", text, maxsplit=2)
    if len(parts) < 2:
        return ""
    match = FRONTMATTER_STATUS_RE.search(parts[0])
    return match.group(1) if match else ""


def _contains_any(text: str, patterns: tuple[re.Pattern[str], ...]) -> bool:
    return any(pattern.search(text) for pattern in patterns)


def _scope_claims(text: str) -> list[str]:
    return [m.group(0).strip() for m in SCOPE_SENTENCE_RE.finditer(text)][:8]


def _parse_recent_cutoff(raw: str) -> date:
    try:
        return _to_date(raw)
    except ValueError as exc:
        raise SystemExit(f"无效日期 --recent-cutoff {raw!r}，需要 YYYY-MM-DD") from exc


def classify(record: dict, recent_cutoff: date) -> dict:
    """按保守规则判定状态，返回带 status_ref 与判定理由的记录。"""
    if record["reporting_only"]:
        record["status_ref"] = REPORTING_ONLY
        record["reason"] = "engineering-delivery README 仅报告，不判历史可信度"
        return record

    if record["roadmap_anchor"]:
        record["status_ref"] = ROADMAP_BACKED
        suffix = "且含未定项词，需人工核对现状" if record["has_open_terms"] else "，未见未定项词"
        record["reason"] = f"被 EVALUATION_LOOP.md 顶部[{record['roadmap_anchor']}]引用{suffix}"
        return record

    has_dates = bool(record["dates"])
    has_recent = bool(record["recent_dates"])
    if not has_dates:
        record["status_ref"] = UNDATED
        record["reason"] = "无任何 20xx-xx-xx 日期信号"
        return record

    if has_recent and record["has_open_terms"]:
        record["status_ref"] = NEEDS_MANUAL_RECHECK
        record["reason"] = "含近期日期且含未定项词"
        return record

    if has_recent:
        record["status_ref"] = CURRENT_HISTORICAL
        record["reason"] = "含近期日期且未见未定项词（历史结论形态）"
        return record

    # 其余：有日期但非近期。宁可归入人工复核，不猜成历史。
    record["status_ref"] = NEEDS_MANUAL_RECHECK
    record["reason"] = (
        "日期均为非近期且含未定项词" if record["has_open_terms"] else "日期均为非近期，无法确证是否仍有效，宁可复核"
    )
    return record


def validate_record(record: dict) -> None:
    """检查记录字段齐全且类型稳定（测试与后续消费者依赖）。"""
    required = (
        "path",
        "sha256",
        "bytes",
        "dates",
        "head_dates",
        "section_dates",
        "recent_dates",
        "frontmatter",
        "frontmatter_status",
        "has_conclusion_terms",
        "has_open_terms",
        "roadmap_anchor",
        "scope_claims",
        "status_ref",
        "reason",
        "reporting_only",
    )
    missing = [key for key in required if key not in record]
    assert not missing, f"记录缺少字段: {missing}"
    assert Path(record["path"]).is_absolute(), "path 必须是绝对路径"
    assert isinstance(record["bytes"], int) and record["bytes"] >= 0
    assert re.fullmatch(r"[0-9a-f]{64}", record["sha256"]), "sha256 必须是 64 位十六进制"
    assert isinstance(record["frontmatter"], bool)
    assert isinstance(record["frontmatter_status"], str)
    assert isinstance(record["scope_claims"], list)
    assert record["status_ref"] in {
        ROADMAP_BACKED,
        NEEDS_MANUAL_RECHECK,
        CURRENT_HISTORICAL,
        UNDATED,
        REPORTING_ONLY,
    }


def _roadmap_section(loop_text: str) -> str:
    """取 EVALUATION_LOOP.md 顶部：第一个 ``---`` 分隔线之前的内容。"""
    sep = loop_text.find("\n---")
    return loop_text if sep == -1 else loop_text[:sep]


def _roadmap_refs(loop_text: str, repo_root: Path) -> dict[str, str]:
    """提取顶部小节引用的 docs 路径 → 顶部小节标题（第一个 ## 标题）。"""
    top = _roadmap_section(loop_text)
    anchor_match = re.search(r"^##\s+(.+)$", top, re.MULTILINE)
    anchor = anchor_match.group(1).strip() if anchor_match else "顶部"
    refs: dict[str, str] = {}
    for match in re.finditer(r"\]\((docs/[^)#\s]+\.md)\)", top):
        refs[(repo_root / match.group(1)).resolve().as_posix()] = anchor
    return refs


def collect_targets(docs_root: Path) -> list[tuple[Path, bool]]:
    """收集审计目标：docs 顶层 *.md + rag-complex-experiment/*.md（若存在）
    + engineering-delivery/*/README.md（仅报告）。返回 (路径, 仅报告) 元组列表。"""
    targets: list[tuple[Path, bool]] = []
    for path in sorted(docs_root.glob("*.md")):
        if path.is_file():
            targets.append((path, False))
    rag_dir = docs_root / "rag-complex-experiment"
    if rag_dir.is_dir():
        for path in sorted(rag_dir.glob("*.md")):
            if path.is_file():
                targets.append((path, False))
    ed_root = docs_root / "engineering-delivery"
    if ed_root.is_dir():
        for readme in sorted(ed_root.glob("*/README.md")):
            if readme.is_file():
                targets.append((readme, True))
    return targets


def audit_docs(
    docs_root: Path,
    loop_path: Path | None = None,
    recent_cutoff: date | None = None,
) -> list[dict]:
    """审计 docs_root 下目标文档，返回记录列表（只读，不写任何被审文件）。"""
    docs_root = docs_root.resolve()
    repo_root = docs_root.parent
    if recent_cutoff is None:
        recent_cutoff = date(2026, 11, 28)

    roadmap_refs: dict[str, str] = {}
    if loop_path is not None and Path(loop_path).is_file():
        loop_text = Path(loop_path).read_text(encoding="utf-8", errors="replace")
        roadmap_refs = _roadmap_refs(loop_text, repo_root)

    records: list[dict] = []
    for path, reporting_only in collect_targets(docs_root):
        data = path.read_bytes()
        text = data.decode("utf-8", errors="replace")
        dates = _extract_dates(text)
        recent = [d for d in dates if _to_date(d) >= recent_cutoff]
        record = {
            "path": str(path.resolve()),
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "dates": dates,
            "head_dates": _head_dates(text),
            "section_dates": HEADING_DATE_RE.findall(text),
            "recent_dates": recent,
            "frontmatter": _frontmatter_present(text),
            "frontmatter_status": _frontmatter_status(text),
            "has_conclusion_terms": _contains_any(text, CONCLUSION_PATTERNS),
            "has_open_terms": _contains_any(text, OPEN_PATTERNS),
            "roadmap_anchor": roadmap_refs.get(path.resolve().as_posix(), ""),
            "scope_claims": _scope_claims(text),
            "reporting_only": reporting_only,
        }
        records.append(classify(record, recent_cutoff))
    return records


def summarize(records: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for rec in records:
        counts[rec["status_ref"]] = counts.get(rec["status_ref"], 0) + 1
    return {
        "total": len(records),
        "counts": counts,
        "roadmap_backed_with_open_terms": sum(
            1 for r in records if r["status_ref"] == ROADMAP_BACKED and r["has_open_terms"]
        ),
        "roadmap_backed_without_open_terms": sum(
            1 for r in records if r["status_ref"] == ROADMAP_BACKED and not r["has_open_terms"]
        ),
        "undated_with_conclusions": sum(
            1 for r in records if r["status_ref"] == UNDATED and r["has_conclusion_terms"]
        ),
        "with_scope_claims": sum(1 for r in records if r["scope_claims"]),
    }


def _relative(record_path: str, docs_root: str) -> str:
    posix = Path(record_path).as_posix()
    root = docs_root.replace("\\", "/").rstrip("/") + "/"
    return posix.replace(root, "", 1) if posix.startswith(root) else posix


def render_markdown(result: dict) -> str:
    lines = [
        "# docs 深度审计报告（只读）",
        "",
        f"- 生成时间：{result['generated_at']}",
        f"- docs 根：{result['docs_root']}",
        f"- EVALUATION_LOOP：{result['loop_path'] or '（未提供或不存在）'}",
        f"- 近期日期阈值：{result['recent_cutoff']}（含）",
        "",
        "## 分类统计",
        "",
        "| 状态 | 数量 |",
        "|---|---|",
    ]
    for status, count in sorted(result["summary"]["counts"].items()):
        lines.append(f"| {status} | {count} |")
    summary = result["summary"]
    lines += [
        "",
        f"- roadmap_backed 且含未定项词：{summary['roadmap_backed_with_open_terms']}",
        f"- roadmap_backed 且无未定项词：{summary['roadmap_backed_without_open_terms']}",
        f"- undated 且含结论词：{summary['undated_with_conclusions']}",
        f"- 含范围声明的文档：{summary['with_scope_claims']}",
        "",
        "## 逐文档清单",
        "",
        "| 文档 | 状态 | 字节 | 近期日期 | 未定项 | 结论词 | 范围声明 | 判定理由 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for rec in result["records"]:
        rel = _relative(rec["path"], result["docs_root"])
        recent = ", ".join(rec["recent_dates"][:3]) or "-"
        lines.append(
            "| {rel} | {status} | {bytes} | {recent} | {open_flag} | {concl} | {scope} | {reason} |".format(
                rel=rel,
                status=rec["status_ref"],
                bytes=rec["bytes"],
                recent=recent,
                open_flag="是" if rec["has_open_terms"] else "否",
                concl="是" if rec["has_conclusion_terms"] else "否",
                scope="有" if rec["scope_claims"] else "-",
                reason=rec["reason"],
            )
        )
    return "\n".join(lines) + "\n"


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    repo_root = _default_repo_root()
    parser = argparse.ArgumentParser(
        description="只读审计 docs 顶层文档的日期、内容与可信度信号，输出 JSON 清单与 Markdown 报告。",
    )
    parser.add_argument("--docs-root", default=str(repo_root / "docs"), help="docs 目录（默认 <repo>/docs）")
    parser.add_argument("--loop", default=str(repo_root / "EVALUATION_LOOP.md"), help="EVALUATION_LOOP.md 路径")
    parser.add_argument(
        "--recent-cutoff",
        default="2026-11-28",
        help="近期日期阈值 YYYY-MM-DD（含），默认 2026-11-28",
    )
    parser.add_argument("--out-dir", required=True, help="输出目录（audit_result.json 与 audit_report.md）")
    args = parser.parse_args(argv)

    docs_root = Path(args.docs_root)
    if not docs_root.is_dir():
        print(f"docs 目录不存在: {docs_root}", file=sys.stderr)
        return 2
    loop_path = Path(args.loop)
    recent_cutoff = _parse_recent_cutoff(args.recent_cutoff)

    records = audit_docs(docs_root, loop_path if loop_path.is_file() else None, recent_cutoff)
    for rec in records:
        validate_record(rec)

    result = {
        "generated_at": date.today().isoformat(),
        "docs_root": str(docs_root.resolve()),
        "loop_path": str(loop_path.resolve()) if loop_path.exists() else "",
        "recent_cutoff": recent_cutoff.isoformat(),
        "summary": summarize(records),
        "total": len(records),
        "records": records,
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "audit_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "audit_report.md").write_text(render_markdown(result), encoding="utf-8")
    print(f"docs 深度审计完成: 共 {result['total']} 份，{json.dumps(result['summary']['counts'], ensure_ascii=False)}")
    print(f"JSON: {out_dir / 'audit_result.json'}")
    print(f"Markdown: {out_dir / 'audit_report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
