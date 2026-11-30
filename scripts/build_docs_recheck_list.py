# -*- coding: utf-8 -*-
"""生成 docs-recheck-20261130 复核清单 JSON。

判定与依据由复核代理 J 逐份阅读 docs/ 顶层 65 份 .md 后给出（见同目录 README）。
本脚本只负责把 verdicts.json 结构化数据与磁盘字节数/SHA256 合并，
写入 docs_recheck_list.json；不修改任何现有文档。

运行：python -B scripts/build_docs_recheck_list.py <verdicts.json> <output.json> [docs_dir]
verdicts.json 格式：{ "docs/01-技术选型.md": {"verdict": "...", "basis": [...], "notes": "..."}, ... }
docs_dir 默认为本仓库 docs/；复核对象主工作区（含未跟踪 15-60）时传入主工作区 docs 路径。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    verdicts_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    docs_dir = Path(sys.argv[3]) if len(sys.argv) > 3 else REPO_ROOT / "docs"
    verdicts = json.loads(verdicts_path.read_text(encoding="utf-8"))

    entries = []
    for md in sorted(docs_dir.glob("*.md")):
        rel = f"docs/{md.name}"
        data = md.read_bytes()
        info = verdicts[rel]
        entries.append(
            {
                "path": rel,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "verdict": info["verdict"],
                "basis": info.get("basis", []),
                "notes": info.get("notes", ""),
            }
        )
    out = {
        "meta": {
            "recheck_date": "2026-11-30",
            "reviewer": "agent J (docs-recheck, AI content-level review)",
            "repo_state": (
                "清单哈希基于主仓库工作区磁盘版本 (HEAD 8cfc41c + 未跟踪 docs/15-60 + "
                "docs/13/14/62 未提交改动)；worktree agent/docs-recheck-20261130 基于 8cfc41c"
            ),
            "source_docs_dir": str(docs_dir),
            "criteria": (
                "current=当前可作开发依据(须注明被引用位置/契约核对提示); "
                "needs-recheck=含过时声明或与11月路线图矛盾; "
                "historical=纯历史实验记录; unknown=复核后仍无法判定"
            ),
            "coverage": "docs/ 顶层全部 .md（本机磁盘 65 份，含两个 49 号文档）",
        },
        "entries": entries,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(entries)} entries to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
