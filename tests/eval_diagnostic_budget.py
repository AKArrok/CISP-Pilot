"""Compare early diagnostic decisions on paired response tapes. No database or LLM."""

from collections import Counter
from hashlib import sha256
import json
from math import sqrt
from statistics import mean, stdev

from domains import DOMAINS
from quiz.diagnosis import _domain_stats
from tests.eval_diagnostic_policy import Bank, replay, student

POLICIES = ("random", "errors", "accuracy", "beta", "variance", "current", "budget", "permuted")
BUDGETS = range(6, 13)


def first_sustained(curve):
    if len(curve) != len(BUDGETS):
        raise ValueError("Incomplete curve")
    first = None
    for budget, row in reversed(list(zip(BUDGETS, curve, strict=True))):
        if row["recall"] < 0.5 or row["false_positive_rate"] > 0.1:
            break
        first = {"cap": budget, "questions": row["questions"]}
    return first


def interval(paired):
    m = mean(paired)
    half = 1.96 * stdev(paired) / sqrt(len(paired))
    return [round(x, 6) for x in (m - half, m, m + half)]


def trace(policy, seed, selected, outcomes, bank):
    # The simulator uses a separate identifier, never derived from observed scores.
    permuted = policy == "permuted"
    sid = sha256(f"cohort/{seed}".encode()).hexdigest() if permuted else None
    session, _ = replay(
        "budget" if permuted else policy, selected, outcomes, seed, bank, session_id=sid
    )
    return session["responses"]


def evaluate(noisy, wrong, seeds, policies=POLICIES):
    if not {"permuted", "budget"} <= set(policies):
        raise ValueError("Missing paired policies")
    bank = Bank()
    cases = [(seed, *student(seed, noisy)) for seed in seeds]
    report = {}
    paired = {}
    for policy in policies:
        totals = [Counter() for _ in BUDGETS]
        bins = [[0.0] * 10 for _ in BUDGETS]
        opportunities, covered = Counter(), Counter()
        final = []
        for seed, order, outcomes in cases:
            weak = set(order[:2])
            opportunities.update(weak)
            responses = trace(policy, seed, order[wrong : wrong + 2], outcomes, bank)
            stats = {d: _domain_stats([], d) for d in DOMAINS}
            for j, cap in enumerate(BUDGETS):
                prefix = responses[:cap]
                # Freeze an early stop at its last state. No extra answers are imputed.
                changed = DOMAINS if j == 0 else {r["domain"] for r in responses[cap - 1 : cap]}
                for d in changed:
                    stats[d] = _domain_stats(prefix, d)
                hits = false = 0
                for d, row in stats.items():
                    if row["weak"]:
                        if d in weak:
                            hits += 1
                        else:
                            false += 1
                    prediction = row["mastery"] if row["attempts"] else 0.5
                    residual = prediction - outcomes[d][-1]
                    totals[j]["brier"] += residual**2
                    bins[j][int(10 * prediction)] += residual
                totals[j].update(hits=hits, false=false, questions=len(prefix))
            covered.update(d for d in weak if stats[d]["attempts"] >= 2)
            final.append((hits / 2, false / 8, len(responses)))
        if policy in ("budget", "permuted"):
            paired[policy] = final
        n = len(cases)
        curve = [
            dict(
                recall=t["hits"] / (2 * n),
                false_positive_rate=t["false"] / (8 * n),
                questions=t["questions"] / n,
                brier=round(t["brier"] / (10 * n), 6),
                ece=round(sum(map(abs, b)) / (10 * n), 6),
            )
            for t, b in zip(totals, bins, strict=True)
        ]
        rates = [covered[d] / opportunities[d] for d in DOMAINS if opportunities[d]]
        report[policy] = dict(
            curve=curve,
            sustained=first_sustained(curve),
            opportunities=[opportunities[d] for d in DOMAINS],
            covered=[covered[d] for d in DOMAINS],
            spread=round(max(rates) - min(rates), 6),
        )
    diffs = [
        [x - y for x, y in zip(a, b, strict=True)]
        for a, b in zip(paired["permuted"], paired["budget"], strict=True)
    ]
    report["differences"] = {
        k: interval(values)
        for k, values in zip(
            ("recall", "false_positive_rate", "questions"), zip(*diffs, strict=True), strict=True
        )
    }
    return report


def accepted(data):
    for group in data.values():
        delta = group["differences"]
        if (
            delta["recall"][0] < -0.03
            or delta["false_positive_rate"][2] > 0.015
            or delta["questions"][1] > 0.25
            or (group["wrong"] == 2 and group["permuted"]["spread"] > group["budget"]["spread"] / 2)
        ):
            return False
    return True


def experiment(confirm=False):
    start, stop, policies = (
        (7200, 11200, ("budget", "permuted")) if confirm else (6200, 7200, POLICIES)
    )
    groups = {
        f"noisy={n},wrong={w}": dict(
            noisy=n, wrong=w, **evaluate(n, w, range(start, stop), policies)
        )
        for n in (False, True)
        for w in (0, 1, 2)
    }
    return dict(start=start, stop=stop, groups=groups, passed=accepted(groups))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", action="store_true")
    print(json.dumps(experiment(parser.parse_args().confirm), indent=2))
