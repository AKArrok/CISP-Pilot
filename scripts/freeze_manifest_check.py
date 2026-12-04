"""冻结候选清单校验器（freeze-prep-20261130；holdout-packet-20261205 扩展）。

只读校验：解析 docs/engineering-delivery/freeze-prep-20261130/manifests 下的冻结清单，
逐条核对必需字段、输入文件存在性与 SHA256 一致性；blocked-missing 条目必须有缺失原因，
校验器放行但显式标记，绝不把「定位不到」美化成「已冻结」。

holdout-packet-20261205 扩展：check_holdout_packet 校验组③ HOLDOUT-EGRESS-PACKET
执行包形态——题数 10、每题 retrieval_options 冻结（k=6、无稠密/变体/向量）、
包内 docs 侧两件哈希一致、上下文池逐段 text_sha256 锚定且 preflight 不越池、
目标页不在窗内时必须显式 known_gaps。

用法：
    python scripts/freeze_manifest_check.py [manifest.json ...] [--root REPO_ROOT]
    python scripts/freeze_manifest_check.py --holdout-packet docs/engineering-delivery/holdout-packet-20261205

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

HOLDOUT_PACKET_QUESTION_IDS = tuple(f"NEXT-SEALED-{index:02d}" for index in range(1, 11))
HOLDOUT_PACKET_FILES = ("egress-plan-boundary.json", "questions-reference.json")


def _repo_root_for_packet(packet_dir: Path) -> Path:
    """docs 侧文件所属的检出根：包目录在 <root>/docs/engineering-delivery/<packet>/ 下。

    主工作区与 .worktrees/<name> 检出同构，向上 3 级即根；worktree 检出内
    packet_dir.resolve() 已含 .worktrees/<name>，故 parents[2] 恰为该检出根。
    """
    resolved = packet_dir.resolve()
    root = resolved.parents[2]
    if (root / "docs").is_dir():
        return root
    # 防御：结构不符时退回主工作区推断（.worktrees 的上级）
    for parent in resolved.parents:
        if parent.parent.name == ".worktrees":
            return parent.parent.parent
    return root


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


def _check_holdout_retrieval_options(entry: dict) -> list[str]:
    entry_id = str(entry.get("id", "<未知条目>"))
    errors: list[str] = []
    options = entry.get("retrieval_options")
    if not isinstance(options, dict):
        return [f"{entry_id}: 缺 retrieval_options（k=6 冻结检索声明）"]
    if options.get("k") != 6:
        errors.append(f"{entry_id}: retrieval_options.k 必须冻结为 6，实际 {options.get('k')!r}")
    for flag in ("dense", "query_variants", "vector_memory"):
        if options.get(flag) is not False:
            errors.append(f"{entry_id}: retrieval_options.{flag} 必须为 false，实际 {options.get(flag)!r}")
    return errors


def _check_holdout_boundary(boundary: object) -> tuple[list[str], dict[str, bool]]:
    """校验 egress-plan-boundary：池逐段 text_sha256 锚、preflight 不越池、缺口显式。"""
    errors: list[str] = []
    in_window: dict[str, bool] = {}
    if not isinstance(boundary, dict):
        return ["egress-plan-boundary.json 必须是 JSON 对象"], in_window
    pool = boundary.get("allowed_context_pool")
    if not isinstance(pool, dict) or not pool:
        return ["egress-plan-boundary.json: allowed_context_pool 缺失或为空"], in_window
    for chunk_id, meta in pool.items():
        if not isinstance(meta, dict) or not isinstance(meta.get("text_sha256"), str) or not meta["text_sha256"]:
            errors.append(f"上下文池 {chunk_id}: 缺 text_sha256 锚（哈希锚定的外发边界）")
    gap_ids = {
        str(gap.get("id")) for gap in boundary.get("known_gaps", []) if isinstance(gap, dict)
    }
    cases = boundary.get("cases")
    if not isinstance(cases, list):
        errors.append("egress-plan-boundary.json: cases 必须是数组")
        return errors, in_window
    for case in cases:
        if not isinstance(case, dict):
            errors.append("egress-plan-boundary.json: case 必须是 JSON 对象")
            continue
        case_id = str(case.get("id", "<未知题>"))
        context_ids: list[str] = []
        for attempt in case.get("preflight", []) or []:
            if isinstance(attempt, dict) and isinstance(attempt.get("context_ids"), list):
                context_ids.extend(str(item) for item in attempt["context_ids"])
        for chunk_id in context_ids:
            if chunk_id not in pool:
                errors.append(f"{case_id}: 上下文 {chunk_id} 越出冻结池")
        in_window[case_id] = bool(case.get("target_in_frozen_k6"))
        if in_window[case_id] is False and case_id not in gap_ids:
            errors.append(f"{case_id}: 目标页不在 k=6 窗内却未在 known_gaps 显式声明")
    return errors, in_window


def check_holdout_packet(
    manifest: object,
    boundary: object,
    *,
    packet_dir: Path,
    data_root: Path,
) -> ManifestCheckResult:
    """校验组③ HOLDOUT-EGRESS-PACKET 执行包形态（在既有 freeze 协议之上追加）。

    - manifest.questions 必须为 10，条目 id 逐字等于 NEXT-SEALED-01..10 且唯一；
    - 每题 retrieval_options 冻结 k=6、无稠密/变体/向量；
    - 每题 inputs 必须引用包内两件 docs 侧文件且哈希与实际一致；
    - 先按既有 check_manifest 协议核对全部 inputs（含私有 data/ 侧文件）；
    - boundary：池逐段 text_sha256 锚、preflight 不越池、缺口显式声明。
    """
    result = ManifestCheckResult(manifest_group="holdout-egress-packet")
    if not isinstance(manifest, dict):
        result.errors.append("执行包 manifest 必须是 JSON 对象")
        return result
    questions = manifest.get("questions")
    if questions != 10:
        result.errors.append(f"manifest.questions 必须为 10，实际 {questions!r}")
    entries = manifest.get("entries")
    if not isinstance(entries, list):
        result.errors.append("manifest.entries 必须是数组")
        entries = []
    ids = [str(entry.get("id")) for entry in entries if isinstance(entry, dict)]
    expected = list(HOLDOUT_PACKET_QUESTION_IDS)
    if ids != expected:
        result.errors.append(
            f"条目 id 必须逐字等于 {expected}（实际 {ids}）"
        )
    for entry in entries:
        if not isinstance(entry, dict):
            result.errors.append("执行包条目必须是 JSON 对象")
            continue
        result.errors.extend(_check_holdout_retrieval_options(entry))
        inputs = entry.get("inputs")
        if not isinstance(inputs, list):
            result.errors.append(f"{entry.get('id', '<未知条目>')}: inputs 必须是数组")
            continue
        by_path = {str(item.get("path")): item for item in inputs if isinstance(item, dict)}
        for name in HOLDOUT_PACKET_FILES:
            relative = f"docs/engineering-delivery/holdout-packet-20261205/{name}"
            item = by_path.get(relative)
            if item is None:
                result.errors.append(f"{entry.get('id', '<未知条目>')}: inputs 缺包内文件 {name}")
                continue
            declared = item.get("sha256")
            actual_path = packet_dir / name
            if not actual_path.is_file():
                result.errors.append(f"{entry.get('id', '<未知条目>')}: 包内文件不存在 {relative}")
                continue
            actual = _sha256_file(actual_path)
            if declared != actual:
                result.errors.append(
                    f"{entry.get('id', '<未知条目>')}: 包内文件哈希不一致 {relative}"
                    f"（声明 {str(declared)[:12]}…，实际 {actual[:12]}…）"
                )
    boundary_errors, in_window = _check_holdout_boundary(boundary)
    result.errors.extend(boundary_errors)
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_id = str(entry.get("id", ""))
        if in_window.get(entry_id) is False:
            gap_declared = any(
                str(gap.get("id")) == entry_id
                for gap in (manifest.get("known_gaps") or [])
                if isinstance(gap, dict)
            )
            if not gap_declared:
                result.errors.append(f"{entry_id}: manifest 未携带该题 known_gaps 声明")
    # docs/ 侧相对路径相对检出根（packet_dir 的仓库）解析；data/ 侧相对 data_root（主工作区）解析。
    # check_manifest 单根解析会对另一前缀报「不存在」，故把 docs/ 侧路径改写为绝对路径后
    # 单次核对全部 inputs（绝对路径不再依赖 root）。
    if isinstance(manifest, dict):
        rewritten = json.loads(json.dumps(manifest))
        repo_root = _repo_root_for_packet(packet_dir)
        for entry in rewritten.get("entries", []) or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("inputs"), list):
                continue
            for item in entry["inputs"]:
                if isinstance(item, dict) and isinstance(item.get("path"), str):
                    path_text = item["path"]
                    if not path_text.startswith("data/") and not Path(path_text).is_absolute():
                        item["path"] = str(repo_root / path_text)
        base = check_manifest(rewritten, root=data_root)
    else:
        base = check_manifest(manifest, root=data_root)
    result.errors.extend(base.errors)
    result.frozen_ids = [str(entry.get("id")) for entry in entries if isinstance(entry, dict) and entry.get("status") == FROZEN_READY]
    result.entries_ok = sum(1 for entry in entries if isinstance(entry, dict) and entry.get("status") == FROZEN_READY) if not base.errors else 0
    result.entries_blocked = base.entries_blocked
    result.blocked_ids = base.blocked_ids
    result.ok = not result.errors
    return result


def check_holdout_packet_dir(packet_dir: Path, data_root: Path) -> ManifestCheckResult:
    """从目录读取执行包三件并整体校验。"""
    combined = ManifestCheckResult(manifest_group="holdout-egress-packet")
    manifest_path = packet_dir / "manifest.json"
    boundary_path = packet_dir / "egress-plan-boundary.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        boundary = json.loads(boundary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        combined.errors.append(f"执行包无法解析: {exc}")
        combined.ok = False
        return combined
    return check_holdout_packet(manifest, boundary, packet_dir=packet_dir, data_root=data_root)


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
    parser.add_argument(
        "--holdout-packet",
        default=None,
        help="组③执行包目录（holdout-packet-20261205），校验 manifest + egress-plan-boundary 整体",
    )
    args = parser.parse_args(argv)

    script_root = Path(__file__).resolve().parents[1]
    data_root = Path(args.root).resolve() if args.root else resolve_default_root(script_root)
    if args.holdout_packet:
        packet_dir = Path(args.holdout_packet)
        if not packet_dir.is_absolute():
            packet_dir = script_root / packet_dir
        result = check_holdout_packet_dir(packet_dir, data_root)
        verdict = "通过" if result.ok else "失败"
        print(f"HOLDOUT-EGRESS-PACKET: {verdict}（frozen-ready {result.entries_ok} 条 / 10）")
        if not result.ok:
            for message in result.errors:
                print(f"  - {message}")
            return 1
        return 0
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
