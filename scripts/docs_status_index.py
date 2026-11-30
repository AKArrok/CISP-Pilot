"""Read-only status index for docs/*.md documents.

只读扫描 docs/ 下全部 Markdown 文档，为每份文档建立机器可读的状态标签：
current（当前可作开发依据）、needs-recheck（过时需复核）、historical（仅历史
记录，不能当现状）；没有依据的一律诚实标 unknown，禁止凭感觉猜测。

状态来源仅两种，优先级 frontmatter > 种子配置：
1. 文档自身 YAML frontmatter 声明：`status: current|needs-recheck|historical`
   及可选 `status_justification: ...`；
2. `scripts/docs_status_seeds.json` 种子配置，只允许少数由 AGENTS.md /
   EVALUATION_LOOP.md 明确背书的入口文档，且逐条写明依据。

本脚本不修改任何被扫描文档；`--check` 与已存索引比对，报告哈希变化的文档
（其状态标签可能已过期），有漂移时以退出码 2 结束。
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STATUSES = ("current", "needs-recheck", "historical", "unknown")
SCHEMA = "docs-status-index/1"
FRONTMATTER_STATUSES = ("current", "needs-recheck", "historical")


def parse_frontmatter_status(text: str) -> dict | None:
    """解析文档开头的 YAML frontmatter 中的状态声明。

    返回 ``{"status", "raw", "justification"}``；无 frontmatter 块时返回
    ``None``。``raw`` 保留原始声明值：非法值（不在约定内）不采信，status
    记为 ``None``，由调用方按无声明处理并保留证据。
    """
    if not text.startswith("---"):
        return None
    lines = text.splitlines()
    # 第一行是 "---"，在后续行中找闭合的 "---"。
    end = next((i for i, line in enumerate(lines[1:], start=1)
                if line.strip() == "---"), None)
    if end is None:
        return None
    block = lines[1:end]
    status_raw = None
    justification = None
    for line in block:
        if line.startswith("status:"):
            status_raw = line[len("status:"):].strip()
        elif line.startswith("status_justification:"):
            justification = line[len("status_justification:"):].strip()
    return {
        "status": status_raw if status_raw in FRONTMATTER_STATUSES else None,
        "raw": status_raw,
        "justification": justification,
    }


def load_seeds(path: Path) -> dict:
    """加载种子配置；状态非法或依据为空即拒绝，避免无依据标签混入索引。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    statuses = data.get("statuses")
    if not isinstance(statuses, dict):
        raise ValueError(f"种子配置缺少 statuses 对象：{path}")
    seeds = {}
    for key, seed in statuses.items():
        if not isinstance(key, str) or not key:
            raise ValueError(f"种子路径必须是相对路径字符串：{key!r}")
        seed = seed or {}
        status = seed.get("status")
        if status not in FRONTMATTER_STATUSES:
            raise ValueError(f"种子状态必须是 {FRONTMATTER_STATUSES}：{key} -> {status!r}")
        justification = (seed.get("justification") or "").strip()
        if not justification:
            raise ValueError(f"种子依据必须非空并写明出处：{key}")
        normalized = key.replace("\\", "/")
        seeds[normalized] = {"status": status, "justification": justification}
    return seeds


def _entry(path: Path, rel: str, frontmatter: dict | None, seed: dict | None) -> dict:
    data = path.read_bytes()
    if frontmatter is not None and frontmatter["status"] is not None:
        # frontmatter 自声明优先；种子不覆盖文档自身的显式声明，
        # 但记录被覆盖的种子，便于人工复核冲突。
        justification = frontmatter["justification"] or ""
        if seed is not None:
            justification = (
                f"{justification}；覆盖种子 {seed['status']}（{seed['justification']}）"
                if justification else
                f"覆盖种子 {seed['status']}（{seed['justification']}）"
            )
        return {
            "path": rel,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "status": frontmatter["status"],
            "status_source": "frontmatter",
            "frontmatter_status": frontmatter["status"],
            "justification": justification,
        }
    if seed is not None:
        justification = seed["justification"]
        if frontmatter is not None and frontmatter["raw"] is not None:
            justification = (
                f"frontmatter 声明了非法状态 {frontmatter['raw']!r}，"
                f"不采信；种子依据：{justification}"
            )
        return {
            "path": rel,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "status": seed["status"],
            "status_source": "seed",
            "frontmatter_status": frontmatter["status"] if frontmatter else None,
            "justification": justification,
        }
    # 没有任何可采信的依据：诚实标 unknown，不猜测。
    justification = "无 frontmatter 状态声明且无种子依据，状态 unknown，需人工核对"
    if frontmatter is not None and frontmatter["raw"] is not None:
        justification = (
            f"frontmatter 声明了非法状态 {frontmatter['raw']!r}，不采信；"
            "无种子依据，状态 unknown，需人工核对"
        )
    return {
        "path": rel,
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "status": "unknown",
        "status_source": "none",
        "frontmatter_status": frontmatter["status"] if frontmatter else None,
        "justification": justification,
    }


def _common_parent(left: Path, right: Path) -> Path:
    """取两个绝对路径的最深公共父目录。"""
    parts = [pair[0] for pair in zip(left.parts, right.parts, strict=False)
             if pair[0] == pair[1]]
    if not parts:
        raise ValueError(f"根目录没有公共父目录：{left} 与 {right}")
    return Path(*parts)


def scan_docs(roots, base_dir: Path, seeds: dict | None = None) -> list[dict]:
    """只读扫描各 root 下全部 *.md（含子目录），返回按路径排序的条目列表。

    相对路径基准（base）按以下规则取：入口文档根（如仓库根）与其余根的
    最深公共父目录；没有入口文档根时取所有根的最深公共父目录，但对名为
    docs 的根取其父目录，保证路径保留 docs/ 前缀（与种子配置键一致）。
    base_dir 仅在 roots 中不含 docs/ 目录时用于补默认 docs 根。
    """
    seeds = seeds or {}
    roots = [Path(root) for root in roots]
    if not any(root.name == "docs" for root in roots):
        roots.insert(0, base_dir / "docs")
    resolved = [root.resolve() for root in roots]
    entry_roots = [root for root in resolved if root.name != "docs"]
    scan_roots = [root for root in resolved if root.name == "docs"]
    if entry_roots:
        base = entry_roots[0]
        for root in entry_roots[1:]:
            base = _common_parent(base, root)
        for root in scan_roots:
            if not root.is_relative_to(base):
                base = _common_parent(base, root.parent)
    else:
        bases = [root.parent for root in scan_roots]
        base = bases[0]
        for other in bases[1:]:
            base = _common_parent(base, other)
    entries = []
    seen = set()
    for root in resolved:
        for path in sorted(root.rglob("*.md")):
            rel = path.resolve().relative_to(base).as_posix()
            if rel in seen:
                continue
            seen.add(rel)
            frontmatter = parse_frontmatter_status(
                path.read_text(encoding="utf-8"))
            entries.append(_entry(path, rel, frontmatter, seeds.get(rel)))
    return sorted(entries, key=lambda item: item["path"])


def build_report(entries, roots, seeds: dict | None = None) -> dict:
    """构建完整索引报告：条目 + 汇总 + 未命中种子清单。"""
    seeds = seeds or {}
    by_status = {status: 0 for status in STATUSES}
    for item in entries:
        by_status[item["status"]] += 1
    matched = {item["path"] for item in entries}
    unmatched = sorted(key for key in seeds if key not in matched)
    return {
        "schema": SCHEMA,
        "summary": {
            "total": len(entries),
            "by_status": by_status,
            "unmatched_seeds": unmatched,
        },
        "entries": entries,
    }


def compare_with_baseline(entries, baseline: dict) -> dict:
    """与已存索引比对：哈希变化 = 标签可能过期；报告新增/删除/变化。

    有标签文档发生哈希变化时 ``label_stale_risk`` 为真，提示该标签需复核。
    被比对的必须是本扫描器产出的索引，否则拒绝。
    """
    if not isinstance(baseline, dict) or baseline.get("schema") != SCHEMA \
            or not baseline.get("entries"):
        raise ValueError("基线必须是 docs_status_index 产出的非空索引")
    old = {item["path"]: item for item in baseline["entries"]}
    new = {item["path"]: item for item in entries}
    changed, added, removed, stale = [], [], [], 0
    for rel in sorted(set(old) & set(new)):
        if old[rel]["sha256"] != new[rel]["sha256"]:
            stale_risk = new[rel]["status"] in FRONTMATTER_STATUSES
            changed.append({
                "path": rel,
                "label_stale_risk": stale_risk,
                "old_sha256": old[rel]["sha256"],
                "new_sha256": new[rel]["sha256"],
                "status": new[rel]["status"],
            })
            stale += 1 if stale_risk else 0
    added = [{"path": rel} for rel in sorted(set(new) - set(old))]
    removed = [{"path": rel} for rel in sorted(set(old) - set(new))]
    return {
        "schema": SCHEMA,
        "clean": not (changed or added or removed),
        "summary": {"changed": len(changed), "added": len(added),
                    "removed": len(removed),
                    "label_stale_candidates": stale},
        "changed": changed,
        "added": added,
        "removed": removed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", type=Path,
                        help="扫描根目录，可多次；默认 <repo>/docs")
    parser.add_argument("--seeds", type=Path,
                        default=ROOT / "scripts/docs_status_seeds.json")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出到 stdout")
    parser.add_argument("--output", type=Path, help="把索引写入指定文件")
    parser.add_argument("--check", type=Path, metavar="BASELINE",
                        help="与已存索引比对；有漂移时退出码 2")
    args = parser.parse_args()

    if args.check is not None and not args.check.exists():
        raise SystemExit(f"基线索引不存在：{args.check}")
    seeds = load_seeds(args.seeds)
    entries = scan_docs(args.root or [], ROOT, seeds=seeds)
    if args.check is not None:
        baseline = json.loads(args.check.read_text(encoding="utf-8"))
        report = compare_with_baseline(entries, baseline)
    else:
        report = build_report(entries, args.root or [], seeds=seeds)
    payload = json.dumps(report, ensure_ascii=False, indent=2)

    if args.output is not None:
        args.output.write_text(payload + "\n", encoding="utf-8")
    elif args.json:
        print(payload)
    elif args.check is not None:
        # --check 报告与扫描报告结构不同：打印人类可读的漂移对照。
        print(f"docs 状态索引比对（schema {SCHEMA}）")
        for key, value in report["summary"].items():
            print(f"{key}: {value}")
        if report["clean"]:
            print("clean: true（与基线一致，无漂移）")
        for item in report.get("changed", []):
            mark = " 标签可能已过期" if item["label_stale_risk"] else ""
            print(f"changed: {item['path']}{mark}")
        for item in report.get("added", []):
            print(f"added: {item['path']}")
        for item in report.get("removed", []):
            print(f"removed: {item['path']}")
    else:
        by_status = report["summary"].get("by_status", {})
        print(f"docs 状态索引（schema {SCHEMA}）")
        print(f"总计 {report['summary'].get('total', len(entries))} 份："
              + "，".join(f"{k}={by_status[k]}" for k in STATUSES
                          if by_status.get(k)))
        for key, value in report["summary"].items():
            if key == "by_status":
                continue
            print(f"{key}: {value}")
        for item in report.get("changed", []):
            mark = " 标签可能已过期" if item["label_stale_risk"] else ""
            print(f"changed: {item['path']}{mark}")
        for item in report.get("added", []):
            print(f"added: {item['path']}")
        for item in report.get("removed", []):
            print(f"removed: {item['path']}")

    if args.check is not None and not report["clean"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
