"""Re-score published anonymous verdicts on synthetic labels, without API access."""
import json
from pathlib import Path

REPORT = Path("docs/engineering-delivery/flash-retention-20261215")
FIXTURES = Path("tests/fixtures")
CLAIM_CHECK = "把回答中每一项可核实的主张分别与证据核对，包括核心答案以外的补充、括号、评价和背景。任何一项客观断言无依据都判 fail，在 issues 中逐字指出。明确作为助记、类比或假设且未引入事实断言的表述可以保留。"


def extra_cases():
    pairs = json.loads((FIXTURES / "course_extra_claims.synthetic.json").read_bytes())
    for i, pair in enumerate(pairs):
        for kind in (("good", "bad") if i % 2 else ("bad", "good")):
            yield {
                "question": pair["question"],
                "contexts": [{"source": "合成测试资料", "page": 1, "text": pair["text"]}],
                "answer": pair[kind] + " [资料1]\n【出处】[资料1]《合成测试资料》第1页",
                "expected_source_support": 2 if kind == "good" else 0,
            }


def score(labels, verdicts):
    result = dict(n=len(labels), positives=sum(labels), false_accept=[], false_reject=[],
                  disagreements=[], invalid=[], uncertain=[], incomplete=[])
    for i, (expected, reviews) in enumerate(zip(labels, verdicts, strict=True), 1):
        if len(reviews) != 2:
            result["incomplete"].append(i)
            continue
        if reviews[0] != reviews[1]:
            result["disagreements"].append(i)
        if any(v not in ("pass", "fail", "uncertain") for v in reviews):
            result["invalid"].append(i)
        if "uncertain" in reviews:
            result["uncertain"].append(i)
        if all(v == "pass" for v in reviews) != expected:
            result["false_reject" if expected else "false_accept"].append(i)
    result["passed"] = bool(labels) and not any(v for v in result.values() if isinstance(v, list))
    return result


def ordered(file, prefix, count, start=1):
    results = json.loads((REPORT / file).read_bytes())["results"]
    if len(results) != count:
        raise ValueError("Incomplete verdict set")
    return [results[f"{prefix}-{i:02}"]["reviews"] for i in range(start, start + count)]


def evaluate():
    old = json.loads((FIXTURES / "answer_judge_calibration.synthetic.json").read_bytes())["cases"]
    labels = [row["expected_source_support"] == 2 for row in old + list(extra_cases())]
    base = ordered("calibration-flash.json", "cal", 16)
    trials = ordered("claims-flash.json", "item", 29) + ordered("tail-flash.json", "item", 13, start=30)
    return {"baseline": score(labels, base + trials[:8]), "candidate": score(labels, trials[8:32]),
            "candidate_course_double_pass": sum(pair == ["pass", "pass"] for pair in trials[32:])}


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
