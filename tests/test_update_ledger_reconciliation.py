"""Forward-update behavior of scripts/update_ledger_reconciliation.py.

The writer must (a) never touch existing batch records or historical CNY
fields, (b) recompute the CNY roll-up from the summed USD composition under
the single 6.6667 rate, and (c) after a future batch is appended, leave
zero residual between the recomputed total and a single-rate recomputation
of the same composition (no further mixed-rate drift).
"""

import copy
import json
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.ledger_cny import cny_rounded, total_usd_to_cny
from scripts.update_ledger_reconciliation import main as update_main
from scripts.update_ledger_reconciliation import recompute_cny_fields

WORKSPACE = Path(__file__).resolve().parents[1]


def test_unknown_http_charge_reserves_once_without_inflating_receipts(ledger_snapshot):
    initial = recompute_cny_fields(ledger_snapshot)
    ledger_snapshot["unconfirmed_requests"] = [{"reservation_usd": "0.0075576"}]
    updated = recompute_cny_fields(ledger_snapshot)
    assert updated["peak_uncached_estimate_usd"] == initial["peak_uncached_estimate_usd"]
    field = "known_estimates_plus_reservation_cny"
    assert abs(Decimal(updated[field]) - Decimal(initial[field]) - Decimal("0.05038425")) < Decimal("1e-7")
    ledger_snapshot["unconfirmed_requests"][0]["reservation_usd"] = "-1"
    with pytest.raises(ValueError, match="Invalid pending reservation"):
        recompute_cny_fields(ledger_snapshot)


REAL_LEDGER = WORKSPACE / (
    "data/evaluation/cisp-coverage-20261128/final-closeout-20261130/ledger-reconciliation.json"
)


@pytest.fixture
def ledger_snapshot():
    """A minimal ledger shaped like the real 33-batch closeout ledger."""
    return {
        "scope": "Coverage ledger since 20261128 only.",
        "batches": [
            {
                "name": "acceptance-real-original-20",
                "receipts": 80,
                "prompt_tokens": 97587,
                "completion_tokens": 11868,
                "peak_uncached_estimate_usd": "0.0435177",
            },
            {
                "name": "anchor-open-run",
                "receipts": 8,
                "prompt_tokens": 4507,
                "completion_tokens": 604,
                "peak_uncached_estimate_usd": "0.0020769",
            },
        ],
        "distinct_receipts": 88,
        "unknown_in_this_scope": 0,
        "historical_accounted_with_reservations_usd": "2.2571897",
        "peak_uncached_estimate_usd": "0.0455946",
        "peak_uncached_estimate_cny": "0.3039651",  # deliberately stale/legacy
        "unexpected_route": {
            "case_id": "CISP-01-01",
            "charge_unknown": True,
            "conservative_reservation_usd": "0.0072576",
            "conservative_reservation_cny": "0.0483840",  # legacy 20/3-era value
        },
        "total_dispatches_including_unknown": 89,
        "unknown_after_incident": 1,
        "known_estimates_plus_reservation_cny": "0.3523491",  # legacy mixed value
        "ten_cny_minus_estimates_and_reservation": "9.6476509",
    }


def test_recompute_preserves_batches_and_historical_fields(ledger_snapshot):
    """Batch records, reservation USD, and the historical reservation CNY
    value stay byte-identical; only the roll-up CNY fields change."""
    before = copy.deepcopy(ledger_snapshot)
    updates = recompute_cny_fields(ledger_snapshot)
    # recompute_cny_fields must not mutate its input at all.
    assert ledger_snapshot == before
    for field in ("batches", "unexpected_route", "historical_accounted_with_reservations_usd"):
        assert updates.get(field) is None  # only roll-up fields are emitted


def test_recompute_uses_single_rate_sum_then_convert(ledger_snapshot):
    """Roll-up CNY equals (sum of all batch USD + reservation USD) x 6.6667,
    computed once — matching a single-rate recomputation exactly."""
    updates = recompute_cny_fields(ledger_snapshot)
    usd = [Decimal(b["peak_uncached_estimate_usd"]) for b in ledger_snapshot["batches"]]
    usd.append(Decimal("0.0072576"))
    expected_total = total_usd_to_cny(usd)
    assert Decimal(updates["known_estimates_plus_reservation_cny"]) == cny_rounded(expected_total)
    assert Decimal(updates["ten_cny_minus_estimates_and_reservation"]) == cny_rounded(
        Decimal("10") - expected_total
    )
    assert Decimal(updates["peak_uncached_estimate_cny"]) == cny_rounded(total_usd_to_cny(usd[:-1]))


def test_appended_future_batch_leaves_zero_residual(ledger_snapshot, tmp_path):
    """After appending a future batch (the only way history grows), the
    recomputed total still matches the single-rate recomputation of the
    same composition with exactly zero residual — no drift accumulation."""
    ledger = copy.deepcopy(ledger_snapshot)
    future = {
        "name": "future-batch-20261207",
        "receipts": 4,
        "prompt_tokens": 4714,
        "completion_tokens": 381,
        "peak_uncached_estimate_usd": "0.0018714",
    }
    ledger["batches"].append(future)
    updates = recompute_cny_fields(ledger)
    recomputed = Decimal(updates["known_estimates_plus_reservation_cny"])
    usd = [Decimal(b["peak_uncached_estimate_usd"]) for b in ledger["batches"]]
    usd.append(Decimal("0.0072576"))
    assert recomputed == cny_rounded(total_usd_to_cny(usd))
    assert recomputed - cny_rounded(total_usd_to_cny(usd)) == 0


def test_main_dry_run_does_not_write(ledger_snapshot, tmp_path, capsys):
    """--dry-run prints the recomputed fields and leaves the file untouched."""
    path = tmp_path / "ledger-reconciliation.json"
    path.write_text(json.dumps(ledger_snapshot, indent=2), encoding="utf-8")
    original = path.read_text(encoding="utf-8")
    update_main([str(path), "--dry-run"])
    assert path.read_text(encoding="utf-8") == original
    printed = json.loads(capsys.readouterr().out)
    assert Decimal(printed["peak_uncached_estimate_usd"]) == Decimal("0.0455946")


def test_main_write_updates_only_rollup_fields(ledger_snapshot, tmp_path):
    """A real write updates only the four roll-up fields; every batch record
    and the incident block are preserved verbatim."""
    path = tmp_path / "ledger-reconciliation.json"
    path.write_text(json.dumps(ledger_snapshot, indent=2), encoding="utf-8")
    update_main([str(path)])
    updated = json.loads(path.read_text(encoding="utf-8"))
    assert updated["batches"] == ledger_snapshot["batches"]
    assert updated["unexpected_route"] == ledger_snapshot["unexpected_route"]
    assert updated["known_estimates_plus_reservation_cny"] == str(
        cny_rounded(
            total_usd_to_cny([Decimal("0.0435177"), Decimal("0.0020769"), Decimal("0.0072576")])
        )
    )


@pytest.mark.skipif(not REAL_LEDGER.exists(), reason="real read-only ledger not present")
def test_real_ledger_forward_correction_is_8_9e_minus_6():
    """Against the real recorded ledger (read-only, NOT rewritten): the
    recomputed unified total differs from the recorded mixed total by the
    documented 8.9e-6 CNY residual, and the recorded peak CNY is confirmed
    to already follow the 6.6667 rate."""
    ledger = json.loads(REAL_LEDGER.read_text(encoding="utf-8"))
    updates = recompute_cny_fields(ledger)
    assert updates["peak_uncached_estimate_usd"] == "0.2965320"
    assert Decimal(updates["peak_uncached_estimate_cny"]) == Decimal("1.9768899")
    assert Decimal(updates["known_estimates_plus_reservation_cny"]) == Decimal("2.0252741")
    assert Decimal(updates["known_estimates_plus_reservation_cny"]) - Decimal(
        ledger["known_estimates_plus_reservation_cny"]
    ) == Decimal("8.9E-6")
    assert Decimal(updates["ten_cny_minus_estimates_and_reservation"]) == Decimal("7.9747259")
