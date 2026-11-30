"""冻结候选清单校验器（freeze-prep-20261130）。

只读校验：解析 docs/engineering-delivery/freeze-prep-20261130/manifests 下的冻结清单，
逐条核对必需字段、输入文件存在性与 SHA256 一致性；blocked-missing 条目必须有缺失原因，
校验器放行但显式标记，绝不把「定位不到」美化成「已冻结」。

用法：
    python scripts/freeze_manifest_check.py [manifest.json ...] [--root REPO_ROOT]

不带参数时校验默认交付目录下的全部清单。退出码：0 全部通过（含 blocked 如实标记），
1 存在错误（字段缺失、文件不存在、哈希不一致、blocked 无原因等）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

FROZEN_READY = "frozen-ready"
BLOCKED_MISSING = "blocked-missing"
KNOWN_STATUSES = (FROZEN_READY, BLOCKED_MISSING)

REQUIRED_MANIFEST_FIELDS = ("group", "description", "entries")
REQUIRED_ENTRY_FIELDS = ("id", "status", "evidence_ref", "inputs")
REQUIRED_INPUT_FIELDS = ("path", "sha256")


@dataclass
class ManifestCheckResult:
    """单份清单的校验结果。"""

    manifest_group: str = ""
    ok: bool = False
    errors: list[str] = field(default_factory=list)
    entries_ok: int = 0
    entries_blocked: int = 0
    frozen_ids: list[str] = field(default_factory=list)
    blocked_ids: list[str] = field(default_factory=list)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_manifest_payload(payload: object) -> list[str]:
    if not isinstance(payload, dict):
        return ["清单根必须是 JSON 对象"]
    missing = [name for name in REQUIRED_MANIFEST_FIELDS if name not in payload]
    return [f"清单缺少必需字段 {name}" for name in missing]


def _check_entry(entry: object, index: int, root: Path) -> tuple[list[str], ManifestCheckResult]:
    result = ManifestCheckResult()
    if not isinstance(entry, dict):
        return [f"第 {index} 条目必须是 JSON 对象"], result

    errors: list[str] = []
    missing = [name for name in REQUIRED_ENTRY_FIELDS if name not in entry]
    errors.extend(f"第 {index} 条目缺少必需字段 {name}" for name in missing)

    entry_id = entry.get("id", f"<第{index}条>")
    status = entry.get("status")

    if status not in KNOWN_STATUSES:
        errors.append(f"{entry_id}: 未知状态 {status!r}，只允许 {FROZEN_READY} / {BLOCKED_MISSING}")
        return errors, result

    inputs = entry.get("inputs", [])
    if not isinstance(inputs, list):
        errors.append(f"{entry_id}: inputs 必须是数组")
        return errors, result

    if status == FROZEN_READY:
        if not inputs:
            errors.append(f"{entry_id}: frozen-ready 条目必须至少带一个输入文件")
        result.frozen_ids.append(str(entry_id))
    else:
        reason = entry.get("missing_reason")
        if not isinstance(reason, str) or not reason.strip():
            errors.append(f"{entry_id}: blocked-missing 条目必须写清 missing_reason（缺什么、缺在哪）")
        result.blocked_ids.append(str(entry_id))

    for input_index, item in enumerate(inputs):
        if not isinstance(item, dict):
            errors.append(f"{entry_id}: 第 {input_index} 个输入必须是 JSON 对象")
            continue
        for name in REQUIRED_INPUT_FIELDS:
            if name not in item:
                errors.append(f"{entry_id}: 第 {input_index} 个输入缺少 {name}")
        path_text = item.get("path")
        declared = item.get("sha256")
        if not isinstance(path_text, str) or not isinstance(declared, str):
            if not isinstance(path_text, str):
                errors.append(f"{entry_id}: 第 {input_index} 个输入 path 必须是字符串")
            continue
        path = Path(path_text)
        if not path.is_absolute():
            path = root / path
        if not path.exists():
            errors.append(f"{entry_id}: 输入文件不存在 {path_text}")
            continue
        if not path.is_file():
            errors.append(f"{entry_id}: 输入不是文件 {path_text}")
            continue
        actual = _sha256_file(path)
        if actual != declared:
            errors.append(
                f"{entry_id}: 输入 sha256 不一致 {path_text}（声明 {declared[:12]}…，实际 {actual[:12]}…）"
            )

    if status == FROZEN_READY and not any(
        message.startswith(f"{entry_id}: ") for message in errors
    ):
        result.entries_ok += 1
    elif status == BLOCKED_MISSING and not any(
        message.startswith(f"{entry_id}: ") for message in errors
    ):
        result.entries_blocked += 1
    return errors, result


def check_manifest(payload: object, root: Path | None = None) -> ManifestCheckResult:
    """校验一份已解析的冻结清单。root 用于解析相对路径，默认当前目录。"""
    resolved_root = Path(root) if root is not None else Path.cwd()
    combined = ManifestCheckResult()
    errors = _check_manifest_payload(payload)
    combined.errors.extend(errors)

    if isinstance(payload, dict):
        combined.manifest_group = str(payload.get("group", ""))
        entries = payload.get("entries", [])
        if not isinstance(entries, list):
            combined.errors.append("entries 必须是数组")
        else:
            seen_ids: dict[str, int] = {}
            for index, entry in enumerate(entries, start=1):
                entry_errors, entry_result = _check_entry(entry, index, resolved_root)
                combined.errors.extend(entry_errors)
                combined.entries_ok += entry_result.entries_ok
                combined.entries_blocked += entry_result.entries_blocked
                combined.frozen_ids.extend(entry_result.frozen_ids)
                combined.blocked_ids.extend(entry_result.blocked_ids)
                if isinstance(entry, dict) and "id" in entry:
                    entry_id = str(entry["id"])
                    if entry_id in seen_ids:
                        combined.errors.append(f"条目 id 重复：{entry_id}（第 {seen_ids[entry_id]} 条已使用）")
                    else:
                        seen_ids[entry_id] = index

    combined.ok = not combined.errors
    return combined


def check_manifest_file(path: Path, root: Path | None = None) -> ManifestCheckResult:
    """读取并校验单个清单文件。"""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        result = ManifestCheckResult(manifest_group=str(path))
        result.errors.append(f"清单无法解析 {path}: {exc}")
        return result
    result = check_manifest(payload, root=root)
    result.manifest_group = str(payload.get("group", path.name)) if isinstance(payload, dict) else str(path)
    return result


def default_manifest_dir(root: Path) -> Path:
    return root / "docs" / "engineering-delivery" / "freeze-prep-20261130" / "manifests"


def resolve_default_root(start: Path) -> Path:
    """默认数据根：清单里相对路径指向本机主工作区的 data/。

    data/ 属未跟踪本机证据，干净 worktree 检出里没有这些文件；在 `.worktrees/<name>`
    检出内运行时，相对路径应相对主工作区解析。
    """
    root = start.resolve()
    current = root
    for _ in range(5):
        if current.parent.name == ".worktrees":
            return current.parent.parent
        if current.parent == current:
            break
        current = current.parent
    return root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验冻结候选清单（只读，不外发）")
    parser.add_argument("manifests", nargs="*", help="清单文件路径；缺省时扫描交付目录")
    parser.add_argument("--root", default=None, help="数据根目录（解析相对路径用）")
    args = parser.parse_args(argv)

    script_root = Path(__file__).resolve().parents[1]
    data_root = Path(args.root).resolve() if args.root else resolve_default_root(script_root)
    if args.manifests:
        paths = [Path(name) for name in args.manifests]
    else:
        directory = default_manifest_dir(script_root)
        paths = sorted(directory.glob("*.json")) if directory.is_dir() else []
        if not paths:
            print(f"未找到清单：{directory}")
            return 1

    any_error = False
    for path in paths:
        result = check_manifest_file(path, root=data_root)
        blocked_note = ""
        if result.blocked_ids:
            blocked_note = f"，blocked-missing {result.entries_blocked} 条（如实用缺失原因放行：{', '.join(result.blocked_ids)}）"
        verdict = "通过" if result.ok else "失败"
        print(f"{path.name}: {verdict}（frozen-ready {result.entries_ok} 条{blocked_note}）")
        if not result.ok:
            any_error = True
            for message in result.errors:
                print(f"  - {message}")
    return 1 if any_error else 0


if __name__ == "__main__":
    sys.exit(main())
