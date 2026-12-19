import json

import pytest

from tests.eval_qa_verdict import summarize, verdict
from tests.eval_qa_windows import selection
from scripts.course_excerpt_answer import render_course_question_parts


def judge(**kw):
    values = dict(support=True, complete=True, citation=True, gap=False, reason="checked")
    return verdict(json.dumps({**values, **kw}))


def test_strict_requires_all_dimensions_and_typed_values():
    assert judge()["strict"]
    for field in ("support", "complete", "citation"):
        assert not judge(**{field: False})["strict"]
        assert judge(**{field: "true"}) is None
    assert not judge(gap=True)["strict"]
    assert verdict("not json") is None


def test_missing_pair_and_new_incomplete_block_claims():
    rows = [dict(changed=True, original=judge(support=False), guarded=judge()),
            dict(changed=False, original=None, guarded=None)]
    assert summarize(rows)["improvement"]
    rows.append(dict(changed=True, original=judge(citation=False), guarded=None))
    assert not summarize(rows)["improvement"]
    rows[-1]["guarded"] = judge(complete=False)
    result = summarize(rows)
    assert result["strict_wins"] == 1 and result["complete_losses"] == 1 and not result["improvement"]
    assert result["n"] == 3 and result["paired"] == 2


@pytest.mark.parametrize("bad", [None, "invalid", '{"parts":[]}'])
def test_missing_is_not_retrieval_failure(bad):
    flags, answer = selection(bad, "谁？", [dict(id="x", parent_id="a", text="段落")], {"a"})
    assert answer is None and flags["retrieved"]
    assert flags["missing" if bad is None else "rejected"]


def test_source_selected_is_distinct_from_retrieved():
    q = "谁？"
    cs = [dict(id=k, text="合成原文", source="手册", page=i) for i, k in enumerate("xy", 1)]
    raw = json.dumps(dict(parts=[dict(ask=q, ranges=[dict(source=2, start=1, end=1)])]))
    flags, answer = selection(raw, q, cs, {"x"})
    assert answer and flags["retrieved"] and not flags["selected"]


def test_adjoining_group_is_not_shown_by_default():
    cs = [dict(source="合成", page=1, text="蓝组每天九时提交日报。\n绿组每天十时提交日报。")]
    q = "蓝组何时提交？"
    raw = json.dumps(dict(parts=[dict(ask=q, ranges=[dict(source=1, start=1, end=1)],
                                      explanation="蓝组每天十时提交日报。")]))
    options = dict(allow_explanation=True, guard_window=True)
    assert "绿组" not in render_course_question_parts(raw, q, cs, **options)
    trial = render_course_question_parts(raw, q, cs, adjacent=True, **options)
    assert "相邻原文：绿组" in trial and "蓝组每天十时" not in trial
