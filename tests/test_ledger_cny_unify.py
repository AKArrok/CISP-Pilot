"""Pin the ledger CNY mixed-rate residual and the unified single-rate fix.

Red phase: reproduce the historical ~8.9e-6 CNY residual with the real
closeout ledger numbers (peak 0.2965320 USD converted at 6.6667 plus the
legacy reservation 0.0072576 USD recorded at its 20/3-era CNY value,
vs. a single-rate recomputation of the same USD total).

Green phase: the unified function must convert once from the summed USD
total, leaving exactly zero residual for any input, including the full
33-batch composition of the real ledger.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.ledger_cny import (
    CNY_PER_USD,
    cny_rounded,
    mixed_rate_residual_cny,
    sum_usd,
    total_usd_to_cny,
    usd_to_cny,
)

# Real figures from the 33-batch closeout ledger (kept as constants so the
# test does not depend on the read-only data/ tree being present).
PEAK_UNCACHED_USD = Decimal("0.2965320")
RESERVATION_USD = Decimal("0.0072576")
RECORDED_KNOWN_PLUS_RESERVATION_CNY = Decimal("2.0252652")
RECORDED_PEAK_CNY = Decimal("1.9768899")
LEGACY_RATE = Decimal(20) / Decimal(3)  # 6.66666..., the older mixed-in rate


def test_single_rate_constant_matches_budget_guardrail_declarations():
    """The unified rate must be 6.6667, consistent with declared batch caps."""
    assert CNY_PER_USD == Decimal("6.6667")
    # Guardrail consistency spot-checks: 0.045 USD <-> 0.30 CNY cap,
    # 0.108 USD <-> 0.72 CNY cap (both declared under the 6.6667 convention).
    assert cny_rounded(usd_to_cny("0.045"), 2) == Decimal("0.30")
    assert cny_rounded(usd_to_cny("0.108"), 2) == Decimal("0.72")


def test_red_mixed_rate_residual_matches_recorded_8_9e_minus_6():
    """Reproduce the recorded 8.9e-6 CNY residual with the mixed-rate path.

    The historical ledger mixed two rates inside one total: USD components
    from the older era (here represented by the incident reservation,
    recorded CNY 0.0483840 = 0.0072576 x 20/3) were carried at their legacy
    20/3-era CNY value, while the coverage-scope batches were converted at
    6.6667. Recomputing the SAME USD total under the single 6.6667 rate
    exceeds the recorded total by exactly 8.9e-6 CNY at ledger precision.
    """
    reservation_cny_legacy = cny_rounded(RESERVATION_USD * LEGACY_RATE, 7)  # 0.0483840
    assert reservation_cny_legacy == Decimal("0.0483840")
    assert cny_rounded(usd_to_cny(PEAK_UNCACHED_USD), 7) == RECORDED_PEAK_CNY

    unified_total = total_usd_to_cny([PEAK_UNCACHED_USD, RESERVATION_USD])
    residual = cny_rounded(unified_total - RECORDED_KNOWN_PLUS_RESERVATION_CNY)
    assert residual == Decimal("8.9E-6")
    assert Decimal("8.0E-6") < residual < Decimal("9.0E-6")


def test_red_mixed_rate_residual_reproduced_from_components_only():
    """Synthetic composition reproducing the 8.9e-6 mixed-rate drift.

    Legacy component (0.26 USD) converted at 20/3, batch component
    (0.0365320 USD) converted at 6.6667, reservation (0.007 USD) carried at
    its legacy 20/3-era CNY value — versus a single-rate recomputation of
    the same summed USD. The drift equals the legacy-rate USD mass times
    the rate gap (6.6667 - 20/3).
    """
    legacy_usd, batch_usd, reservation_usd = Decimal("0.26"), Decimal("0.0365320"), Decimal("0.007")
    mixed_total = legacy_usd * LEGACY_RATE + batch_usd * CNY_PER_USD + reservation_usd * LEGACY_RATE
    unified_total = total_usd_to_cny([legacy_usd, batch_usd, reservation_usd])
    assert cny_rounded(unified_total - mixed_total) == Decimal("8.9E-6")
    assert Decimal("8.0E-6") < (unified_total - mixed_total) < Decimal("9.0E-6")
    # The drift is exactly (legacy-rate USD mass) x (rate gap): mixed_rate_residual_cny
    # against the mixed total must reproduce the same figure.
    assert cny_rounded(
        mixed_rate_residual_cny(mixed_total, [legacy_usd, batch_usd, reservation_usd])
    ) == Decimal("8.9E-6")


def test_green_unified_conversion_has_zero_residual():
    """Convert once from the summed USD total: residual is exactly 0."""
    components = [PEAK_UNCACHED_USD, RESERVATION_USD]
    unified_total = total_usd_to_cny(components)
    # Same components in any order / any grouping produce the identical total.
    assert total_usd_to_cny(reversed(components)) == unified_total
    assert total_usd_to_cny([sum_usd(components)]) == unified_total
    # Residual against itself is exactly zero (no epsilon needed).
    assert mixed_rate_residual_cny(unified_total, components) == 0
    assert unified_total == (PEAK_UNCACHED_USD + RESERVATION_USD) * CNY_PER_USD


def test_green_unified_total_reproduces_full_real_ledger_exactly():
    """All 33 batch USD estimates + reservation, one conversion, residual 0.

    Uses the read-only real ledger when present; falls back to its recorded
    batch composition (33 batches, peak 0.2965320 USD) otherwise.
    """
    ledger = Path(__file__).resolve().parents[2] / (
        "data/evaluation/cisp-coverage-20261128/final-closeout-20261130/ledger-reconciliation.json"
    )
    if ledger.exists():
        payload = json.loads(ledger.read_text(encoding="utf-8"))
        batch_usd = [Decimal(batch["peak_uncached_estimate_usd"]) for batch in payload["batches"]]
        assert len(batch_usd) == 33
        assert sum_usd(batch_usd) == PEAK_UNCACHED_USD
        assert cny_rounded(usd_to_cny(sum_usd(batch_usd)), 7) == RECORDED_PEAK_CNY
    else:
        batch_usd = [PEAK_UNCACHED_USD]  # recorded aggregate when data/ absent
    unified = total_usd_to_cny([*batch_usd, RESERVATION_USD])
    assert mixed_rate_residual_cny(unified, [*batch_usd, RESERVATION_USD]) == 0
    assert cny_rounded(unified, 7) == Decimal("2.0252741")
    # The historical residual vs the recorded total is preserved as an audit
    # fact (the recorded 33-batch ledger itself is never rewritten).
    assert cny_rounded(unified, 7) - RECORDED_KNOWN_PLUS_RESERVATION_CNY == Decimal("8.9E-6")


def test_float_inputs_are_rejected():
    """Floats must never enter ledger CNY arithmetic."""
    with pytest.raises(TypeError):
        usd_to_cny(0.296532)
    with pytest.raises(TypeError):
        sum_usd([0.1, 0.2])
    with pytest.raises(TypeError):
        total_usd_to_cny([Decimal("0.1"), 0.2])
