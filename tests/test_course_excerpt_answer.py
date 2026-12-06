import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage

from scripts.course_excerpt_answer import (
    build_course_review_message,
    explanation_window_violations,
    number_course_contexts,
    render_course_excerpts,
    render_course_lines,
    render_course_question_parts,
)


def render(contexts, excerpts):
    return render_course_excerpts(json.dumps({"excerpts": excerpts}, ensure_ascii=False), contexts)


def test_list_numbering_comes_from_selected_items():
    contexts = [{"source": "合成课件", "page": 1, "text": "安排演练\n检查记录\n归档结果"}]
    answer = render(contexts, [{"source": 1, "quote": item} for item in contexts[0]["text"].splitlines()])
    assert [line for line in answer.splitlines() if line[:1].isdigit()] == [
        "1. 安排演练 [资料1]", "2. 检查记录 [资料1]", "3. 归档结果 [资料1]",
    ]
    assert "【出处】[资料1]《合成课件》第1页" in answer


@pytest.mark.parametrize("selection", [
    {"excerpts": [{"source": 1, "quote": "检查记录属于强制审计。"}]},
    {"excerpts": [{"source": 1, "quote": "检查记录"}], "count": 6},
    {"excerpts": [{"source": 1, "quote": "检查记录", "classification": "强制审计"}]},
    {"excerpts": [{"source": 2, "quote": "检查记录"}]},
    {"excerpts": [{"source": True, "quote": "检查记录"}]},
    {"excerpts": [{"source": 1, "quote": "检查记录"}] * 2},
])
def test_rejects_generated_claim_count_or_invalid_selection(selection):
    with pytest.raises(ValueError):
        render_course_excerpts(json.dumps(selection), [{"source": "合成课件", "page": 1, "text": "检查记录"}])


def test_explicit_relationship_and_condition_are_visible_verbatim():
    text = "仅当设备停机时，才进入维护流程。\n维护工作分为检查与更换两类。"
    answer = render([{"source": "合成课件", "page": 2, "text": text}], [{"source": 1, "quote": text}])
    assert "仅当设备停机时，才进入维护流程。" in answer
    assert "维护工作分为检查与更换两类。" in answer


def test_empty_selection_reports_insufficient_evidence():
    assert "资料不足" in render([], [])


def test_line_selection_preserves_bullets_and_wrapped_conditions():
    text = "标题\n\uf076仅当设备停机时，\n才检查设备。"
    contexts = [{"source": "合成课件", "page": 2, "text": text}]
    raw = '{"coverage":"partial","ranges":[{"source":1,"start":2,"end":3}]}'
    output = render_course_lines(raw, contexts)
    assert "\uf076仅当设备停机时，\n才检查设备。" in output
    assert "其余部分缺少直接依据" in output
    assert "L2 \uf076仅当设备停机时，\nL3 才检查设备。" in number_course_contexts(contexts)


@pytest.mark.parametrize("selection", [
    {"coverage": "partial", "ranges": []},
    {"coverage": "insufficient", "ranges": [{"source": 1, "start": 1, "end": 1}]},
    {"coverage": "supported", "ranges": [{"source": 1, "start": 2, "end": 1}]},
    {"coverage": "supported", "ranges": [{"source": 1, "start": 1, "end": 4}]},
    {"coverage": "supported", "ranges": [{"source": 1, "start": True, "end": 1}]},
    {"coverage": "supported", "ranges": [{"source": 2, "start": 1, "end": 1}]},
    {"coverage": "supported", "ranges": [
        {"source": 1, "start": 1, "end": 2}, {"source": 1, "start": 2, "end": 3},
    ]},
    {"coverage": "supported", "ranges": [{"source": 1, "start": 1, "end": 1}], "count": 6},
])
def test_line_selection_rejects_invalid_ranges_and_extra_claims(selection):
    with pytest.raises(ValueError):
        render_course_lines(json.dumps(selection), [{"source": "合成课件", "page": 1, "text": "甲\n乙\n丙"}])


def test_review_history_is_bounded_and_not_part_of_source_evidence():
    user = "上一问" * 100
    answer = "上一答" * 100
    result = build_course_review_message("那它呢？", "独立原文", "当前答复", (user, answer))
    assert user[:200] in result and user not in result
    assert answer[:200] in result and answer not in result
    assert "仅用于理解指代，不作为课件依据" in result
    assert result.endswith("本轮课件证据\n独立原文\n\n待审回答\n当前答复")
    assert "上一轮" not in build_course_review_message("当前问题", "原文", "当前答复")


def test_question_parts_identify_the_specific_gap_and_keep_source_conditions():
    contexts = [{"source": "合成规程", "page": 2, "text": "设备停机后，\n立即登记型号。"}]
    parts = [{"ask": "何时登记型号", "ranges": [{"source": 1, "start": 1, "end": 2}]},
             {"ask": "主管何时签字", "ranges": []}]
    answer = render_course_question_parts(json.dumps({"parts": parts}), "何时登记型号？主管何时签字？", contexts)
    assert "设备停机后，\n立即登记型号。 [资料1]" in answer
    assert "2. 本问「主管何时签字」\n\n现有课程资料对这一项缺少直接依据。" in answer
    assert answer.endswith("【出处】[资料1]《合成规程》第2页")


@pytest.mark.parametrize("anchors", [("虚构结论",), ("乙", "甲"), ("甲乙", "乙"), ("[资料1]",)])
def test_question_parts_reject_invented_overlapping_or_citation_anchors(anchors):
    parts = [{"ask": anchor, "ranges": []} for anchor in anchors]
    with pytest.raises(ValueError):
        render_course_question_parts(json.dumps({"parts": parts}), "甲乙？[资料1]", [])


def test_qualified_question_part_preserves_joint_subject_and_condition():
    text = "设备停机后，监测与人工巡查共同\n降低漏报。"
    contexts = [{"source": "合成手册", "page": 2, "text": text}]
    part = {"ask": "两者有什么关系", "qualification": "conditional",
            "ranges": [{"source": 1, "start": 1, "end": 2}]}
    raw = json.dumps({"parts": [part]})
    with pytest.raises(ValueError):
        render_course_question_parts(raw, "两者有什么关系？", contexts)
    answer = render_course_question_parts(raw, "两者有什么关系？", contexts, allow_qualified=True)
    assert "以下有条件的联系" in answer
    assert f"{text} [资料1]" in answer
    with pytest.raises(ValueError):
        render_course_question_parts(json.dumps({"parts": [part | {"ranges": []}]}),
                                     "两者有什么关系？", contexts, allow_qualified=True)


def test_composed_relation_cites_selected_lines_and_does_not_repeat_previous_quote():
    contexts = [{"source": "合成手册", "page": 2, "text": "监测记录设备状态。\n设备隔离后，监测与巡查共同降低漏报。"}]
    definition = {"source": 1, "start": 1, "end": 1}
    relation = {"source": 1, "start": 2, "end": 2}
    parts = [{"ask": "监测是什么", "ranges": [definition]},
             {"ask": "两者有什么关系", "ranges": [definition, relation], "qualification": "conditional",
              "explanation": "设备隔离后，监测记录设备状态，与巡查一起降低漏报。"}]
    question = "监测是什么？两者有什么关系？"
    answer = render_course_question_parts(json.dumps({"parts": parts}), question, contexts,
                                          allow_qualified=True, allow_explanation=True)
    assert answer.count("监测记录设备状态。 [资料1]") == 1
    assert "设备隔离后，监测与巡查共同降低漏报。 [资料1]" in answer
    assert "与巡查一起降低漏报。 [资料1]" in answer
    for override in ({"ranges": []}, {"explanation": "假冒出处 [资料9]"}):
        with pytest.raises(ValueError):
            render_course_question_parts(json.dumps({"parts": [parts[-1] | override]}), question, contexts,
                                         allow_qualified=True, allow_explanation=True)


def test_opt_in_renderer_works_through_graph_answer(monkeypatch):
    from agents import graph
    from scripts.course_excerpt_answer import COURSE_EXCERPT_SYSTEM

    raw = json.dumps({"excerpts": [{"source": 1, "quote": "停机后检查设备。"}]}, ensure_ascii=False)
    invoke = AsyncMock(return_value=AIMessage(content=raw))
    monkeypatch.setattr(graph, "get_answer_llm", lambda: object())
    monkeypatch.setattr(graph, "llm_ainvoke_retry", invoke)
    monkeypatch.setattr(graph, "_below_relevance_floor", lambda _: False)
    monkeypatch.setattr(graph, "render_selected_citations", render_course_excerpts)
    monkeypatch.setattr(graph.prompts, "ANSWER_SYSTEM", COURSE_EXCERPT_SYSTEM)

    row = {"source": "合成课件", "page": 1, "domain": "合成", "text": "停机后检查设备。"}
    result = asyncio.run(graph.answer({"question": "何时检查设备？", "contexts": [row]}))
    assert result["answer"] == result["messages"][0].content
    assert "1. 停机后检查设备。 [资料1]" in result["answer"]
    assert "【出处】[资料1]《合成课件》第1页" in result["answer"]
    assert invoke.await_args.args[1][0].content == COURSE_EXCERPT_SYSTEM


def test_empty_ranges_with_explanation_names_the_output_protocol_violation():
    """Freeze-prep retest 2026-12-01 CISP-06-02: empty ranges plus a non-empty
    explanation must fail closed with a dedicated protocol error, not the generic
    bounded-explanation message, so a retest can tell a model output violation
    apart from a system error."""
    question = "这份资料是否要求所有系统每周必须完成一次渗透测试？"
    part = {"ask": question, "ranges": [],
            "explanation": "所选资料仅说明渗透测试是一种评估方法，未规定每周频次，该时限缺证。"}
    with pytest.raises(ValueError, match="empty ranges must omit the explanation"):
        render_course_question_parts(json.dumps({"parts": [part]}, ensure_ascii=False), question, [],
                                      allow_qualified=True, allow_explanation=True)


def test_course_answer_node_stays_fail_closed_and_records_the_renderer_rejection(monkeypatch):
    """The CISP-06-02 shape must keep failing closed through the course answer
    node while leaving a structured trace outcome that identifies the model
    output violation (empty ranges with a non-empty explanation)."""
    from agents import course_evidence
    from scripts import course_excerpt_answer

    question = "这份资料是否要求所有系统每周必须完成一次渗透测试？"
    raw = json.dumps({"parts": [{"ask": question, "ranges": [],
                                 "explanation": "所选资料仅说明渗透测试是一种评估方法，缺证。"}]},
                     ensure_ascii=False)
    row = {"source": "合成课件", "page": 1, "domain": "合成", "text": "渗透测试\n模拟攻击以评估安全性"}
    invoke = AsyncMock(return_value=AIMessage(content=raw))
    selector = MagicMock()
    selector.with_config.return_value = object()
    outcomes = []
    monkeypatch.setattr(course_evidence, "llm_ainvoke_with_retry", invoke)
    monkeypatch.setattr(course_excerpt_answer, "observe", lambda stage, outcome: outcomes.append((stage, outcome)))
    with pytest.raises(ValueError, match="empty ranges must omit the explanation"):
        asyncio.run(course_evidence.answer_from_course_evidence(
            {"question": question, "contexts": [row], "messages": []}, selector, {}))
    assert ("answer_renderer", "empty_ranges_with_explanation") in outcomes


def test_line_system_prompt_states_the_empty_ranges_contract_up_front():
    """The output protocol must make the contradiction hard to produce: the
    no-explanation-without-ranges rule is stated before any explanation rule."""
    from agents.course_evidence import LINE_SYSTEM

    assert "空 ranges 的问项不得输出 explanation 字段" in LINE_SYSTEM
    assert (LINE_SYSTEM.index("空 ranges 的问项不得输出 explanation 字段")
            < LINE_SYSTEM.index("有证据才写 explanation"))


def test_course_selection_prompt_carries_the_field_level_empty_ranges_ban():
    """Dispatch 2026-12-05 CISP-06-02 / NEXT-SEALED-02: both frozen packets shipped
    the same-candidate draft line_system, which only carries the soft phrasing
    （无直接原文则空 ranges 且省略 explanation）and both real model outputs came
    back as empty ranges plus a non-empty explanation. The field-level ban must be
    exposed as a single contract constant that the next dispatch freeze carries
    verbatim, instead of living only in the application's LINE_SYSTEM."""
    from scripts.course_excerpt_answer import COURSE_SELECTION_EMPTY_RANGES_BAN

    ban = "空 ranges 的问项不得输出 explanation 字段"
    assert ban in COURSE_SELECTION_EMPTY_RANGES_BAN
    from agents.course_evidence import LINE_SYSTEM

    assert COURSE_SELECTION_EMPTY_RANGES_BAN.rstrip() in LINE_SYSTEM
    assert (LINE_SYSTEM.index(COURSE_SELECTION_EMPTY_RANGES_BAN.rstrip())
            < LINE_SYSTEM.index("有证据才写 explanation"))


MB1_CONTEXT_TEXT = """背景建立
背景建立是信息安全风险管理的第一步骤，确定
风险管理的对象和范围，确立实施风险管理的准
备，进行相关信息的调查和分析
风险管理准备：确定对象、组建团队、制定计划、获
得支持
信息系统调查：信息系统的业务目标、技术和管理上
的特点
信息系统分析：信息系统的体系结构、关键要素
信息安全分析：分析安全要求、分析安全环境"""

MB1_EXPLANATION = ("背景建立是信息安全风险管理的第一步骤，确定风险管理的对象和范围，确立实施风险管理的准备，"
                   "进行相关信息的调查和分析；其准备为风险管理准备：确定对象、组建团队、制定计划、获得支持；"
                   "分析包括信息系统调查（业务目标、技术和管理上的特点）、信息系统分析（体系结构、关键要素）"
                   "和信息安全分析（安全要求、安全环境）。")

MB1_QUESTION = "风险管理的背景建立阶段要做哪些准备和分析？"


def mb1_selection(end):
    return json.dumps({"parts": [{"ask": MB1_QUESTION, "ranges": [{"source": 1, "start": 1, "end": end}],
                                  "explanation": MB1_EXPLANATION}]}, ensure_ascii=False)


def test_window_check_flags_the_mb1_explanation_quoting_an_unselected_line():
    """Freeze-prep retest 2026-12-01 M-B1: the model selected lines 1-9 while the
    explanation asserted the line-10 information-security analysis items. The
    mechanical check must catch exactly what both AI reviews missed."""
    contexts = [{"source": "信息安全管理_V4.2", "page": 9, "text": MB1_CONTEXT_TEXT}]
    violations = explanation_window_violations(mb1_selection(9), contexts)
    assert violations
    assert all(item["source"] == 1 and item["line"] == 10 for item in violations)
    assert all(item["ask"] == MB1_QUESTION for item in violations)


def test_window_check_passes_when_the_explanation_stays_inside_the_selected_lines():
    """The corrected M-B1 replay (window extended to line 10) must stay clean."""
    contexts = [{"source": "信息安全管理_V4.2", "page": 9, "text": MB1_CONTEXT_TEXT}]
    assert explanation_window_violations(mb1_selection(10), contexts) == []


def test_window_check_ignores_parts_without_an_explanation():
    contexts = [{"source": "信息安全管理_V4.2", "page": 9, "text": MB1_CONTEXT_TEXT}]
    selection = json.dumps({"parts": [{"ask": MB1_QUESTION, "ranges": [{"source": 1, "start": 1, "end": 9}]}]},
                           ensure_ascii=False)
    assert explanation_window_violations(selection, contexts) == []


def test_renderer_protocol_rejection_is_observable_without_the_app_wrapper():
    """Dispatch 2026-12-05 batch B CISP-06-02: the frozen relation executor calls
    render_course_question_parts inline (no render_selection_with_receipt), so the
    protocol rejection was fail-closed but the empty_ranges_with_explanation trace
    outcome never persisted (results showed only graph failed). The renderer itself
    must observe the violation so every dispatch path leaves the trace outcome."""
    from agents.tracing import RequestTrace, current_trace

    question = "这份资料是否要求所有系统每周必须完成一次渗透测试？"
    part = {"ask": question, "ranges": [],
            "explanation": "所选资料仅说明渗透测试是一种评估方法，未规定每周频次。"}
    trace = RequestTrace("executor-inline-fixture")
    token = current_trace.set(trace)
    try:
        with pytest.raises(ValueError, match="empty ranges must omit the explanation"):
            render_course_question_parts(json.dumps({"parts": [part]}, ensure_ascii=False), question, [],
                                          allow_qualified=True, allow_explanation=True)
    finally:
        current_trace.reset(token)
    outcomes = {(event["stage"], event["outcome"]) for event in trace.events}
    assert ("answer_renderer", "empty_ranges_with_explanation") in outcomes


def test_renderer_rejects_the_relation_check_replay_shape_with_a_trace_outcome():
    """The relation-check baseline render (dispatch executor passes the first-pass
    selection through render_course_answer_with_relation_check for relation
    questions) must also leave the trace outcome when the model output violates
    the empty-ranges protocol."""
    from agents.tracing import RequestTrace, current_trace
    from scripts.course_relation_check import render_course_answer_with_relation_check

    question = "业务连续性与业务连续性管理分别是什么？两者有什么关系？"
    part = {"ask": "两者有什么关系", "ranges": [],
            "explanation": "并列定义不足以推出两者关系，该项缺证。"}
    trace = RequestTrace("relation-replay-fixture")
    token = current_trace.set(trace)
    try:
        with pytest.raises(ValueError, match="empty ranges must omit the explanation"):
            render_course_answer_with_relation_check(
                json.dumps({"parts": [part]}, ensure_ascii=False), None, question, [])
    finally:
        current_trace.reset(token)
    outcomes = {(event["stage"], event["outcome"]) for event in trace.events}
    assert ("answer_renderer", "empty_ranges_with_explanation") in outcomes
