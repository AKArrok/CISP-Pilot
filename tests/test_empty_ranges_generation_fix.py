"""Candidate-side generation fix for the 2026-12-06 open cases (gen-fix-20261206).

Evidence: dispatch-c-20261206 real receipts under
.cisp-closeout-runtime/open-cases-final-4-v{3,4,5}-real — three answer-stage
model outputs with empty ranges plus an in-field explanation:

- CISP-06-02 (v3): empty ranges + non-empty gap-statement explanation (3rd
  recurrence; the field-level ban was verbatim in the shipped line_system,
  sha256 493991eb…, verified against the packet manifest).
- NEXT-SEALED-02 (v4/v5): empty ranges + explanation key kept with an empty
  string — the model read "不得输出 explanation 字段" as content-level
  omission (clear the text) instead of field-level omission (drop the key).

This module pins two things:

1. The ban constant must carry a field-level JSON shape example that names the
   exact compliant form, so content-level "partial compliance" is no longer a
   defensible reading. This is a wording precision change to the contract
   constant, NOT a change to the frozen acceptance rule ("empty ranges must
   omit the explanation to be legal") — the renderer keeps failing closed on
   both shapes below.
2. Both real violation shapes must keep failing closed through the renderer
   with the dedicated protocol error, so the next verification batch can tell
   a generation improvement from a silent acceptance change.

Fixtures use synthetic, structurally equivalent forms (tests/fixtures/
empty_ranges_violation_shapes.synthetic.json) — no private course or question
text enters the commit.
"""

import json
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "empty_ranges_violation_shapes.synthetic.json"
SYNTHETIC_CONTEXTS = [
    {"source": "合成手册", "page": 1, "domain": "合成",
     "text": "合成检查\n模拟流程以评估合成系统\n组合安排\n评估要点"},
]


def _cases():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


def test_fixture_reproduces_the_three_real_receipt_shapes():
    """The fixture must stay structurally equivalent to the three real
    dispatch-c receipts: ask/ranges/explanation key order, empty ranges, and
    the exact explanation emptiness of each violation."""
    cases = _cases()
    assert [case["receipt"] for case in cases] == [
        "open-cases-final-4-v3-real", "open-cases-final-4-v4-real", "open-cases-final-4-v5-real",
    ]
    for case in cases:
        part = case["selection"]["parts"][0]
        assert list(part) == ["ask", "ranges", "explanation"]
        assert part["ranges"] == []
        if case["explanation_state"] == "empty_string_key_kept":
            assert part["explanation"] == ""
        else:
            assert part["explanation"].strip()


def test_ban_constant_names_the_exact_field_level_json_shape():
    """NEXT-SEALED-02 v4/v5: the model cleared the explanation content but kept
    the field, proving "不得输出 explanation 字段" was read as content-level
    omission. The ban must spell out the compliant JSON form so the only
    correct reading is dropping the key entirely."""
    from scripts.course_excerpt_answer import COURSE_SELECTION_EMPTY_RANGES_BAN

    assert '"ranges": []}' in COURSE_SELECTION_EMPTY_RANGES_BAN
    assert "不得包含 explanation 键" in COURSE_SELECTION_EMPTY_RANGES_BAN
    assert COURSE_SELECTION_EMPTY_RANGES_BAN.count("explanation") >= 2


def test_ban_example_does_not_permit_a_nonempty_explanation_shape():
    """The shape example must not accidentally license an explanation on an
    empty-ranges part: the example itself must show the explanation key only
    in the forbidden form, never as a field of the compliant output."""
    from scripts.course_excerpt_answer import COURSE_SELECTION_EMPTY_RANGES_BAN

    compliant, _, forbidden = COURSE_SELECTION_EMPTY_RANGES_BAN.partition("不得包含 explanation 键")
    example = compliant[compliant.rindex("形如"):] if "形如" in compliant else compliant
    if '"explanation"' in example:
        pytest.fail("the compliant shape example must not contain an explanation key")


def test_line_system_still_carries_the_ban_before_the_explanation_rule():
    """The application LINE_SYSTEM must keep the (now shape-exact) ban spliced
    in before the first explanation rule, preserving the dispatch-c wiring."""
    from agents.course_evidence import LINE_SYSTEM
    from scripts.course_excerpt_answer import COURSE_SELECTION_EMPTY_RANGES_BAN

    assert COURSE_SELECTION_EMPTY_RANGES_BAN.rstrip() in LINE_SYSTEM
    assert (LINE_SYSTEM.index(COURSE_SELECTION_EMPTY_RANGES_BAN.rstrip())
            < LINE_SYSTEM.index("有证据才写 explanation"))


@pytest.mark.parametrize("case", _cases(), ids=lambda case: case["receipt"])
def test_each_real_violation_shape_still_fails_closed_with_the_protocol_error(case):
    """Both violation shapes (non-empty explanation, and empty-string key
    kept) must keep raising the dedicated protocol error — the frozen rule is
    untouched by the wording change."""
    from scripts.course_excerpt_answer import render_course_question_parts

    with pytest.raises(ValueError, match="empty ranges must omit the explanation"):
        render_course_question_parts(json.dumps(case["selection"], ensure_ascii=False),
                                     case["question"], SYNTHETIC_CONTEXTS,
                                     allow_qualified=True, allow_explanation=True)


@pytest.mark.parametrize("case", _cases(), ids=lambda case: case["receipt"])
def test_course_answer_node_rejects_each_real_violation_shape_with_trace_event(case, monkeypatch):
    """End-to-end through the answer node: each real violation shape stays
    fail-closed and the trace identifies it as empty_ranges_with_explanation."""
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    from langchain_core.messages import AIMessage

    from agents import course_evidence
    from scripts import course_excerpt_answer

    raw = json.dumps(case["selection"], ensure_ascii=False)
    invoke = AsyncMock(return_value=AIMessage(content=raw))
    selector = MagicMock()
    selector.with_config.return_value = object()
    outcomes = []
    monkeypatch.setattr(course_evidence, "llm_ainvoke_with_retry", invoke)
    monkeypatch.setattr(course_excerpt_answer, "observe", lambda stage, outcome: outcomes.append((stage, outcome)))
    with pytest.raises(ValueError, match="empty ranges must omit the explanation"):
        asyncio.run(course_evidence.answer_from_course_evidence(
            {"question": case["question"], "contexts": list(SYNTHETIC_CONTEXTS), "messages": []},
            selector, {}))
    assert ("answer_renderer", "empty_ranges_with_explanation") in outcomes
