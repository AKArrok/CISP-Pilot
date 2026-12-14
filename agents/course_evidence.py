"""Answer course questions from numbered source lines in the release candidate."""
import json
import re

from langchain_core.messages import HumanMessage, SystemMessage

from agents.sources import citation_is_verifiable
from agents.usage import add_receipts, receipt
from llms import llm_ainvoke_with_retry
from scripts.course_excerpt_answer import (
    COURSE_SELECTION_EMPTY_RANGES_BAN, number_course_contexts, render_course_question_parts,
)
from scripts.course_relation_check import (
    COURSE_RELATION_CHECK_SYSTEM, build_course_relation_check_message,
    course_relation_questions, render_course_answer_with_relation_check,
)


def render_selection_with_receipt(render, *args, **kwargs):
    """Stay fail-closed on protocol violations but leave a trace outcome.

    The CISP-06-02 freeze-prep retest showed a model returning empty ranges with
    a non-empty explanation. The renderer must keep rejecting that output, and
    the persisted trace must identify it as a model output violation so a retest
    can tell it apart from a system error. Since closeout-runtime-fix-20261206
    the renderer itself observes the violation at every call site (see
    _protocol_violation in scripts/course_excerpt_answer), which also covers
    dispatch executors that call the renderer inline; this wrapper preserves the
    historical call shape and stays a safety net without duplicating the event.
    """
    return render(*args, **kwargs)


LINE_SYSTEM = """你是 CISP 课程资料回答助手。只输出 JSON 对象：
{"parts":[{"ask":"本轮问题中对应要求的原始连续文字","ranges":[{"source":1,"start":2,"end":4}],"explanation":"依据所选原文的说明"}]}。
按顺序覆盖本轮每个独立要求，分别回答定义和关系。ask 逐字来自原问，互不重叠。source 为资料编号，start/end 为连续原文行号。程序回填完整原文及出处。
""" + COURSE_SELECTION_EMPTY_RANGES_BAN + """有证据才写 explanation，不超过360字、不换行、不手写引用标记。关系受到条件或主体限制时，可加 "qualification":"conditional"，解释中保留所有限制。
直接回答资料有依据的部分，逐项指出哪一层判断缺证。有明确反证时解释具体不符。
每句说明都须由实际选择的行支持。举出并列事项时逐一核对完整续行。若该项的适用范围依赖标题，把标题和正文共同选入并在说明中保留限定。
仅选回答本问所需的原文。不同版本表述等价时选完整的一版，条件、主体、效果、可能性及规范强度与原文一致。不同版本实质冲突时注明冲突及各自来源。
关系问项会再独立核对。并列定义不足以推出关系。追问按同组历史理解指代，依据仍限于本轮课程资料。"""

RELATION_SYSTEM = COURSE_RELATION_CHECK_SYSTEM + """
逐项核对选中行是否直接支持所问关系，保留原文的条件、全部主体、共同效果与情态。前面已引的定义无需再引。"""

_EXCLUSIVE = re.compile(
    r"(?:这份|本|该)?(?:课程)?资料(?:是否|有没有)规定(.{2,15}?)只能(?:依靠|依赖)"
    r"(.{2,12}?)(?:措施)?[，,、]与(.{2,12}?)无关[？?]?"
)


def supplemental_course_query(question: str) -> str | None:
    """Search the converse of an exclusive premise without replacing the initial results."""
    match = _EXCLUSIVE.fullmatch(question)
    return " ".join((*match.groups(), "综合考虑")) if match else None


async def answer_from_course_evidence(state, llm, previous_usage):
    contexts, question = state["contexts"], state["question"]
    history = state.get("messages", [])[:-1]
    payload = f"本轮问题\n{question}\n\n{number_course_contexts(contexts)}"
    if history:
        lines = "\n".join(f"{'用户' if isinstance(m, HumanMessage) else '助手'}: {str(m.content)[:300]}"
                          for m in history[-4:])
        payload += "\n\n同组历史（只用于理解指代）\n" + lines
    selector = llm.with_config(tags=["course_evidence_selection"])
    response = await llm_ainvoke_with_retry(selector, [SystemMessage(content=LINE_SYSTEM), HumanMessage(content=payload)])
    selection = str(response.content)
    usage = add_receipts(previous_usage, receipt(response))
    if course_relation_questions(question):
        # Only anchors/ranges go to the independent check. Keep the full first pass for rendering.
        parts = json.loads(selection)["parts"]
        ranges = json.dumps({"parts": [{"ask": p["ask"], "ranges": p["ranges"]} for p in parts]}, ensure_ascii=False)
        previous = (str(history[-2].content), str(history[-1].content)) if len(history) >= 2 else None
        payload = build_course_relation_check_message(question, ranges, contexts, previous)
        checked = await llm_ainvoke_with_retry(selector, [SystemMessage(content=RELATION_SYSTEM), HumanMessage(content=payload)])
        answer = render_selection_with_receipt(
            render_course_answer_with_relation_check, selection, str(checked.content), question, contexts,
            guard_window=True)
        usage = add_receipts(usage, receipt(checked))
    else:
        answer = render_selection_with_receipt(
            render_course_question_parts, selection, question, contexts, allow_qualified=True,
            allow_explanation=True, guard_window=True)
    if "[资料" in answer and not citation_is_verifiable(answer, contexts):
        raise ValueError("Rendered course citation does not match the retrieved source")
    return {"messages": [response.model_copy(update={"content": answer})], "answer": answer, "usage": usage}
