import json

import pytest

from scripts.audit_receipt_sources import audit, digest


def test_followup_preserves_legacy_batches(tmp_path):
    base = tmp_path / "data/evaluation"
    legacy = base / "cisp-coverage-20261128/final-closeout-20261130"
    followup = base / "flash-20261215"
    legacy.mkdir(parents=True)
    followup.mkdir()
    prior = dict(batches=[], unexpected_route={"conservative_reservation_cny": "0.01"})
    raw = json.dumps(prior).encode()
    (legacy / "ledger-reconciliation.json").write_bytes(raw)
    response = dict(id="synthetic", usage=dict(prompt_tokens=1, completion_tokens=1))
    log = json.dumps(dict(response=response)).encode()
    (followup / "receipts.jsonl").write_bytes(log)
    batch = dict(raw_sha256=digest(log), receipts=1, peak_uncached_estimate_usd="0.0000015", **response["usage"])
    updated = dict(prior, parent_sha256=digest(raw), distinct_receipts=1, unknown_after_incident=1,
                   peak_uncached_estimate_usd="0.0000015", batches=[batch])
    target = followup / "ledger-reconciliation.json"
    target.write_text(json.dumps(updated))
    assert audit(tmp_path)["verified_unique_ids"] == 1
    updated["parent_sha256"] = "different"
    target.write_text(json.dumps(updated))
    with pytest.raises(ValueError, match="history mismatch"):
        audit(tmp_path)


def test_raw_and_sorted_json_and_duplicate_id(tmp_path):
    root = tmp_path / "data/evaluation/cisp-coverage-20261128"
    folder = root / "final-closeout-20261130"
    folder.mkdir(parents=True)
    ledger = dict(batches=[], distinct_receipts=2, peak_uncached_estimate_usd="0.000003",
                  unknown_after_incident=1, unexpected_route={"conservative_reservation_cny": "0.01"})
    for i in range(2):
        path = root / f"{i}-run/receipts.jsonl"
        path.parent.mkdir()
        usage = dict(prompt_tokens=1, completion_tokens=1)
        row = {"response": {"usage": usage, "id": str(i)}}
        path.write_bytes(json.dumps(row).encode())
        data = (json.dumps(row, sort_keys=True) + "\n").encode() if i else path.read_bytes()
        ledger["batches"].append(dict(receipts=1, raw_sha256=digest(data),
                                      peak_uncached_estimate_usd="0.0000015", **usage))
    file = folder / "ledger-reconciliation.json"
    file.write_text(json.dumps(ledger))
    assert audit(tmp_path)["verified_by_method"] == {"raw": 1, "sorted_json": 1}
    row["response"]["id"] = "0"
    path.write_bytes((json.dumps(row, sort_keys=True) + "\n").encode())
    ledger["batches"][1]["raw_sha256"] = digest(path.read_bytes())
    file.write_text(json.dumps(ledger))
    with pytest.raises(ValueError, match="duplicate receipt"):
        audit(tmp_path)
