"""Read-only schema checker for docs/engineering-delivery/**/budget-ledger.json.

对任意 budget-ledger.json：递归找出金额字段（键名含 usd），报告每个字段所属
语义角色、Schema 外新字段、非金额标量字段；绝不修改任何账本。角色分类与
ledger-cross-audit-20261130 盘点（0a802d2）一致，本脚本只做规范化命名设计。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 9 个语义角色：定义、标准字段名建议、币种与单位说明。
ROLE_DEFINITIONS: dict[str, dict] = {
    "budget_cap": {
        "definition": "用户批准的总额度上限，全部账本均为 3 USD。",
        "standard_fields": ["budget_cap_usd"],
        "currency": "USD",
        "unit": "美元总额度",
    },
    "known_estimate": {
        "definition": "按已知调用量与保守单价估算的已知费用，非账单。",
        "standard_fields": ["known_estimate_usd", "known_estimate_usd/calls"],
        "currency": "USD",
        "unit": "美元估算值",
    },
    "estimate": {
        "definition": "未经调用数细分核实的费用估算（如按调用汇总的合计估算）。",
        "standard_fields": ["estimate_usd"],
        "currency": "USD",
        "unit": "美元估算值",
    },
    "reservation": {
        "definition": "未知费用的保守预留，占用总额度；旧预留 0.0656585 USD 未释放。",
        "standard_fields": ["unknown_reservation_usd"],
        "currency": "USD",
        "unit": "美元预留值",
    },
    "accounted_with_reservations": {
        "definition": "含未知预留的累计占用，等于已知累计加全部预留。",
        "standard_fields": ["accounted_with_reservations_usd"],
        "currency": "USD",
        "unit": "美元累计占用",
    },
    "allocation": {
        "definition": "批内分配额度或预留总额，属于计划性分配而非实际花费。",
        "standard_fields": ["allocation_usd", "total_reserved_usd"],
        "currency": "USD",
        "unit": "美元分配额",
    },
    "batch_ceiling": {
        "definition": "单批冻结上限或含新预留的最大累计占用上限。",
        "standard_fields": ["batch_ceiling_usd", "max_accounted_ceiling_usd"],
        "currency": "USD",
        "unit": "美元上限",
    },
    "remaining": {
        "definition": "从总额度扣除累计占用后的剩余可用额度。",
        "standard_fields": ["remaining_usd"],
        "currency": "USD",
        "unit": "美元余额",
    },
    "unit_price": {
        "definition": "保守估算单价（每百万 token 输入/输出），非实际花费。",
        "standard_fields": ["unit_price_usd_per_1m_input", "unit_price_usd_per_1m_output"],
        "currency": "USD",
        "unit": "美元/百万 token",
    },
}

# 47 个现有金额字段名 -> 语义角色（冻结自 15 个账本的全量盘点，见
# ledger-cross-audit-20261130/cross_audit_result.json）。
FIELD_ROLE_MAP: dict[str, str] = {
    # budget_cap：预算上限 5 种写法
    "approved_total_usd": "budget_cap",
    "budget_total_usd": "budget_cap",
    "total_budget_usd": "budget_cap",
    "standing_authorization_usd": "budget_cap",
    "standing_total_usd": "budget_cap",
    # known_estimate：已知费用估算
    "prior_known_estimate_usd": "known_estimate",
    "anchor_known_estimate_usd": "known_estimate",
    "batch_known_estimate_usd": "known_estimate",
    "current_known_estimate_usd": "known_estimate",
    "initial_batch_known_cost_usd": "known_estimate",
    "new_known_estimate_usd": "known_estimate",
    "known_cost_estimate_usd": "known_estimate",
    "known_estimate_usd": "known_estimate",
    "known_total_estimate_usd": "known_estimate",
    "cumulative_known_estimate_usd": "known_estimate",
    # estimate：合计费用估算
    "initial_estimate_usd": "estimate",
    "resume_estimate_usd": "estimate",
    "new_peak_estimate_usd": "estimate",
    "new_cost_estimate_usd": "estimate",
    # reservation：未知费用预留 3 种拼写
    "old_unknown_reserved_usd": "reservation",
    "old_unknown_reservation_usd": "reservation",
    "prior_unknown_reserved_usd": "reservation",
    "rewrite_retest_unknown_reserve_usd": "reservation",
    # accounted_with_reservations：含旧预留累计 6 种写法
    "prior_accounted_usd": "accounted_with_reservations",
    "accounted_total_usd": "accounted_with_reservations",
    "accounted_with_reservations_usd": "accounted_with_reservations",
    "accounted_with_old_unknown_usd": "accounted_with_reservations",
    "previous_accounted_usd_including_old_unknown_reserve": "accounted_with_reservations",
    "previous_accounted_including_unknown_reservations_usd": "accounted_with_reservations",
    # allocation：分配额
    "allocation_usd": "allocation",
    "total_reserved_usd": "allocation",
    "new_total_reserved_usd": "allocation",
    "baseline_allocation_usd": "allocation",
    "candidate_allocation_reserved_usd": "allocation",
    "candidate_pending_allocation_usd": "allocation",
    "conditional_retrieval_allocation_usd": "allocation",
    "pending_allocations_usd": "allocation",
    "next_batch_allocated_usd": "allocation",
    # batch_ceiling：批上限
    "batch_ceiling_usd": "batch_ceiling",
    "approved_batch_cap_usd": "batch_ceiling",
    "max_accounted_usd": "batch_ceiling",
    "max_accounted_with_new_reservation_usd": "batch_ceiling",
    # remaining：余额
    "remaining_usd": "remaining",
    "remaining_authorization_usd": "remaining",
    "remaining_from_3_usd": "remaining",
    # unit_price：单价
    "conservative_usd_per_1m_input": "unit_price",
    "conservative_usd_per_1m_output": "unit_price",
}


def _amount_fields(node, path=""):
    """递归产出 (path, key, value)：金额字段的键名含 usd。"""
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{path}/{key}" if path else key
            if "usd" in key:
                yield child, key, value
            else:
                yield from _amount_fields(value, child)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _amount_fields(value, f"{path}/{index}")


def _non_amount_scalars(node, path=""):
    """递归产出顶层与嵌套对象的非金额标量字段（键名不含 usd）。"""
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{path}/{key}" if path else key
            if "usd" in key:
                continue
            if isinstance(value, (dict, list)):
                yield from _non_amount_scalars(value, child)
            else:
                yield child, value
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _non_amount_scalars(value, f"{path}/{index}")


def check_ledger(ledger: dict) -> dict:
    """只读解析单个账本 dict，报告各金额字段的角色与 Schema 外字段。"""
    role_field_counts: dict[str, int] = {}
    amount_fields: dict[str, dict] = {}
    out_of_schema_fields: list[dict] = []
    for field_path, key, value in _amount_fields(ledger):
        role = FIELD_ROLE_MAP.get(key)
        if role is None:
            out_of_schema_fields.append({"path": field_path, "value": value})
            continue
        role_field_counts[role] = role_field_counts.get(role, 0) + 1
        amount_fields[field_path] = {"value": value, "role": role}
    return {
        "role_field_counts": role_field_counts,
        "amount_fields": amount_fields,
        "out_of_schema_fields": out_of_schema_fields,
        "non_amount_fields": [{"path": p, "value": v} for p, v in _non_amount_scalars(ledger)],
        "parse_error": None,
    }


def check_path(path: Path) -> dict:
    """只读解析单个 budget-ledger.json 文件，记录 SHA256；解析失败不抛异常。"""
    raw = path.read_bytes()
    report = {
        "path": str(path),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "role_field_counts": {},
        "amount_fields": {},
        "out_of_schema_fields": [],
        "non_amount_fields": [],
        "parse_error": None,
    }
    try:
        ledger = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        report["parse_error"] = f"{type(error).__name__}: {error}"
        return report
    if not isinstance(ledger, dict):
        report["parse_error"] = "top-level JSON is not an object"
        return report
    report.update(check_ledger(ledger))
    return report


def scan_root(root: Path) -> list[dict]:
    """按路径序扫描 root 下所有 **/budget-ledger.json，逐个只读校验。"""
    return [check_path(path) for path in sorted(root.glob("**/budget-ledger.json"))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only budget-ledger.json schema check (never modifies ledgers)."
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=str(ROOT / "docs" / "engineering-delivery"),
        help="ledger file or directory to scan (default: docs/engineering-delivery)",
    )
    parser.add_argument(
        "--output",
        help="write the JSON report to this path instead of stdout",
    )
    args = parser.parse_args(argv)
    target = Path(args.path)
    reports = [check_path(target)] if target.is_file() else scan_root(target)
    result = {
        "schema_version": "ledger-schema-20261130",
        "roles": sorted(ROLE_DEFINITIONS),
        "field_count": len(FIELD_ROLE_MAP),
        "ledger_count": len(reports),
        "ledgers": reports,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")
    out_of_schema = sum(len(r["out_of_schema_fields"]) for r in reports)
    parse_errors = sum(1 for r in reports if r["parse_error"])
    sys.stderr.write(
        f"ledgers={len(reports)} fields={len(FIELD_ROLE_MAP)} "
        f"out_of_schema={out_of_schema} parse_errors={parse_errors}\n"
    )
    return 0 if out_of_schema == 0 and parse_errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
