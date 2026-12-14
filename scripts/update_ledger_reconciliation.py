"""Update ledger-reconciliation.json under the single unified CNY rate.

This is the repo-tracked replacement for the data/-only inline copy
`data/evaluation/cisp-coverage-20261128/audit_closeout_ledger.py`, which
recomputed CNY fields with the mixed inline expression ``usd * 20 / 3``.
That data/ script stays untouched (data/ is read-only); every future ledger
update should use THIS script so all CNY fields come from the one constant
in scripts/ledger_cny.py.

Only forward updates: existing batch records and historical CNY fields are
preserved verbatim (the ~8.9e-6 CNY mixed-rate residual in the recorded
33-batch ledger is kept as an audit fact, not rewritten). New batches are
appended by the caller before invoking this roll-up, and the CNY fields are
recomputed from the full USD composition under the single rate.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.ledger_cny import cny_rounded, sum_usd, total_usd_to_cny, usd_to_cny

TEN_CNY = Decimal("10")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def recompute_cny_fields(ledger: dict) -> dict:
    """Recompute the ledger's CNY roll-up fields from its USD composition.

    Returns the field updates without mutating the input ledger. All USD
    batch estimates (plus the incident reservation USD when present) are
    summed in Decimal and converted ONCE with the single CNY_PER_USD rate.
    """
    batches = ledger.get("batches", [])
    components = [Decimal(batch["peak_uncached_estimate_usd"]) for batch in batches]
    reservation_usd = None
    incident = ledger.get("unexpected_route")
    if incident and incident.get("conservative_reservation_usd") is not None:
        reservation_usd = Decimal(incident["conservative_reservation_usd"])
        components.append(reservation_usd)

    for pending in ledger.get("unconfirmed_requests", []):
        amount = Decimal(pending["reservation_usd"])
        if not amount.is_finite() or amount <= 0:
            raise ValueError("Invalid pending reservation")
        components.append(amount)

    peak_usd = sum_usd(batch["peak_uncached_estimate_usd"] for batch in batches)
    peak_cny = usd_to_cny(peak_usd)
    total_cny = total_usd_to_cny(components)
    return {
        "peak_uncached_estimate_usd": str(peak_usd),
        "peak_uncached_estimate_cny": str(cny_rounded(peak_cny)),
        "known_estimates_plus_reservation_cny": str(cny_rounded(total_cny)),
        "ten_cny_minus_estimates_and_reservation": str(cny_rounded(TEN_CNY - total_cny)),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "ledger", type=Path, help="path to ledger-reconciliation.json (read-modify-write)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the recomputed fields without writing the ledger",
    )
    args = parser.parse_args(argv)

    ledger_path: Path = args.ledger
    updates = recompute_cny_fields(read(ledger_path))
    if args.dry_run:
        print(json.dumps(updates, indent=2))
        return
    ledger = read(ledger_path)
    ledger.update(updates)
    ledger_path.write_text(
        json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(updates, indent=2))


if __name__ == "__main__":
    main()
