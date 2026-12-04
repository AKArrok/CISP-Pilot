"""Audit internal consistency of a saved AI verdict/issues review; no model calls."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def review_outcome(review: dict) -> dict:
    """Return a conservative reporting status, not an independent semantic judgment."""
    if (not isinstance(review, dict) or not isinstance(review.get("verdict"), str)
            or review["verdict"] not in {"pass", "fail", "uncertain"}):
        return {"status": "error", "inconsistent": False, "reason": "invalid_verdict"}
    issues = review.get("issues")
    if not isinstance(issues, list) or any(not isinstance(i, dict) or
            not isinstance(i.get("status"), str) or i["status"] not in {"supported", "unsupported", "uncertain"} for i in issues):
        return {"status": "error", "inconsistent": False, "reason": "invalid_issues"}
    states = {i["status"] for i in issues}
    verdict = review["verdict"]
    if "unsupported" in states:
        return {"status": "failed", "inconsistent": verdict == "pass", "reason": "unsupported_claim"}
    if "uncertain" in states:
        return {"status": "unknown", "inconsistent": verdict == "pass", "reason": "uncertain_claim"}
    if verdict == "fail":
        return {"status": "unknown", "inconsistent": True, "reason": "failure_without_failed_claim"}
    return {"status": "passed" if verdict == "pass" else "unknown",
            "inconsistent": False, "reason": "reported_" + verdict}


def course_review_outcome(review: dict) -> dict:
    """Apply the explicit scope decision required by the course experiment."""
    base = review_outcome(review)
    if base["status"] == "error":
        return base
    scope = review.get("scope_status")
    reason = review.get("scope_reason")
    if scope not in ("pass", "fail", "uncertain") or not isinstance(reason, str) or not reason.strip():
        return {"status": "error", "inconsistent": False, "reason": "missing_scope_assessment"}
    if scope == "fail":
        return {"status": "failed", "inconsistent": review["verdict"] == "pass", "reason": "out_of_scope_content"}
    if scope == "uncertain" and base["status"] == "passed":
        return {"status": "unknown", "inconsistent": True, "reason": "uncertain_scope"}
    return base


def course_question_review_outcome(review: dict) -> dict:
    """Require an explicit coverage decision in addition to the scope check."""
    base = course_review_outcome(review)
    if base["status"] == "error":
        return base
    coverage = review.get("coverage_status")
    reason = review.get("coverage_reason")
    if coverage not in ("pass", "fail", "uncertain") or not isinstance(reason, str) or not reason.strip():
        return {"status": "error", "inconsistent": False, "reason": "missing_coverage_assessment"}
    if coverage == "fail" and base["status"] != "failed":
        return {"status": "failed", "inconsistent": review["verdict"] == "pass", "reason": "missing_question_coverage"}
    if coverage == "uncertain" and base["status"] == "passed":
        return {"status": "unknown", "inconsistent": True, "reason": "uncertain_coverage"}
    return base


def dual_course_review_status(reviews: list, window_violations=None) -> dict:
    """Integrate dual AI reviews with the mechanical explanation-window check.

    The 2026-12-01 freeze-prep retest showed both isolated-context AI reviews
    passing an M-B1 answer whose explanation asserted content outside the
    selected window. AI review conclusions can therefore not stand alone: a
    mechanical window violation vetoes the case even when both reviews pass.
    """
    if not isinstance(reviews, list) or len(reviews) != 2:
        return {"status": "error", "inconsistent": False, "reason": "expected_dual_reviews"}
    audits = [course_question_review_outcome(review) if isinstance(review, dict) else None for review in reviews]
    if any(audit is None for audit in audits):
        return {"status": "error", "inconsistent": False, "reason": "invalid_review"}
    verdicts = {review.get("verdict") for review in reviews if isinstance(review, dict)}
    if window_violations:
        return {"status": "failed", "inconsistent": verdicts == {"pass"},
                "reason": "explanation_asserts_unselected_lines",
                "window_violations": list(window_violations)}
    statuses = [audit["status"] for audit in audits]
    if "error" in statuses:
        return {"status": "error", "inconsistent": False, "reason": "invalid_review"}
    if "failed" in statuses:
        return {"status": "failed", "inconsistent": False, "reason": "review_failed"}
    if "unknown" in statuses:
        return {"status": "unknown", "inconsistent": False, "reason": "review_unknown"}
    return {"status": "passed", "inconsistent": False, "reason": "dual_review_passed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    args = parser.parse_args()
    try:
        value = json.loads(args.review.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeError):
        value = None
    print(json.dumps(review_outcome(value), ensure_ascii=False))


if __name__ == "__main__":
    main()
