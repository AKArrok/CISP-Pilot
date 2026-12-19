"""Paired synthetic domain-selection experiment. No course assets or database."""
import json
import random
from statistics import mean

from domains import DOMAINS
from quiz.diagnosis import DEFAULT_MAX_QUESTIONS, _choose_domain, _domain_stats, _focus_domain, _should_stop

POLICIES = ("random", "errors", "accuracy", "beta", "variance", "current", "recheck",
            "expand", "bounded", "paired", "reserve", "verify", "budget")


class Bank:
    def __init__(self):
        self.items = {d: [{"id": f"{d}-{i}", "answer": "A"} for i in range(DEFAULT_MAX_QUESTIONS)]
                      for d in DOMAINS}

    def all(self, domain):
        return self.items[domain]


def student(seed, noisy):
    rng = random.Random(seed)
    order = rng.sample(DOMAINS, len(DOMAINS))
    weak = set(order[:2])
    outcomes = {}
    for d in DOMAINS:
        p = .25 if d in weak else .85
        outcomes[d] = []
        for _ in range(DEFAULT_MAX_QUESTIONS + 1):
            ability = p + rng.choice([-.15, .15])
            probability = .25 + .65 * ability if noisy else p
            outcomes[d].append(rng.random() < probability)
    return order, outcomes


def select(policy, session, bank, stats, rng):
    if policy == "budget":
        return _choose_domain(session, bank)
    if policy in ("expand", "bounded", "paired", "reserve", "verify"):
        first = session["responses"][:4]
        if len(first) == 4 and sum(r["correct"] for r in first) >= 3:
            if policy == "reserve":
                for row in first:
                    if not row["correct"] and stats[row["domain"]]["attempts"] < 4:
                        return row["domain"]
            controls = [d for d in DOMAINS if d not in session["selected_domains"]]
            for d in controls:
                n = stats[d]["attempts"]
                if n in (1, 2) and stats[d]["correct"] == n - 1:
                    return d
            count = sum(stats[d]["attempts"] for d in controls)
            if policy in ("bounded", "paired", "verify") and count >= 6:
                if policy == "verify":
                    return max(session["selected_domains"],
                               key=lambda d: sum(r["correct"] for r in first if r["domain"] == d))
                if policy == "paired":
                    return min(session["selected_domains"],
                               key=lambda d: sum(r["correct"] for r in first if r["domain"] == d))
                return min(session["selected_domains"], key=lambda d: stats[d]["attempts"])
            for d in controls:
                if not stats[d]["attempts"]:
                    return d
        return _focus_domain(session, bank)
    if policy in ("current", "recheck"):
        if policy == "recheck":
            for d, row in stats.items():
                if d not in session["selected_domains"] and row["attempts"] == 1 and not row["correct"]:
                    return d
        return _focus_domain(session, bank)
    order = rng.sample(DOMAINS, len(DOMAINS))
    if policy == "random":
        return order[0]

    def score(d):
        row = stats[d]
        n, c = row["attempts"], row["correct"]
        p = (c + 1) / (n + 2)
        return {"errors": n - c, "accuracy": -(c / n if n else .5),
                "beta": -p, "variance": p * (1 - p) / (n + 3)}[policy]

    return max(order, key=score)


def replay(policy, selected, outcomes, seed, bank, *, session_id=None):
    rng = random.Random(seed + 100000)
    session = {"responses": [], "question_ids": [], "selected_domains": selected,
               "max_questions": DEFAULT_MAX_QUESTIONS}
    if session_id is not None:
        session["id"] = session_id
        session["shuffle_controls"] = True
    stats = {d: _domain_stats([], d) for d in DOMAINS}
    for _ in range(DEFAULT_MAX_QUESTIONS):
        d = select(policy, session, bank, stats, rng)
        i = stats[d]["attempts"]
        session["question_ids"].append(bank.all(d)[i]["id"])
        session["responses"].append({"domain": d, "correct": outcomes[d][i]})
        stats[d] = _domain_stats(session["responses"], d)
        if _should_stop(session):
            break
    return session, stats


def evaluate(noisy, wrong, seeds, policies=POLICIES):
    bank = Bank()
    results = {}
    for policy in policies:
        hits, false, counts, errors = [], [], [], []
        bins = [[] for _ in range(10)]
        for seed in seeds:
            order, outcomes = student(seed, noisy)
            selected = order[wrong:wrong + 2]
            session, stats = replay(policy, selected, outcomes, seed, bank)
            counts.append(len(session["responses"]))
            for d, row in stats.items():
                (hits if d in order[:2] else false).append(row["weak"])
                p = row["mastery"] if row["attempts"] else .5
                residual = p - outcomes[d][-1]
                bins[int(10 * p)].append(residual)
                errors.append(residual ** 2)
        results[policy] = dict(recall=mean(hits), false_positive_rate=mean(false),
                               questions=mean(counts), brier=round(mean(errors), 5),
                               ece=round(sum(abs(sum(b)) for b in bins) / len(errors), 5))
    return results


def experiment(version):
    if version == 1:
        return {f"noisy={n},wrong={w}": evaluate(n, int(w) * 2, range(200), POLICIES[:7])
                for n in (False, True) for w in (False, True)}
    if version == 2:
        return {f"noisy={n},wrong_count={w}": evaluate(n, w, range(200, 1200), POLICIES[:8])
                for n in (False, True) for w in (0, 1, 2)}
    candidate = {3: "bounded", 4: "paired", 5: "reserve", 6: "verify", 7: "budget"}[version]
    return {f"start={start},noisy={n},wrong_count={w}":
            evaluate(n, w, range(start, start + 1000), ("current", candidate))
            for start in range(200, 200 + (version - 1) * 1000, 1000)
            for n in (False, True) for w in (0, 1, 2)}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--version", type=int, choices=range(1, 8), default=7)
    print(json.dumps(experiment(parser.parse_args().version), indent=2))
