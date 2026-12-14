import json
from unittest.mock import patch

import pytest

from scripts.course_excerpt_answer import render_course_question_parts
from scripts.course_relation_check import render_course_answer_with_relation_check
from tests.demo_course_guard import demo


def test_demo_distinguishes_citation_identity_from_line_support():
    result = demo()
    assert result["citation_matches"] and result["outside_lines"] == [2]
    assert "十时" in result["before"] and "十时" not in result["after"]
    assert "蓝组每天九时提交日报。 [资料1]" in result["after"]
    assert "《合成交接手册》第3页" in result["after"]
    assert "根据交接手册" in result["control"]


CONTEXTS = [{"text": "监测记录设备状态。\n巡查降低遗漏概率。", "source": "合成", "page": 1}]
RANGE = {"source": 1, "start": 1, "end": 1}


def render(*parts, guard=True):
    return render_course_question_parts(
        json.dumps({"parts": parts}), "监测？监测？", CONTEXTS,
        allow_explanation=True, guard_window=guard,
    )


def test_guard_scopes_duplicate_anchors_preserves_quotes_and_trace():
    good = dict(ask="监测？", ranges=[RANGE], explanation="仅监测记录设备状态。")
    bad = dict(good, explanation="巡查降低遗漏概率。")
    assert "巡查" in render(good, bad, guard=False)
    with patch("scripts.course_excerpt_answer.observe") as event:
        answer = render(good, bad)
        event.assert_called_once_with("answer_renderer", "outside_window_excerpt_only")
    assert "巡查" not in answer
    assert "仅监测记录设备状态。" in answer
    assert "监测记录设备状态。 [资料1]" in answer
    assert "相关原文见前面的引文" in answer


@pytest.mark.parametrize("ranges", [[], [{"source": 1, "start": 1, "end": 99}]])
def test_guard_never_repairs_invalid_selection(ranges):
    with pytest.raises(ValueError):
        render(dict(ask="监测？", ranges=ranges, explanation="巡查降低遗漏概率。"))


def test_guard_checks_final_relationship_and_keeps_qualification():
    question = "监测与减少漏报有什么关系？"
    part = dict(ask=question, ranges=[RANGE])
    checked = dict(part, status="conditional", explanation="巡查降低遗漏概率。")
    result = render_course_answer_with_relation_check(
        json.dumps({"parts": [part]}), json.dumps({"parts": [checked]}),
        question, CONTEXTS, guard_window=True,
    )
    assert "巡查" not in result
    assert "有条件" in result and "监测记录设备状态。" in result
