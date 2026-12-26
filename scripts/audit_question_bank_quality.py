"""Deterministic question-bank quality auditor and isolated cleanser.

Read-only by design: never overwrites its input file or the default SQLite DB.
Detects exact/near duplicates (and contradictory answer keys between duplicates),
missing-figure unanswerable items, and OCR/structural defects, and applies an
explicit verified errata map to an isolated cleansed copy.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re
from typing import Any

_LEADING_NUM_RE = re.compile(r"^\s*\d+\s*[.、．)）]\s*")
_PUNCT_WS_RE = re.compile(r"[\s，,。.;；:：?？!！()（）\[\]【】《》“”\"'_\-—]+")
_MISSING_FIGURE_RE = re.compile(r"如图\s*\d+\s*所示|如图所示|见下图|Figure\s*\d+", re.I)
_OCR_ARTIFACT_RE = re.compile(r"[？?]{3,}|\ufffd|\.(?:png|jpg|jpeg|gif)\b", re.I)
_GARBLED_ASCII_TOKEN_RE = re.compile(r"[a-z]{20,}")


def item_key(item: dict[str, Any]) -> str:
    return f"{item.get('source', '')}_{item.get('num', '')}"


def normalize_stem(stem: str) -> str:
    text = _LEADING_NUM_RE.sub("", str(stem or "").strip())
    return _PUNCT_WS_RE.sub("", text).lower()


def _structural_flags(item: dict[str, Any]) -> list[str]:
    flags: list[str] = []
    stem = str(item.get("stem", "")).strip()
    options = item.get("options") or {}
    answer = str(item.get("answer", "")).strip()

    if not stem:
        flags.append("empty_stem")
    elif len(normalize_stem(stem)) < 5:
        flags.append("truncated_stem")
    if sorted(options.keys()) != ["A", "B", "C", "D"]:
        flags.append("invalid_option_keys")
    option_values = [str(options[k]).strip() for k in sorted(options.keys())]
    if any(not v for v in option_values):
        flags.append("empty_option")
    if len(set(option_values)) != len(option_values):
        flags.append("duplicate_option_text")
    if answer and answer not in options:
        flags.append("answer_not_in_options")
    if not answer:
        flags.append("missing_answer")
    if _MISSING_FIGURE_RE.search(stem):
        flags.append("missing_referenced_figure")

    texts = [stem, *option_values]
    if any(_OCR_ARTIFACT_RE.search(t) for t in texts):
        flags.append("ocr_artifact")
    if any(_GARBLED_ASCII_TOKEN_RE.search(t) for t in texts):
        flags.append("garbled_ascii_token")
    return sorted(set(flags))


def audit_question_bank(questions: list[dict[str, Any]], *, near_dup_threshold: float = 0.85) -> dict[str, Any]:
    """Audit a question list for exact/near duplicates, contradictory keys, missing figures, and OCR defects."""
    norm_groups: dict[str, list[int]] = defaultdict(list)
    norm_stems: list[str] = []
    norm_options: list[str] = []
    structural_by_idx: dict[int, list[str]] = {}
    missing_figure_indices: list[int] = []

    for idx, item in enumerate(questions):
        ns = normalize_stem(item.get("stem", ""))
        norm_stems.append(ns)
        if ns:
            norm_groups[ns].append(idx)
        opts = item.get("options") or {}
        opt_sig = "|".join(_PUNCT_WS_RE.sub("", str(opts.get(k, "")).lower()) for k in ("A", "B", "C", "D"))
        norm_options.append(opt_sig)
        flags = _structural_flags(item)
        structural_by_idx[idx] = flags
        if "missing_referenced_figure" in flags:
            missing_figure_indices.append(idx)

    duplicate_groups: list[dict[str, Any]] = []
    exact_dup_members: set[int] = set()
    for indices in norm_groups.values():
        if len(indices) < 2:
            continue
        answers = {questions[i].get("answer") for i in indices}
        exact_dup_members.update(indices)
        duplicate_groups.append({
            "indices": list(indices),
            "keys": [item_key(questions[i]) for i in indices],
            "answers": [questions[i].get("answer") for i in indices],
            "contradictory_answers": len(answers) > 1,
        })

    # Near-duplicates: same sorted set of option texts with different stem wording (e.g. Q79 vs Q85)
    opt_groups: dict[str, list[int]] = defaultdict(list)
    for idx, sig in enumerate(norm_options):
        if len(sig) >= 8:
            opt_groups[sig].append(idx)

    near_duplicate_pairs: list[dict[str, Any]] = []
    for indices in opt_groups.values():
        if len(indices) < 2:
            continue
        for pos_a in range(len(indices)):
            for pos_b in range(pos_a + 1, len(indices)):
                ia, ib = indices[pos_a], indices[pos_b]
                if norm_stems[ia] == norm_stems[ib] and norm_stems[ia]:
                    continue
                ratio = SequenceMatcher(None, norm_stems[ia], norm_stems[ib]).ratio()
                if ratio >= near_dup_threshold or (len(norm_options[ia]) >= 8 and norm_options[ia] == norm_options[ib]):
                    near_duplicate_pairs.append({
                        "indices": [ia, ib],
                        "keys": [item_key(questions[ia]), item_key(questions[ib])],
                        "answers": [questions[ia].get("answer"), questions[ib].get("answer")],
                        "stem_similarity": round(ratio, 4),
                        "contradictory_answers": questions[ia].get("answer") != questions[ib].get("answer"),
                    })

    contradictory_exact = sum(1 for g in duplicate_groups if g["contradictory_answers"])
    contradictory_near = sum(1 for p in near_duplicate_pairs if p["contradictory_answers"])
    structural_defects = [
        {"index": idx, "key": item_key(questions[idx]), "flags": flags}
        for idx, flags in sorted(structural_by_idx.items())
        if flags
    ]

    return {
        "total": len(questions),
        "duplicate_groups": duplicate_groups,
        "near_duplicate_pairs": near_duplicate_pairs,
        "contradictory_exact_groups": contradictory_exact,
        "contradictory_near_pairs": contradictory_near,
        "missing_figure_indices": missing_figure_indices,
        "structural_defects": structural_defects,
    }


def apply_bank_cleansing(
    questions: list[dict[str, Any]],
    audit: dict[str, Any],
    *,
    errata: dict[str, str] | None = None,
    drop_missing_figure: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return a cleansed copy of the question bank plus a deterministic changelog (never mutates input)."""
    errata = dict(errata or {})
    missing_fig_set = set(audit.get("missing_figure_indices", [])) if drop_missing_figure else set()

    applied_errata: list[dict[str, str]] = []
    dropped_duplicates: list[dict[str, str]] = []
    dropped_missing_figure: list[str] = []
    kept_items: list[dict[str, Any]] = []

    canonical_by_norm: dict[str, int] = {}
    cleansed: list[dict[str, Any]] = []

    for idx, original in enumerate(questions):
        key = item_key(original)
        if idx in missing_fig_set:
            dropped_missing_figure.append(key)
            continue

        item = dict(original)
        if key in errata:
            old_ans = str(item.get("answer", ""))
            new_ans = str(errata[key])
            if old_ans != new_ans:
                applied_errata.append({"key": key, "old_answer": old_ans, "new_answer": new_ans})
                item["answer"] = new_ans

        ns = normalize_stem(item.get("stem", ""))
        if ns and ns in canonical_by_norm:
            kept_idx = canonical_by_norm[ns]
            kept_key = item_key(cleansed[kept_idx])
            # If the kept canonical item received an errata update, propagate consistent answer
            if kept_key in errata and cleansed[kept_idx].get("answer") != errata[kept_key]:
                old_a = str(cleansed[kept_idx].get("answer", ""))
                cleansed[kept_idx]["answer"] = str(errata[kept_key])
                applied_errata.append({"key": kept_key, "old_answer": old_a, "new_answer": str(errata[kept_key])})
            dropped_duplicates.append({"dropped": key, "kept": kept_key})
            continue

        if ns:
            canonical_by_norm[ns] = len(cleansed)
        cleansed.append(item)
        kept_items.append(item)

    changelog = {
        "input_total": len(questions),
        "output_total": len(cleansed),
        "applied_errata": applied_errata,
        "dropped_duplicates": dropped_duplicates,
        "dropped_missing_figure": dropped_missing_figure,
    }
    return cleansed, changelog


def export_public_cleanse_summary(audit: dict[str, Any], changelog: dict[str, Any]) -> dict[str, Any]:
    """Emit strictly anonymized counts and SHA256 digest (zero private stems, options, or explanations)."""
    canonical_bytes = json.dumps(changelog, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "input_total": changelog["input_total"],
        "output_total": changelog["output_total"],
        "exact_duplicate_groups": len(audit.get("duplicate_groups", [])),
        "exact_duplicate_dropped": len(changelog.get("dropped_duplicates", [])),
        "contradictory_exact_groups": audit.get("contradictory_exact_groups", 0),
        "near_duplicate_pairs": len(audit.get("near_duplicate_pairs", [])),
        "contradictory_near_pairs": audit.get("contradictory_near_pairs", 0),
        "missing_figure_dropped": len(changelog.get("dropped_missing_figure", [])),
        "structural_defect_items": len(audit.get("structural_defects", [])),
        "errata_applied": len(changelog.get("applied_errata", [])),
        "changelog_sha256": hashlib.sha256(canonical_bytes).hexdigest(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit and cleanse a question bank into an isolated copy.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--errata", type=Path, help="Optional JSON file mapping 'source_num' -> verified answer key.")
    parser.add_argument("--public-summary", type=Path, help="Optional anonymized metrics JSON path.")
    args = parser.parse_args(argv)

    input_path = args.input.resolve()
    output_dir = args.output_dir.resolve()
    if input_path.parent == output_dir:
        raise SystemExit("Refusing to write into input directory; use an isolated output directory.")

    raw = json.loads(input_path.read_text(encoding="utf-8"))
    questions = raw["questions"] if isinstance(raw, dict) and "questions" in raw else raw
    errata = json.loads(args.errata.read_text(encoding="utf-8")) if args.errata else {}

    audit = audit_question_bank(questions)
    cleansed, changelog = apply_bank_cleansing(questions, audit, errata=errata)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "audit-private.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "questions-cleansed.json").write_text(
        json.dumps(cleansed, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    public = export_public_cleanse_summary(audit, changelog)
    if args.public_summary:
        args.public_summary.parent.mkdir(parents=True, exist_ok=True)
        args.public_summary.write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(public, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
