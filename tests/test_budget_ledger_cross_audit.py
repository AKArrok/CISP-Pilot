"""Cross-ledger budget field inventory audit; read-only over budget-ledger.json files."""
import hashlib
import json

import pytest

from scripts.budget_ledger_cross_audit import audit_ledger, cross_audit


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.fixture
def heterogeneous_ledgers(tmp_path):
    """Three ledgers with different field names, USD/CNY mixing and old unknown reserves."""
    delivery = tmp_path / "docs" / "engineering-delivery"
    old_style = delivery / "cisp-recall-20261116"
    batch_style = delivery / "nist-mixed-quality-20261104"
    cny_style = delivery / "cisp-coverage-20261128"
    for directory in (old_style, batch_style, cny_style):
        directory.mkdir(parents=True)
    write_json(old_style / "budget-ledger.json", {
        "total_budget_usd": 3,
        "previous_accounted_including_unknown_reservations_usd": 1.8200708,
        "initial_estimate_usd": 0.0051366,
        "new_cost_unknown": False,
        "old_unknown_reservations_released": False,
        "accounted_with_reservations_usd": 1.8578513,
        "remaining_usd": 1.1421487,
        "note": "Conservative peak token-price estimate, not provider bill",
        "unfrozen_new_field": {"mystery_amount": 1.5},
    })
    write_json(batch_style / "budget-ledger.json", {
        "approved_total_usd": 3,
        "anchor_known_estimate_usd": 0.2726898,
        "batches": [
            {"batch": "public-translation", "calls": 22, "known_estimate_usd": 0.0060228,
             "unknown_charge": False},
            {"batch": "mixed-baseline", "calls": 8, "known_estimate_usd": 0.0045564,
             "unknown_charge": False},
        ],
        "cumulative_known_estimate_usd": 0.5732733,
        "unknown_current_charge": False,
        "cost_basis": "peak cache-miss conservative estimate, not provider invoice",
    })
    write_json(cny_style / "budget-ledger.json", {
        "budget_total_usd": 3,
        "new_estimate_usd": 0.2626944,
        "new_peak_uncached_estimate_cny": 1.751296,
        "accounted_with_reservations_usd": 2.2571897,
        "estimate_cny": 0.517352,
        "max_cny": 2.72,
    })
    return delivery


def test_audit_ledger_parses_known_amounts_and_flags_unparsed(heterogeneous_ledgers):
    ledger = heterogeneous_ledgers / "cisp-recall-20261116" / "budget-ledger.json"
    result = audit_ledger(ledger)
    assert result["path"].endswith("cisp-recall-20261116/budget-ledger.json")
    assert result["sha256"] == hashlib.sha256(ledger.read_bytes()).hexdigest()
    amounts = result["amount_fields"]
    assert amounts["total_budget_usd"] == {"value": 3, "currency": "USD", "role": "budget_cap"}
    assert amounts["accounted_with_reservations_usd"] == {
        "value": 1.8578513, "currency": "USD", "role": "accounted_with_reservations"}
    assert amounts["remaining_usd"] == {"value": 1.1421487, "currency": "USD", "role": "remaining"}
    assert amounts["initial_estimate_usd"] == {
        "value": 0.0051366, "currency": "USD", "role": "estimate"}
    assert amounts["previous_accounted_including_unknown_reservations_usd"] == {
        "value": 1.8200708, "currency": "USD", "role": "accounted_with_reservations"}
    assert result["parsed_amount_count"] == 5
    # call counters and the unclassifiable nested numeric are flagged, not guessed
    assert result["unparsed_fields"] == [
        {"path": "/unfrozen_new_field/mystery_amount", "value": 1.5, "reason": "unknown_field"}]
    assert result["unknown_flags"] == {"new_cost_unknown": False,
                                        "old_unknown_reservations_released": False}
    assert result["reservations_usd"] == []  # no old unknown reservation amount here


def test_audit_ledger_classifies_estimate_known_and_reservation(heterogeneous_ledgers):
    batch = audit_ledger(heterogeneous_ledgers / "nist-mixed-quality-20261104" / "budget-ledger.json")
    roles = {name: meta["role"] for name, meta in batch["amount_fields"].items()}
    assert roles["anchor_known_estimate_usd"] == "known_estimate"
    assert roles["cumulative_known_estimate_usd"] == "known_estimate"
    assert roles["approved_total_usd"] == "budget_cap"
    # batch entries are reachable with their list index in the path
    assert batch["amount_fields"]["batches/0/known_estimate_usd"] == {
        "value": 0.0060228, "currency": "USD", "role": "known_estimate"}
    assert batch["parsed_amount_count"] == 5
    # call counters under batch entries are flagged, not guessed
    assert batch["unparsed_fields"] == [
        {"path": "/batches/0/calls", "value": 22, "reason": "unknown_field"},
        {"path": "/batches/1/calls", "value": 8, "reason": "unknown_field"}]
    assert batch["unknown_flags"]["unknown_current_charge"] is False


def test_audit_ledger_detects_cny_and_mixed_currency(heterogeneous_ledgers):
    mixed = audit_ledger(heterogeneous_ledgers / "cisp-coverage-20261128" / "budget-ledger.json")
    currencies = {meta["currency"] for meta in mixed["amount_fields"].values()}
    assert currencies == {"USD", "CNY"}
    assert mixed["amount_fields"]["new_peak_uncached_estimate_cny"] == {
        "value": 1.751296, "currency": "CNY", "role": "estimate"}
    assert mixed["amount_fields"]["max_cny"] == {
        "value": 2.72, "currency": "CNY", "role": "batch_ceiling"}
    assert mixed["currency_mix"] == "mixed_usd_cny"


def test_cross_audit_summarizes_repository_wide(heterogeneous_ledgers):
    summary = cross_audit(heterogeneous_ledgers)
    assert summary["ledger_count"] == 3
    assert len(summary["ledgers"]) == 3
    assert summary["currency_mix_counts"] == {"usd_only": 2, "cny_only": 0, "mixed_usd_cny": 1}
    fields = set(summary["field_names"])
    assert {"total_budget_usd", "accounted_with_reservations_usd", "known_estimate_usd",
            "new_peak_uncached_estimate_cny", "max_cny"} <= fields
    # role taxonomy is reported for the whole repository
    assert "estimate" in summary["roles"]
    assert "known_estimate" in summary["roles"]
    assert "accounted_with_reservations" in summary["roles"]
    # unparsed fields survive into the summary so nothing is silently guessed
    unparsed = summary["unparsed_fields_total"]
    assert unparsed == 1 + 2  # recall nested unknown + NIST batch call counters
    assert summary["sha256_by_ledger"]["cisp-recall-20261116/budget-ledger.json"]


def test_cross_audit_roles_include_reservation_after_old_unknown(heterogeneous_ledgers):
    delivery = tmp_ledger_with_old_unknown(heterogeneous_ledgers)
    summary = cross_audit(delivery)
    # the dedicated old-unknown reservation role only appears once such a ledger exists
    assert "reservation" in summary["roles"]


def test_cross_audit_reports_reservation_semantics(heterogeneous_ledgers):
    delivery = tmp_ledger_with_old_unknown(heterogeneous_ledgers)
    summary = cross_audit(delivery)
    reservations = summary["old_unknown_reservations"]
    assert reservations == [
        {"ledger": "concise-regression-20261110/budget-ledger.json",
         "field": "old_unknown_reservation_usd", "value": 0.0656585, "currency": "USD",
         "released": None}]
    concise = next(item for item in summary["ledgers"]
                  if item["path"].endswith("concise-regression-20261110/budget-ledger.json"))
    assert concise["reservations_usd"] == [
        {"field": "old_unknown_reservation_usd", "value": 0.0656585, "currency": "USD"}]


def tmp_ledger_with_old_unknown(delivery):
    directory = delivery / "concise-regression-20261110"
    directory.mkdir(parents=True)
    write_json(directory / "budget-ledger.json", {
        "approved_total_usd": 3,
        "old_unknown_reservation_usd": 0.0656585,
        "prior_accounted_usd": 1.4449224,
        "known_estimate_usd": 1.5425331,
        "accounted_with_old_unknown_usd": 1.6081916,
        "remaining_usd": 1.3918084,
    })
    return delivery


def test_cross_audit_survives_broken_ledger(tmp_path):
    delivery = tmp_path / "docs" / "engineering-delivery"
    broken = delivery / "broken-20261130"
    broken.mkdir(parents=True)
    (broken / "budget-ledger.json").write_text("{not json", encoding="utf-8")
    summary = cross_audit(delivery)
    assert summary["ledger_count"] == 1
    entry = summary["ledgers"][0]
    assert entry["parse_error"].startswith("Invalid JSON")
    assert entry["amount_fields"] == {}
    assert entry["parsed_amount_count"] == 0


def test_cross_audit_skips_non_ledger_json(tmp_path):
    delivery = tmp_path / "docs" / "engineering-delivery"
    delivery.mkdir(parents=True)
    (delivery / "notes.json").write_text("{}", encoding="utf-8")
    summary = cross_audit(delivery)
    assert summary["ledger_count"] == 0
    assert summary["ledgers"] == []
