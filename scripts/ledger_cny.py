"""Single unified CNY conversion for the CISP cost ledger.

Background: ledger-reconciliation.json historically mixed two CNY rates —
older entries were computed at 20/3 = 6.66667 while newer batch entries use
6.6667. The recorded `known_estimates_plus_reservation_cny` summed values
produced under both rates, so it drifted from the single-rate recomputation
of the same USD total by ~8.9e-6 CNY (documented in
docs/engineering-delivery/parallel-sprint-20261130/VERDICT.md and
docs/engineering-delivery/project-closeout-20261206/README.md).

This module is the ONLY sanctioned CNY conversion path for future ledger
updates. Key invariants:

- CNY_PER_USD = Decimal("6.6667") is the sole rate constant. It matches the
  budget guardrail declarations (e.g. budget_usd=0.108 ↔ 0.72 CNY,
  budget_usd=0.045 ↔ 0.30 CNY batch caps in freeze-prep/dispatch records).
  Changing it requires explicit user approval.
- Convert ONCE from the summed USD total; never add CNY amounts that were
  converted from different-rate eras.
- All arithmetic uses Decimal; floats are never involved.
- Historical residual (~8.9e-6 CNY) in the existing 33-batch ledger is
  PRESERVED AS AN AUDIT FACT: this module never rewrites history; it only
  governs future batches.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable, Union

# The single ledger-wide CNY conversion rate. Change requires user approval.
CNY_PER_USD = Decimal("6.6667")

Amount = Union[Decimal, str, int]

__all__ = [
    "CNY_PER_USD",
    "usd_to_cny",
    "sum_usd",
    "total_usd_to_cny",
    "cny_rounded",
    "mixed_rate_residual_cny",
]


def usd_to_cny(amount_usd: Amount) -> Decimal:
    """Convert a single USD amount to CNY using the sole ledger rate.

    Accepts Decimal, int, or a decimal string (e.g. "0.2965320"); rejects
    float to avoid binary-float contamination of ledger arithmetic.
    """
    if isinstance(amount_usd, float):
        raise TypeError("float amounts are not allowed in ledger arithmetic; pass Decimal or str")
    return Decimal(amount_usd) * CNY_PER_USD


def sum_usd(amounts: Iterable[Amount]) -> Decimal:
    """Sum USD amounts in Decimal; floats rejected for the same reason."""
    total = Decimal(0)
    for amount in amounts:
        if isinstance(amount, float):
            raise TypeError(
                "float amounts are not allowed in ledger arithmetic; pass Decimal or str"
            )
        total += Decimal(amount)
    return total


def total_usd_to_cny(amounts: Iterable[Amount]) -> Decimal:
    """Sum USD amounts, then convert ONCE with the single rate.

    This is the core fix: converting after summing guarantees that any set of
    USD components reconciles exactly with the single CNY total (residual 0),
    unlike the historical pattern of adding per-era CNY values.
    """
    return usd_to_cny(sum_usd(amounts))


def cny_rounded(amount_cny: Decimal, places: int = 7) -> Decimal:
    """Quantize a CNY amount to the ledger's 7-decimal presentation."""
    exponent = Decimal(1).scaleb(-places)
    return amount_cny.quantize(exponent)


def mixed_rate_residual_cny(legacy_cny_total: Amount, usd_components: Iterable[Amount]) -> Decimal:
    """Residual between a legacy (possibly mixed-rate) CNY total and the
    unified single-rate recomputation of the same USD components.

    Used to pin the historical ~8.9e-6 CNY residual as an audit fact without
    rewriting it: a positive value means the unified recomputation is larger.
    """
    return total_usd_to_cny(usd_components) - Decimal(legacy_cny_total)
