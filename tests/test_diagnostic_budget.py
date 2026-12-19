from collections import Counter
import json
from pathlib import Path

from domains import DOMAINS
from quiz.diagnosis import _probe_domain
from tests.eval_diagnostic_budget import accepted, evaluate, first_sustained, trace
from tests.eval_diagnostic_policy import Bank, student, evaluate as original


def test_same_precision_requires_later_budgets_to_hold():
    good = dict(recall=0.5, false_positive_rate=0.1, questions=7.8)
    bad = dict(good, false_positive_rate=0.101)
    assert first_sustained([good] * 6 + [bad]) is None
    assert first_sustained([good, bad] + [good] * 5) == dict(cap=8, questions=7.8)


def test_fixed_order_bias_and_repeatability():
    selected = DOMAINS[:2]
    first = [_probe_domain(selected, [], session_id=str(i)) for i in range(100)]
    assert set(first) == set(DOMAINS[2:])
    for i, d in enumerate(first):
        assert _probe_domain(selected, [], session_id=str(i)) == d
        wrong = [dict(domain=d, correct=False)]
        assert _probe_domain(selected, wrong, session_id=str(i)) == d
        assert (
            _probe_domain(selected, wrong + [dict(domain=d, correct=True)], session_id=str(i)) == d
        )
        assert _probe_domain(selected, wrong * 2, session_id=str(i)) != d
    assert _probe_domain(selected, []) == DOMAINS[2]


def test_probe_never_reads_held_out_observation():
    order, tape = student(6400, True)
    changed = {d: values[:-1] + [not values[-1]] for d, values in tape.items()}
    for name in ("budget", "permuted"):
        args = (name, 6400, order[2:4])
        assert trace(*args, tape, Bank()) == trace(*args, changed, Bank())


def test_final_metrics_match_existing_evaluator():
    seeds = range(6200, 6230)
    policies = ("budget", "permuted")
    data = evaluate(True, 2, seeds, policies)
    base = original(True, 2, seeds, ["budget"])["budget"]
    result = data["budget"]["curve"][-1]
    for key in base:
        assert abs(base[key] - result[key]) < 0.000006
    assert sum(data["budget"]["opportunities"]) == 2 * len(seeds)
    assert data["budget"]["opportunities"] == data["permuted"]["opportunities"]
    counts = Counter()
    for seed in seeds:
        order, tape = student(seed, True)
        steps = trace("permuted", seed, order[2:4], tape, Bank())
        attempts = Counter(r["domain"] for r in steps)
        counts.update(d for d in order[:2] if attempts[d] >= 2)
    assert data["permuted"]["covered"] == [counts[d] for d in DOMAINS]


def test_both_cohorts_and_failure_remain_in_demo():
    base = (
        Path(__file__).resolve().parents[1]
        / "docs/engineering-delivery/diagnostic-coverage-20261220"
    )
    doc = (base / "diagnostic.html").read_text(encoding="utf8")
    blob = json.loads(doc.split('id="evidence">', 1)[1].split("</script>", 1)[0])
    assert blob["names"] == DOMAINS
    assert len(blob["rounds"]) == 2
    for index, filename in enumerate(("curves.json", "confirm.json")):
        data = json.loads((base / filename).read_bytes())
        assert data == blob["rounds"][index]
        assert len(data["groups"]) == 6
        assert data["passed"] is accepted(data["groups"]) is bool(index)
        for group in data["groups"].values():
            for policy in ("budget", "permuted"):
                row = group[policy]
                assert sum(row["opportunities"]) == 2 * (data["stop"] - data["start"])
                fractions = [
                    x / y for x, y in zip(row["covered"], row["opportunities"], strict=True)
                ]
                assert row["spread"] == round(max(fractions) - min(fractions), 6)
                assert row["sustained"] == first_sustained(row["curve"])
