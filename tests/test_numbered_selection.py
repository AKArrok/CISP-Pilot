import json

import pytest

from agents.numbered_selection import bind, spans
from scripts.course_excerpt_answer import CourseSelectionRejected, render_course_question_parts


def test_anchors_exact_even_when_repeated():
    q = "方案（甲，乙）有哪些？\n如何评估，如何评估？"
    assert list(spans(q).values()) == ["方案（甲，乙）有哪些", "如何评估", "如何评估"]
    raw = bind('{"2":null,"3":null,"1":null}', q)
    assert render_course_question_parts(raw, q, []).count("缺少直接依据") == 3


@pytest.mark.parametrize(
    "raw",
    [
        "{}",
        "[]",
        "null",
        '{"2":null}',
        '{"1":null,"1":null}',
        '{"1":null,"2":null}',
        '{"1":{"ranges":[]}}',
        '{"1":{"ranges":[],"explanation":""}}',
        '{"1":{"ask":"伪造","ranges":[{}]}}',
        '{"1":{"ranges":[{"start":1,"start":2}]}}',
    ],
)
def test_no_partial_duplicate_or_override(raw):
    with pytest.raises(CourseSelectionRejected):
        bind(raw, "对应哪一项？")


def test_original_range_and_window_limits_still_apply():
    q = "谁负责？"
    cs = [dict(source="合成", page=1, text="蓝组负责登记。\n绿组负责验收。")]
    raw = {"1": {"ranges": [dict(source=1, start=1, end=1)], "explanation": "绿组负责验收。"}}
    result = render_course_question_parts(
        bind(json.dumps(raw), q), q, cs, allow_explanation=True, guard_window=True
    )
    assert "蓝组" in result and "绿组" not in result
    raw["1"]["ranges"][0]["end"] = 3
    with pytest.raises(ValueError, match="out of bounds"):
        render_course_question_parts(bind(json.dumps(raw), q), q, cs, allow_explanation=True)
