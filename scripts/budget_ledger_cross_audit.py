"""Read-only cross-ledger budget field inventory over budget-ledger.json files.

This is an inventory script, not a gate: it scans docs/engineering-delivery for
budget-ledger.json, classifies every cost-related amount field it recognizes
(currency + role), and flags anything else as unparsed_field instead of guessing.
Exit code is always 0 so it can run as a盘点 in any pipeline.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

USD_SUFFIX = "usd"
CNY_SUFFIX = "cny"

# field name -> role. Names map to the heterogeneous vocabulary observed across
# the real ledgers (cisp-recall-20261116, nist-mixed-quality-20261104,
# concise-regression-20261110, cisp-coverage-20261128 continuation, ...).
BUDGET_CAP_FIELDS = {
    "total_budget_usd", "approved_total_usd", "budget_total_usd",
    "standing_authorization_usd", "standing_total_usd", "total_approved_budget",
}
ACCOUNTED_WITH_RESERVATIONS_FIELDS = {
    "accounted_with_reservations_usd",
    "accounted_with_old_unknown_usd",
    "accounted_total_usd",
    "total_accounted_with_reserves_usd",
    "if_all_sent_total_with_reservations_usd",
    "max_accounted_usd",
    "max_accounted_with_new_reservation_usd",
    "max_total_with_reservations_usd",
    "prior_accounted_usd",
    "previous_accounted_usd_including_old_unknown_reserve",
    "previous_accounted_including_unknown_reservations_usd",
}
KNOWN_ESTIMATE_FIELDS = {
    "known_estimate_usd", "known_cost_estimate_usd", "known_cost_usd",
    "known_peak_estimate_usd", "known_total_estimate_usd",
    "anchor_known_estimate_usd", "anchor_estimate_usd",
    "cumulative_known_estimate_usd", "aggregate_known_cost_usd",
    "prior_known_estimate_usd", "batch_known_estimate_usd",
    "current_known_estimate_usd", "new_known_estimate_usd",
    "new_known_peak_estimate_usd", "known_usage_estimate_usd",
}
ESTIMATE_FIELDS = {
    "estimate_usd", "estimated_cost_usd", "cost_estimate_usd",
    "new_estimate_usd", "new_cost_estimate_usd", "new_peak_estimate_usd",
    "new_peak_cost_estimate_usd", "new_cost_usd", "new_peak_uncached_estimate_cny",
    "estimate_cny", "initial_estimate_usd", "resume_estimate_usd",
    "batch_estimate_usd", "cost_usd", "cost_usd_conservative",
    "author_cost_usd", "author_max_usd", "fixed_estimate_usd",
    "historical_cost_usd", "first_cost_usd", "second_cost_usd",
    "initial_batch_known_cost_usd", "a_estimate_usd", "b_estimate_usd",
    "baseline_estimate_usd", "development_estimate_usd", "regression_estimate_usd",
}
REMAINING_FIELDS = {
    "remaining_usd", "remaining_authorization_usd", "remaining_cny",
    "remaining_from_3_usd", "remaining_after_projection_cap_cny",
    "remaining_batch_cap_usd", "unallocated_authorization_usd",
    "pending_allocations_usd",
}
CEILING_FIELDS = {
    "max_usd", "max_cny", "max_new_usd", "batch_ceiling_usd", "batch_cap_usd",
    "approved_batch_cap_usd", "cumulative_max_cny", "total_max_usd",
    "max_accounted_with_new_reservation_usd", "next_batch_allocated_usd",
    "batch_allocation_held_usd", "total_proposed_max_usd",
}
ALLOCATION_FIELDS = {
    "allocation_usd", "allocation_held_usd", "baseline_allocation_usd",
    "candidate_allocation_reserved_usd", "candidate_pending_allocation_usd",
    "conditional_retrieval_allocation_usd", "new_total_reserved_usd",
    "total_reserved_usd", "new_budget_reserved_usd",
}
RESERVATION_FIELDS = {
    "old_unknown_reservation_usd", "old_unknown_reserved_usd",
    "prior_unknown_reserved_usd", "unknown_cost_reserve_usd",
    "additional_reservation_usd", "rewrite_retest_unknown_reserve_usd",
}
PRICE_FIELDS = {
    "conservative_usd_per_1m_input", "conservative_usd_per_1m_output",
}
ROLE_BY_FIELD: dict[str, str] = {}
for _role, _fields in (
    ("budget_cap", BUDGET_CAP_FIELDS),
    ("accounted_with_reservations", ACCOUNTED_WITH_RESERVATIONS_FIELDS),
    ("known_estimate", KNOWN_ESTIMATE_FIELDS),
    ("estimate", ESTIMATE_FIELDS),
    ("remaining", REMAINING_FIELDS),
    ("batch_ceiling", CEILING_FIELDS),
    ("allocation", ALLOCATION_FIELDS),
    ("reservation", RESERVATION_FIELDS),
    ("unit_price", PRICE_FIELDS),
):
    for _name in _fields:
        ROLE_BY_FIELD[_name] = _role

UNKNOWN_FLAG_FIELDS = {
    "new_cost_unknown", "cost_unknown", "current_cost_unknown",
    "unknown_current_charge", "unknown_charge", "unknown_cost",
    "new_unknown_cost", "initial_batch_unknown", "rewrite_retest_cost_unknown",
    "old_unknown_reservations_released", "unknown_cost_calls", "unknown_calls",
    "new_unknown_calls", "unknown_attempts",
}


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _currency_of(field: str) -> str:
    lowered = field.lower()
    if lowered.endswith("_cny"):
        return "CNY"
    return "USD"


def _classify(field: str) -> str | None:
    """Return the role for a recognized field name, else None (never guess)."""
    return ROLE_BY_FIELD.get(field)


def _walk(node, path: str):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, f"{path}/{index}")
    else:
        yield path, node


def audit_ledger(ledger_path: Path) -> dict:
    """Parse one budget-ledger.json into a structured, honest inventory."""
    raw = ledger_path.read_bytes()
    result = {
        "path": ledger_path.as_posix(),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "amount_fields": {},
        "parsed_amount_count": 0,
        "unparsed_fields": [],
        "unknown_flags": {},
        "reservations_usd": [],
        "currency_mix": "usd_only",
        "parse_error": None,
    }
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        result["parse_error"] = f"Invalid JSON: {error}"
        return result
    currencies = set()
    for path, value in _walk(data, ""):
        leaf = path.rsplit("/", 1)[-1]
        if leaf in UNKNOWN_FLAG_FIELDS:
            result["unknown_flags"][leaf] = value
            continue
        if not _is_number(value):
            continue
        role = _classify(leaf)
        if role is None:
            result["unparsed_fields"].append({
                "path": path, "value": value, "reason": "unknown_field"})
            continue
        currency = _currency_of(leaf)
        currencies.add(currency)
        result["amount_fields"][path.lstrip("/")] = {
            "value": value, "currency": currency, "role": role}
        result["parsed_amount_count"] += 1
        if role == "reservation" and currency == "USD":
            result["reservations_usd"].append(
                {"field": leaf, "value": value, "currency": currency})
    if currencies == {"CNY"}:
        result["currency_mix"] = "cny_only"
    elif currencies == {"USD", "CNY"}:
        result["currency_mix"] = "mixed_usd_cny"
    return result


def cross_audit(root: Path) -> dict:
    """Inventory every budget-ledger.json under root (recursively)."""
    ledgers = [audit_ledger(path)
               for path in sorted(root.rglob("budget-ledger.json"))]
    field_names = set()
    roles = set()
    mix_counts = {"usd_only": 0, "cny_only": 0, "mixed_usd_cny": 0}
    unparsed_total = 0
    reservations = []
    for entry in ledgers:
        mix_counts[entry["currency_mix"]] += 1
        unparsed_total += len(entry["unparsed_fields"])
        for name in entry["amount_fields"]:
            field_names.add(name.rsplit("/", 1)[-1])
            roles.add(entry["amount_fields"][name]["role"])
        for item in entry["reservations_usd"]:
            ledger_rel = entry["path"].rsplit("engineering-delivery/", 1)[-1]
            released = entry["unknown_flags"].get("old_unknown_reservations_released")
            reservations.append({
                "ledger": ledger_rel, "field": item["field"],
                "value": item["value"], "currency": item["currency"],
                "released": released})
    return {
        "root": root.as_posix(),
        "ledger_count": len(ledgers),
        "ledgers": ledgers,
        "sha256_by_ledger": {
            entry["path"].rsplit("engineering-delivery/", 1)[-1]: entry["sha256"]
            for entry in ledgers},
        "currency_mix_counts": mix_counts,
        "field_names": sorted(field_names),
        "roles": sorted(roles),
        "unparsed_fields_total": unparsed_total,
        "old_unknown_reservations": reservations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path("docs/engineering-delivery"),
                        help="Directory to scan recursively for budget-ledger.json")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="Print the full summary as JSON")
    args = parser.parse_args(argv)
    summary = cross_audit(args.root)
    if args.as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    print(f"ledgers: {summary['ledger_count']}")
    print(f"currency mix: {summary['currency_mix_counts']}")
    print(f"distinct amount fields: {len(summary['field_names'])}")
    print(f"roles: {', '.join(summary['roles'])}")
    print(f"unparsed numeric fields: {summary['unparsed_fields_total']}")
    for item in summary["old_unknown_reservations"]:
        print(f"old unknown reservation: {item['ledger']} {item['field']}={item['value']}"
              f" {item['currency']} released={item['released']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
