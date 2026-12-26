"""Three-tier surrogate blind audit for solo projects without two human annotators.

Honesty boundary: this module explicitly tags all outputs as
``evaluation_tier="surrogate_blind_audit"`` with ``independent_human_verified=0``.
It never claims AI review equals independent human gold labels.
"""
from __future__ import annotations

from agents.sources import citation_is_verifiable
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from statistics import median

EVALUATION_TIER = "surrogate_blind_audit"
_NEGATIVE_STEM_RE = re.compile(r"哪项不是|不属于|错误的是|不正确|除外|不包含|说法错误|不正确的是")
_INLINE_CITE_RE = re.compile(r"\[资料(\d+)\]")
_FOOTER_RE = re.compile(r"(?:^|\n)【出处】([^\n]+)\s*$")
_OCR_NOISE_RE = re.compile(r"[\ufffd]|\.(?:png|jpg|jpeg|gif)\b|Figure\s*\d+", re.I)
_GARBLED_EXPLANATION_RE = re.compile(r"(.{4,20})之外的\1|(.{4,16})[？?]")


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text)


def audit_blind_mcq(item: dict) -> dict:
    """Deterministic structural audit of one blind MCQ (reads only id/question/options)."""
    q = str(item.get("question", "")).strip()
    opts = item.get("options") or {}
    defects: list[str] = []

    if sorted(opts.keys()) != ["A", "B", "C", "D"]:
        defects.append("invalid_option_keys")
    values = [str(opts[k]).strip() for k in sorted(opts.keys())]
    if any(not v for v in values):
        defects.append("empty_option")
    if len(set(values)) != len(values):
        defects.append("duplicate_option_text")
    if not q:
        defects.append("empty_question")
    if any(_OCR_NOISE_RE.search(t) for t in [q, *values]) or "？？？" in q or any("？？？" in v for v in values):
        defects.append("ocr_or_image_artifact")
    if re.search(r"如图\s*\d+\s*所示", q):
        defects.append("missing_referenced_figure")
    if values:
        med = median(len(v) for v in values)
        if med > 0 and max(len(v) for v in values) > max(60, 3.2 * med):
            defects.append("extreme_option_length_skew")

    return {
        "id": item.get("id"),
        "negative_stem": bool(_NEGATIVE_STEM_RE.search(q)),
        "leading_number": bool(re.match(r"^\d+[.、．]", q)),
        "structural_defects": defects,
    }


def audit_rendered_answer(question: str, answer: str, contexts: list[dict]) -> dict:
    """Tier-1 deterministic grounding, citation, repetition and coverage check."""
    defects: list[str] = []
    if not answer.strip():
        return {
            "rendered": False,
            "citation_ok": False,
            "verbatim_line_ratio": 0.0,
            "cited_sources": [],
            "defects": ["empty_answer"],
        }

    # 1. Citation identity check via canonical verifier (handles nested 《...》 titles)
    footer = _FOOTER_RE.search(answer)
    if not footer:
        defects.append("missing_citation_footer")
    citation_ok = citation_is_verifiable(answer, contexts)
    if not citation_ok:
        defects.append("citation_verifiability_failed")

    body_text = answer[: footer.start()] if footer else answer
    seen_cites = list(dict.fromkeys(int(n) for n in _INLINE_CITE_RE.findall(footer.group(1)))) if footer else []
    for ref in _INLINE_CITE_RE.findall(body_text):
        n = int(ref)
        if n < 1 or n > len(contexts) or (seen_cites and n not in seen_cites):
            defects.append("inline_citation_not_in_footer")
            break

    # 2. Verbatim line grounding of quoted blocks (blocks ending with [资料N])
    norm_contexts = [_normalize_ws(str(c.get("text", ""))) for c in contexts]
    quoted_lines = 0
    matched_lines = 0
    for block in re.split(r"\n\s*\n", body_text):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        cites = _INLINE_CITE_RE.findall(lines[-1])
        if not cites:
            continue
        content_lines = [ln for ln in lines if not re.match(r"^\d+\.\s*本问「", ln)]
        if not content_lines:
            continue
        ctx_idx = int(cites[-1]) - 1
        if not (0 <= ctx_idx < len(norm_contexts)):
            continue
        ctx_norm = norm_contexts[ctx_idx]
        unmatched_in_block = 0
        for ln in content_lines:
            clean_ln = _normalize_ws(_INLINE_CITE_RE.sub("", ln))
            if not clean_ln:
                continue
            quoted_lines += 1
            if clean_ln in ctx_norm:
                matched_lines += 1
            else:
                unmatched_in_block += 1
        # Only check garbled repetition on model-generated prose explanations (not verbatim slide quotes)
        if len(content_lines) == 1 and unmatched_in_block == 1 and _GARBLED_EXPLANATION_RE.search(content_lines[0]):
            defects.append("garbled_explanation_prose")

    verbatim_ratio = round(matched_lines / quoted_lines, 4) if quoted_lines else 0.0
    if quoted_lines == 0:
        defects.append("no_grounded_excerpt_lines")
    elif verbatim_ratio < 0.5:
        defects.append("low_verbatim_grounding")

    if footer and quoted_lines > 0 and len(_normalize_ws(body_text)) < 40:
        defects.append("thin_or_title_only_answer")

    has_gap_notice = "缺少直接依据" in answer or "缺证" in answer

    return {
        "rendered": True,
        "citation_ok": citation_ok and "inline_citation_not_in_footer" not in defects,
        "cited_sources": seen_cites,
        "quoted_lines": quoted_lines,
        "matched_lines": matched_lines,
        "verbatim_line_ratio": verbatim_ratio,
        "has_gap_notice": has_gap_notice,
        "defects": sorted(set(defects)),
    }


def seal_blind_decisions(decisions: list[dict]) -> str:
    """Compute a deterministic SHA256 seal over locked blind verdicts prior to calibration."""
    ordered = sorted(decisions, key=lambda r: (r.get("index", 0), str(r.get("id", ""))))
    canonical = json.dumps(ordered, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def calibrate_against_judge(surrogate_rows: list[dict], judge_by_index: dict[int, dict | None]) -> dict:
    """Tier-3 post-hoc inter-rater calibration between locked surrogate audit and prior judge."""
    compared_all = 0
    agree_all = 0
    compared_rendered = 0
    agree_rendered = 0
    compared_rejected = 0
    agree_rejected = 0
    judge_pass_surrogate_fail: list[int] = []
    judge_fail_surrogate_pass: list[int] = []
    defect_counts: Counter = Counter()

    for row in surrogate_rows:
        idx = row["index"]
        if idx not in judge_by_index:
            continue
        j = judge_by_index[idx]
        j_rendered = j is not None
        s_rendered = bool(row.get("rendered", True))
        j_pass = bool(j.get("strict")) if j_rendered else False
        s_pass = bool(row.get("surrogate_pass")) if s_rendered else False

        compared_all += 1
        if j_pass == s_pass:
            agree_all += 1
        if j_rendered and s_rendered:
            compared_rendered += 1
            if j_pass == s_pass:
                agree_rendered += 1
            elif j_pass and not s_pass:
                judge_pass_surrogate_fail.append(idx)
            else:
                judge_fail_surrogate_pass.append(idx)
        elif not j_rendered and not s_rendered:
            compared_rejected += 1
            agree_rejected += 1
        for d in row.get("defects", []):
            defect_counts[d] += 1

    return {
        "evaluation_tier": EVALUATION_TIER,
        "independent_human_verified": 0,
        "compared": compared_all,
        "agree": agree_all,
        "agreement_rate": round(agree_all / compared_all, 4) if compared_all else 0.0,
        "compared_rendered": compared_rendered,
        "agree_rendered": agree_rendered,
        "rendered_agreement_rate": round(agree_rendered / compared_rendered, 4) if compared_rendered else 0.0,
        "compared_rejected": compared_rejected,
        "agree_rejected": agree_rejected,
        "judge_pass_but_surrogate_fail": sorted(judge_pass_surrogate_fail),
        "judge_fail_but_surrogate_pass": sorted(judge_fail_surrogate_pass),
        "defect_counts": dict(sorted(defect_counts.items())),
    }


def export_public_summary(audit_payload: dict) -> dict:
    """Strip any private text fields and emit only anonymized metrics and hashes."""
    allowed_top = {
        "evaluation_tier",
        "independent_human_verified",
        "blind_mcq_total",
        "blind_mcq_structural_clean",
        "blind_mcq_duplicate_pair_count",
        "blind_mcq_unanswerable_count",
        "blind_mcq_solvability_checked",
        "blind_mcq_agreed_with_bank",
        "blind_mcq_disagreed_with_bank",
        "blind_mcq_bank_key_errors_confirmed_count",
        "blind_mcq_agreement_rate",
        "qa_windows_total",
        "qa_rendered_checked",
        "qa_rejected_checked",
        "qa_rejected_with_sufficient_context_count",
        "qa_rejected_lacking_context_count",
        "qa_citation_ok_count",
        "qa_mechanical_defects",
        "qa_semantic_blind_defects",
        "qa_calibration",
        "mcq_blind_seal_sha256",
        "qa_blind_seal_sha256",
        "blind_seal_sha256",
        "cost_cny",
    }
    return {k: audit_payload[k] for k in sorted(allowed_top) if k in audit_payload}


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Export anonymized surrogate blind audit summary.")
    parser.add_argument("input_json", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    raw = json.loads(args.input_json.read_text(encoding="utf-8"))
    public = export_public_summary(raw)
    text = json.dumps(public, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
