"""Check identical frozen prompts across rounds. Requires private artifacts locally."""
import json
from pathlib import Path

from agents.sources import citation_is_verifiable
from scripts.course_excerpt_answer import render_course_question_parts
from tests.eval_qa_verdict import PACKET, VERDICTS, judge_messages, load, replay, verdict

EXTRA = Path("data/evaluation/qa-adjacent-20261219")
REPEAT = Path("data/evaluation/qa-stability-20261219")


def read_reviews(folder):
    results = {}
    for i, request in enumerate(load(folder / "requests.json"), 1):
        key = request["id"]
        if key in results or request["body"] != load(folder / f"{i}-sent.json"):
            raise ValueError("Duplicate or changed request")
        response = load(folder / f"{i}-receipt.json")["choices"][0]
        outcome = verdict(response["message"]["content"])
        if response["finish_reason"] != "stop" or outcome is None:
            raise ValueError("Incomplete trial")
        results[key] = (request["body"], outcome)
    return results


def stability():
    base, added, second = map(read_reviews, (VERDICTS, EXTRA, REPEAT))
    first = {**base, **added}
    expected = set()
    variants = []
    for i, (case, cs, flags, answer) in enumerate(replay(), 1):
        if not flags.get("guarded"):
            continue
        expected.update([f"{i}-original", f"{i}-guarded"])
        raw = load(PACKET / f"{i}-receipt.json")["choices"][0]["message"]["content"]
        candidate = render_course_question_parts(raw, case["question"], cs, allow_qualified=True,
                                                 allow_explanation=True, guard_window=True, adjacent=True)
        if candidate != answer:
            key = f"{i}-adjacent"
            expected.add(key)
            if not citation_is_verifiable(candidate, cs) or added[key][0]["messages"] != judge_messages(
                    case["question"], cs, candidate):
                raise ValueError("Variant does not reproduce")
        variants.append(i)
    if set(second) != expected or not set(added) <= expected:
        raise ValueError("Incomplete replication")
    flips = []
    for key, (body, outcome) in second.items():
        if first[key][0] != body:
            raise ValueError("Changed prompt")
        if first[key][1]["strict"] != outcome["strict"]:
            flips.append(key)
    scores = []
    for trial in (first, second):
        record = {}
        for arm in ("original", "guarded", "adjacent"):
            passes = [trial.get(f"{i}-{arm}", trial[f"{i}-guarded"])[1]["strict"] for i in variants]
            record[arm] = sum(passes)
        scores.append(record)
    return dict(repeated=len(second), changed_questions=len(variants), flips=sorted(flips),
                strict_in_changed_subset=scores,
                paired={k: [first[k][1], second[k][1]] for k in sorted(second)})


if __name__ == "__main__":
    print(json.dumps(stability(), indent=2))
