"""Paired, single-domain FSRS replay with an independent synthetic learner."""
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
import json
from math import sqrt
from random import Random
from statistics import mean, stdev

from fsrs import Card, Scheduler

from quiz.review import RATING_BY_CORRECT

ITEMS = 40
DAYS = 21
DAILY = 8
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
POLICIES = ("random", "wrong_first", "legacy_fsrs", "fsrs")


def probability(age_ratio, curve):
    retention = 2 ** (-age_ratio) if curve == "exponential" else 1 / (1 + age_ratio)
    return .25 + .70 * retention


def choose(policy, rng, cards, now, passed, last_ok, last, today):
    if policy == "random":
        return rng.randrange(ITEMS)
    if policy == "rotation":
        oldest = min(last)
        return rng.choice([i for i in range(ITEMS) if last[i] == oldest])
    if policy == "wrong_first":
        return rng.choice([i for i in range(ITEMS) if not last_ok[i]] or range(ITEMS))
    fresh = [i for i in range(ITEMS) if not passed[i]] or range(ITEMS)
    due = sorted((i for i, card in enumerate(cards) if card.due <= now),
                 key=lambda i: cards[i].due)[:20]
    if policy == "legacy_fsrs":
        due = [i for i in due if i in fresh]
    elif policy == "daily_fsrs":
        due = [i for i in due if i not in today]
        fresh = [i for i in fresh if i not in today] or [i for i in range(ITEMS) if i not in today]
    return rng.choice(due or fresh)


def simulate(seed, policy, curve, scale):
    rng = Random(seed)
    lives = [scale * rng.uniform(.6, 1.4) for _ in range(ITEMS)]
    # The nth attempt of a given item gets the same draw in each policy.
    draws = [Random(seed * ITEMS + i + 100000) for i in range(ITEMS)]
    picker = Random(seed + 50000)
    last_ok = [draw.random() < .95 for draw in draws]
    passed = last_ok.copy()
    last = [0.] * ITEMS
    counts = [0] * ITEMS
    scheduler = Scheduler(enable_fuzzing=False)
    cards = []
    if policy.endswith("fsrs"):
        for i in range(ITEMS):
            card, _ = scheduler.review_card(Card(card_id=i + 1, due=START),
                                             RATING_BY_CORRECT[last_ok[i]], START)
            cards.append(card)
    repeats = 0
    for day in range(1, DAYS + 1):
        today = set()
        for minute in range(DAILY):
            at = day + minute / 1440
            now = START + timedelta(days=day, minutes=minute)
            i = choose(policy, picker, cards, now, passed, last_ok, last, today)
            repeats += int(i in today)
            today.add(i)
            age = (at - last[i]) / lives[i]
            ok = draws[i].random() < probability(age, curve)
            lives[i] = min(90., lives[i] * (1 + (.8 if ok else .4) * min(age, 2)))
            counts[i] += 1
            passed[i] |= ok
            last_ok[i], last[i] = ok, at
            if cards:
                cards[i], _ = scheduler.review_card(cards[i], RATING_BY_CORRECT[ok], now)
    result = {"attempts": sum(counts), "same_day": repeats, "coverage": sum(n > 0 for n in counts) / ITEMS,
              "max_repeats": max(counts)}
    for gap in (7, 30):
        result[f"day_{gap}"] = mean(probability((DAYS + gap - last[i]) / lives[i], curve)
                                    for i in range(ITEMS))
    return result


def summarize(seeds, curve, scale, expanded=False):
    policies = POLICIES + ("rotation", "daily_fsrs") if expanded else POLICIES
    rows = {policy: [simulate(seed, policy, curve, scale) for seed in seeds] for policy in policies}
    summary = {p: {k: round(mean(row[k] for row in group), 6) for k in group[0]}
               for p, group in rows.items()}
    comparisons = [("fsrs", "legacy_fsrs", "paired")]
    if expanded:
        comparisons.extend([("rotation", "random", "rotation_vs_random"),
                            ("daily_fsrs", "fsrs", "daily_vs_fsrs")])
    for left, right, name in comparisons:
        for gap in ("day_7", "day_30"):
            differences = [a[gap] - b[gap] for a, b in zip(rows[left], rows[right], strict=True)]
            delta = mean(differences)
            width = 1.96 * stdev(differences) / sqrt(len(differences))
            summary[f"{name}_{gap}"] = [round(x, 6) for x in (delta, delta - width, delta + width)]
    return summary


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--expanded", action="store_true")
    parser.add_argument("--start", type=int, default=0)
    args = parser.parse_args()
    seeds = range(args.start, args.start + 200)
    print(json.dumps({"fsrs_version": version("fsrs"), "seeds": [seeds.start, seeds.stop - 1],
                      "groups": {f"{curve}_{scale}": summarize(seeds, curve, scale, args.expanded)
                                 for curve in ("exponential", "power") for scale in (2, 6)}}, indent=2))
