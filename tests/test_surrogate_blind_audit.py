"""Tests for the three-tier surrogate blind audit harness."""
from __future__ import annotations

from scripts.surrogate_blind_audit import (
    EVALUATION_TIER,
    audit_blind_mcq,
    audit_rendered_answer,
    calibrate_against_judge,
    export_public_summary,
    seal_blind_decisions,
)


def test_blind_mcq_detects_structural_defects_and_negative_stem():
    clean = audit_blind_mcq({
        "id": "q1",
        "question": "12. 以下哪项不属于对称加密算法？",
        "options": {"A": "AES", "B": "DES", "C": "RSA", "D": "3DES"},
    })
    assert clean["negative_stem"] is True
    assert clean["leading_number"] is True
    assert clean["structural_defects"] == []

    broken = audit_blind_mcq({
        "id": "q2",
        "question": "损坏题 Figure 1",
        "options": {"A": "相同", "B": "相同", "C": "", "D": "D"},
    })
    assert {"empty_option", "duplicate_option_text", "ocr_or_image_artifact"} <= set(
        broken["structural_defects"]
    )


def test_rendered_answer_catches_citation_mismatch_garbled_repeat_and_thin_excerpt():
    contexts = [
        {"source": "计算环境安全", "page": 8, "text": "用户信息文件-passwd\n用于存放用户信息\n仅对root可读可写"},
        {"source": "安全工程与运营", "page": 23, "text": "PA07 建立保证论据\nPA06 评估脆弱性"},
    ]
    good = audit_rendered_answer(
        "passwd保存什么？",
        "1. 本问「passwd保存什么？」\n\n用户信息文件-passwd\n用于存放用户信息 [资料1]\n\n"
        "【出处】[资料1]《计算环境安全》第8页",
        contexts,
    )
    assert good["citation_ok"] is True
    assert good["verbatim_line_ratio"] == 1.0
    assert good["defects"] == []

    bad_cite = audit_rendered_answer(
        "passwd保存什么？",
        "用户信息文件-passwd\n用于存放用户信息 [资料1]\n\n【出处】[资料1]《错误书名》第8页",
        contexts,
    )
    assert bad_cite["citation_ok"] is False
    assert "citation_verifiability_failed" in bad_cite["defects"]

    nested = audit_rendered_answer(
        "管理？",
        "知识点总结第1行\n知识点总结第2行 [资料1]\n\n【出处】[资料1]《CISP 4.2《信息安全管理》总结》第8页",
        [{"source": "CISP 4.2《信息安全管理》总结", "page": 8, "text": "知识点总结第1行\n知识点总结第2行"}],
    )
    assert nested["citation_ok"] is True

    garbled = audit_rendered_answer(
        "PA分类？",
        "工程过程含PA06评估脆弱性之外的PA06评估脆弱性？PA07建立保证论据 [资料2]\n\n"
        "【出处】[资料2]《安全工程与运营》第23页",
        contexts,
    )
    assert "garbled_explanation_prose" in garbled["defects"]


def test_seal_is_order_invariant_and_calibration_identifies_judge_misses():
    rows = [
        {"index": 2, "rendered": True, "surrogate_pass": False, "defects": ["omitted_sub_question"]},
        {"index": 1, "rendered": True, "surrogate_pass": True, "defects": []},
        {"index": 3, "rendered": False, "surrogate_pass": False, "defects": ["rejected_despite_sufficient_context"]},
    ]
    assert seal_blind_decisions(rows) == seal_blind_decisions(list(reversed(rows)))

    cal = calibrate_against_judge(
        rows,
        {
            1: {"strict": True},
            2: {"strict": True},  # original judge missed defect caught by surrogate audit
            3: None,  # rejected window agrees with surrogate rendered=False
        },
    )
    assert cal["evaluation_tier"] == EVALUATION_TIER
    assert cal["independent_human_verified"] == 0
    assert cal["compared"] == 3 and cal["agree"] == 2
    assert cal["compared_rendered"] == 2 and cal["agree_rendered"] == 1
    assert cal["compared_rejected"] == 1 and cal["agree_rejected"] == 1
    assert cal["judge_pass_but_surrogate_fail"] == [2]

    public = export_public_summary({
        **cal,
        "question": "private text must never leak",
        "cost_cny": 0,
    })
    assert "question" not in public
    assert public["independent_human_verified"] == 0
