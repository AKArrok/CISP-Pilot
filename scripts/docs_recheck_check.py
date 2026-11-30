"""复核清单校验器：覆盖 docs/ 顶层全部 .md，并核对每条记录的判定与依据。

清单路径固定为
``docs/engineering-delivery/docs-recheck-20261130/docs_recheck_list.json``。

规则：
- 清单覆盖磁盘 docs/ 顶层全部 .md（不多不少）；
- 每条记录含 path / bytes / sha256 / verdict / basis 必需字段；
- verdict 只允许 current / needs-recheck / historical / unknown；
- historical 与 needs-recheck 必须给出引用原文行的依据（line + quote），
  quote 必须能在该行找到；
- current 判定必须注明被引用位置（notes 非空），
  并提示契约类文档与当前代码一致性需代码核对；
- unknown 必须在 notes 中写明无法判定的理由；
- bytes 与磁盘实际大小一致，sha256 为 64 位十六进制。

退出码：0 通过，2 有问题（问题逐条打印）。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCS_DIR = REPO_ROOT / "docs"
DEFAULT_LIST_PATH = (
    REPO_ROOT
    / "docs"
    / "engineering-delivery"
    / "docs-recheck-20261130"
    / "docs_recheck_list.json"
)

REQUIRED_FIELDS = ("path", "bytes", "sha256", "verdict", "basis")
VERDICTS = ("current", "needs-recheck", "historical", "unknown")
_BASIS_REQUIRED_VERDICTS = ("historical", "needs-recheck")


def _read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


def _check_entry(entry: object, docs_dir: Path, index: int) -> list[str]:
    problems: list[str] = []
    if not isinstance(entry, dict):
        return [f"第{index}条不是对象"]
    label = str(entry.get("path", f"第{index}条"))

    for field in REQUIRED_FIELDS:
        if field not in entry:
            problems.append(f"{label}: 缺少必需字段 {field}")

    verdict = entry.get("verdict")
    if verdict not in VERDICTS:
        problems.append(f"{label}: verdict={verdict!r} 不在 {VERDICTS} 内")

    rel = entry.get("path")
    if not isinstance(rel, str) or not rel.startswith("docs/"):
        problems.append(f"{label}: path 必须以 docs/ 开头")
        return problems
    doc_path = docs_dir / rel[len("docs/"):]
    if not doc_path.is_file():
        problems.append(f"{label}: 文档不存在于磁盘")
        return problems

    actual_bytes = doc_path.stat().st_size
    recorded_bytes = entry.get("bytes")
    if recorded_bytes != actual_bytes:
        problems.append(
            f"{label}: bytes 记录 {recorded_bytes} 与磁盘 {actual_bytes} 不一致"
        )

    sha = entry.get("sha256")
    if not _is_sha256(sha):
        problems.append(f"{label}: sha256 必须是 64 位十六进制")
    else:
        actual_sha = hashlib.sha256(doc_path.read_bytes()).hexdigest()
        if str(sha).lower() != actual_sha:
            problems.append(f"{label}: sha256 与磁盘内容不匹配")

    basis = entry.get("basis")
    notes = entry.get("notes", "")
    if verdict in _BASIS_REQUIRED_VERDICTS:
        if not isinstance(basis, list) or not basis:
            problems.append(f"{label}: verdict={verdict} 必须有判定依据引文")
        else:
            lines = _read_lines(doc_path)
            for item in basis:
                if not isinstance(item, dict):
                    problems.append(f"{label}: 依据条目必须是对象")
                    continue
                line_no = item.get("line")
                quote = item.get("quote")
                if not isinstance(line_no, int) or line_no < 1:
                    problems.append(f"{label}: 依据行号 {line_no!r} 无效")
                    continue
                if not isinstance(quote, str) or not quote.strip():
                    problems.append(f"{label}: 第{line_no}行依据引文为空")
                    continue
                if line_no > len(lines):
                    problems.append(
                        f"{label}: 依据行号 {line_no} 超出文档总行数 {len(lines)}"
                    )
                    continue
                if quote not in lines[line_no - 1]:
                    problems.append(
                        f"{label}: 第{line_no}行未找到引文 {quote!r}"
                    )
    elif verdict == "current":
        if not isinstance(notes, str) or not notes.strip():
            problems.append(
                f"{label}: current 判定必须在 notes 注明被引用位置或契约核对提示"
            )
        if isinstance(basis, list):
            lines = _read_lines(doc_path)
            for item in basis:
                if isinstance(item, dict):
                    line_no = item.get("line")
                    quote = item.get("quote")
                    if (
                        isinstance(line_no, int)
                        and 1 <= line_no <= len(lines)
                        and isinstance(quote, str)
                        and quote not in lines[line_no - 1]
                    ):
                        problems.append(
                            f"{label}: 第{line_no}行未找到引文 {quote!r}"
                        )
    elif verdict == "unknown":
        if not isinstance(notes, str) or not notes.strip():
            problems.append(f"{label}: unknown 判定必须在 notes 写明无法判定的理由")
        if isinstance(basis, list):
            lines = _read_lines(doc_path)
            for item in basis:
                if isinstance(item, dict):
                    line_no = item.get("line")
                    quote = item.get("quote")
                    if (
                        isinstance(line_no, int)
                        and 1 <= line_no <= len(lines)
                        and isinstance(quote, str)
                        and quote not in lines[line_no - 1]
                    ):
                        problems.append(
                            f"{label}: 第{line_no}行未找到引文 {quote!r}"
                        )

    return problems


def check_recheck_list(payload: object, docs_dir: Path) -> list[str]:
    """校验清单 payload，返回问题列表；空列表表示通过。"""
    problems: list[str] = []
    if not isinstance(payload, dict) or not isinstance(
        payload.get("entries"), list
    ):
        return ["清单 JSON 必须是含 entries 数组的对象"]

    entries = payload["entries"]
    seen: dict[str, int] = {}
    for index, entry in enumerate(entries, start=1):
        if isinstance(entry, dict):
            rel = entry.get("path")
            if isinstance(rel, str):
                if rel in seen:
                    problems.append(f"{rel}: 在清单中出现两次")
                seen[rel] = index
        problems.extend(_check_entry(entry, docs_dir, index))

    disk_docs = sorted(p.name for p in docs_dir.glob("*.md"))
    expected = {f"docs/{name}" for name in disk_docs}
    listed = set(seen)
    missing = sorted(expected - listed)
    extra = sorted(listed - expected)
    for name in missing:
        problems.append(f"docs/{name}: 缺少此文档的复核记录（missing）")
    for name in extra:
        problems.append(f"{name}: 清单包含磁盘上不存在的文档（extra）")

    return problems


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    list_path = Path(args[0]) if args else DEFAULT_LIST_PATH
    docs_dir = Path(args[1]) if len(args) > 1 else DEFAULT_DOCS_DIR

    if not list_path.is_file():
        print(f"清单文件不存在: {list_path}", file=sys.stderr)
        return 2
    try:
        payload = json.loads(list_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"清单不是有效 JSON: {exc}", file=sys.stderr)
        return 2

    problems = check_recheck_list(payload, docs_dir)
    if problems:
        for problem in problems:
            print(f"FAIL: {problem}")
        print(f"共 {len(problems)} 个问题", file=sys.stderr)
        return 2

    verdicts = payload.get("entries", [])
    counts: dict[str, int] = {v: 0 for v in VERDICTS}
    for entry in verdicts:
        counts[str(entry.get("verdict"))] += 1
    print(f"OK: {len(verdicts)} 条复核记录全部通过校验")
    for verdict in VERDICTS:
        print(f"  {verdict}: {counts.get(verdict, 0)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
