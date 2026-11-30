"""Read-only budget-ledger schema checker tests; synthetic fixtures, no network, no DB writes."""

import hashlib
import json

from scripts import ledger_schema_check as checker


def test_schema_covers_47_fields_across_9_roles():
    # 冻结验收：47 个现有金额字段名全部映射到 9 个语义角色，无遗漏、无多余角色。
    assert len(checker.FIELD_ROLE_MAP) == 47
    assert len(checker.ROLE_DEFINITIONS) == 9
    assert set(checker.FIELD_ROLE_MAP.values()) == set(checker.ROLE_DEFINITIONS)


def test_every_role_declares_usd_currency_and_unit():
    for role, spec in checker.ROLE_DEFINITIONS.items():
        assert spec["currency"] == "USD", role
        assert spec["unit"], role
        assert spec["standard_fields"], role


def test_check_ledger_reports_role_for_each_amount_field():
    ledger = {
        "approved_total_usd": 3,
        "prior_accounted_usd": 1.5,
        "remaining_usd": 1.5,
        "conservative_usd_per_1m_input": 0.3,
    }
    report = checker.check_ledger(ledger)
    assert report["role_field_counts"] == {
        "budget_cap": 1,
        "accounted_with_reservations": 1,
        "remaining": 1,
        "unit_price": 1,
    }
    assert report["amount_fields"]["approved_total_usd"]["role"] == "budget_cap"
    assert report["out_of_schema_fields"] == []
    assert report["parse_error"] is None


def test_out_of_schema_amount_field_is_flagged():
    report = checker.check_ledger({"mystery_new_reserve_usd": 0.5})
    assert report["out_of_schema_fields"] == [{"path": "mystery_new_reserve_usd", "value": 0.5}]
    assert report["role_field_counts"] == {}


def test_nested_amount_fields_are_classified():
    ledger = {
        "planned_allocations": [
            {"id": "a", "allocation_usd": 0.3},
            {"id": "b", "allocation_usd": 0.1},
        ]
    }
    report = checker.check_ledger(ledger)
    assert report["role_field_counts"] == {"allocation": 2}
    assert report["amount_fields"]["planned_allocations/0/allocation_usd"] == {
        "value": 0.3,
        "role": "allocation",
    }


def test_non_amount_scalar_fields_are_reported_separately():
    report = checker.check_ledger(
        {
            "prior_calls": 10,
            "new_cost_unknown": False,
            "method": "peak estimate",
            "approved_total_usd": 3,
        }
    )
    assert report["non_amount_fields"] == [
        {"path": "prior_calls", "value": 10},
        {"path": "new_cost_unknown", "value": False},
        {"path": "method", "value": "peak estimate"},
    ]


def test_check_path_is_read_only_and_records_sha256(tmp_path):
    ledger = {"approved_total_usd": 3, "prior_calls": 4}
    path = tmp_path / "budget-ledger.json"
    path.write_text(json.dumps(ledger), encoding="utf-8")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    report = checker.check_path(path)
    after = hashlib.sha256(path.read_bytes()).hexdigest()
    assert before == after
    assert report["sha256"] == before
    assert report["role_field_counts"] == {"budget_cap": 1}


def test_check_path_reports_parse_error_without_raising(tmp_path):
    path = tmp_path / "budget-ledger.json"
    path.write_text("{not json", encoding="utf-8")
    report = checker.check_path(path)
    assert report["parse_error"] is not None
    assert report["amount_fields"] == {}


def test_scan_root_on_synthetic_tree(tmp_path):
    first = tmp_path / "alpha-20261130"
    second = tmp_path / "beta-20261130"
    first.mkdir()
    second.mkdir()
    (first / "budget-ledger.json").write_text(
        json.dumps({"approved_total_usd": 3}), encoding="utf-8"
    )
    (second / "budget-ledger.json").write_text(
        json.dumps({"batch_ceiling_usd": 0.5}), encoding="utf-8"
    )
    (second / "other.json").write_text("{}", encoding="utf-8")
    reports = checker.scan_root(tmp_path)
    assert [r["path"].replace("\\", "/").split("/")[-2] for r in reports] == [
        "alpha-20261130",
        "beta-20261130",
    ]
    assert reports[0]["role_field_counts"] == {"budget_cap": 1}
    assert reports[1]["role_field_counts"] == {"batch_ceiling": 1}


def test_repo_ledgers_frozen_baseline():
    # 冻结验收：仓库 15 个 budget-ledger.json 全部可解析，135 个金额字段全部在
    # Schema 内，无 Schema 外字段。
    reports = checker.scan_root(checker.ROOT / "docs" / "engineering-delivery")
    assert len(reports) == 15
    total_amount_fields = 0
    for report in reports:
        assert report["parse_error"] is None, report["path"]
        assert report["out_of_schema_fields"] == [], report["path"]
        assert report["sha256"], report["path"]
        total_amount_fields += len(report["amount_fields"])
    assert total_amount_fields == 135
