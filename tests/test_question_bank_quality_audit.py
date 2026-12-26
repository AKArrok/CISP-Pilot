"""Tests for deterministic question-bank quality auditing and isolated cleansing."""
from __future__ import annotations

import pytest

from scripts.audit_question_bank_quality import (
    apply_bank_cleansing,
    audit_question_bank,
    export_public_cleanse_summary,
    normalize_stem,
)


def _q(source, num, stem, options, answer):
    return {"source": source, "num": num, "stem": stem, "options": options, "answer": answer}


def test_audit_detects_contradictory_exact_and_near_duplicates_missing_figure_and_ocr():
    bank = [
        _q("s1", 1, "1. 监控审查的目的，一是____；二是____。", {"A": "正确项", "B": "干扰B", "C": "干扰C", "D": "干扰D"}, "A"),
        _q("s2", 2, "71、监控审查的目的，一是____；二是____。", {"A": "正确项", "B": "干扰B", "C": "干扰C", "D": "干扰D"}, "C"),
        _q("s3", 3, "根据国标，灾难恢复分为____要素____级", {"A": "7，6", "B": "6，7", "C": "5，6", "D": "6，5"}, "A"),
        _q("s4", 4, "在国标中，按____要素划分____级", {"A": "7，6", "B": "6，7", "C": "5，6", "D": "6，5"}, "B"),
        _q("s5", 5, "如图 1 所示，以下哪项正确？", {"A": "甲", "B": "乙", "C": "丙", "D": "丁"}, "D"),
        _q("s6", 6, "每？？？少时间评审一次安全策略？", {"A": "一年", "B": "两年", "C": "三年", "D": "四年"}, "A"),
    ]
    audit = audit_question_bank(bank)

    assert len(audit["duplicate_groups"]) == 1
    assert audit["contradictory_exact_groups"] == 1
    assert len(audit["near_duplicate_pairs"]) == 1
    assert audit["contradictory_near_pairs"] == 1
    assert audit["missing_figure_indices"] == [4]

    flags_by_key = {d["key"]: d["flags"] for d in audit["structural_defects"]}
    assert "missing_referenced_figure" in flags_by_key["s5_5"]
    assert "ocr_artifact" in flags_by_key["s6_6"]


def test_cleansing_deduplicates_applies_errata_without_mutating_input_and_redacts_public_summary():
    bank = [
        _q("s1", 1, "1. 监控审查的目的？", {"A": "正确项", "B": "干扰B", "C": "干扰C", "D": "干扰D"}, "C"),
        _q("s2", 2, "71、监控审查的目的？", {"A": "正确项", "B": "干扰B", "C": "干扰C", "D": "干扰D"}, "A"),
        _q("s3", 3, "如图 2 所示，哪个组件负责认证？", {"A": "甲", "B": "乙", "C": "丙", "D": "丁"}, "D"),
    ]
    audit = audit_question_bank(bank)
    cleansed, changelog = apply_bank_cleansing(bank, audit, errata={"s1_1": "A"})

    # Original input remains untouched
    assert bank[0]["answer"] == "C"
    assert len(cleansed) == 1
    assert cleansed[0]["answer"] == "A"
    assert changelog["applied_errata"] == [{"key": "s1_1", "old_answer": "C", "new_answer": "A"}]
    assert changelog["dropped_duplicates"] == [{"dropped": "s2_2", "kept": "s1_1"}]
    assert changelog["dropped_missing_figure"] == ["s3_3"]

    public = export_public_cleanse_summary(audit, changelog)
    assert public["input_total"] == 3 and public["output_total"] == 1
    assert public["exact_duplicate_dropped"] == 1
    assert public["missing_figure_dropped"] == 1
    assert public["errata_applied"] == 1
    assert "stem" not in str(public) and "监控审查" not in str(public)
    assert normalize_stem("71、监控审查的目的？") == normalize_stem("1. 监控审查的目的？")
    # Re-auditing cleansed output must report zero remaining exact duplicates or missing figures
    post_audit = audit_question_bank(cleansed)
    assert post_audit["duplicate_groups"] == []
    assert post_audit["contradictory_exact_groups"] == 0
    assert post_audit["missing_figure_indices"] == []


def test_cli_refuses_writing_into_input_directory(tmp_path):
    from scripts.audit_question_bank_quality import main

    bank_path = tmp_path / "questions.json"
    bank_path.write_text("[]", encoding="utf-8")
    with pytest.raises(SystemExit, match="isolated output directory"):
        main(["--input", str(bank_path), "--output-dir", str(tmp_path)])
