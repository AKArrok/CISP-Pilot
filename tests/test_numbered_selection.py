import json

import pytest

from agents.numbered_selection import (
    SCHEMA_NAME,
    SYSTEM,
    bind,
    build_selection_schema,
    messages,
    response_format,
    responses_text_format,
    spans,
    validate_selection_against_schema,
)
from scripts.course_excerpt_answer import (
    COURSE_COMPOSED_PARTS_SYSTEM,
    COURSE_SELECTION_EMPTY_RANGES_BAN,
    CourseSelectionRejected,
    render_course_question_parts,
)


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


def test_messages_declare_exact_keys_without_two_item_example_contamination():
    single = messages("对应哪一项？", [dict(source="合成", page=1, text="仅一行。")])
    assert '["1"]' in single[1]["content"]
    assert '"2":null' not in single[1]["content"]
    assert "严禁输出" in SYSTEM
    assert COURSE_SELECTION_EMPTY_RANGES_BAN in COURSE_COMPOSED_PARTS_SYSTEM
    # Fail-closed contract must stay strict: extra key on single-clause question is still rejected.
    with pytest.raises(CourseSelectionRejected):
        bind('{"1":null,"2":null}', "对应哪一项？")


def test_strict_json_schema_blocks_extra_clause_key_and_empty_ranges():
    single_q = "机房抗震及承重要考虑哪些设防类别和使用因素？"
    contexts = [dict(source="物理安全", page=6, text="抗震设防类别分为甲乙丙丁四类。")]
    schema = build_selection_schema(single_q, contexts)

    assert schema["additionalProperties"] is False
    assert schema["required"] == ["1"]
    assert list(schema["properties"].keys()) == ["1"]
    source_rule = schema["properties"]["1"]["anyOf"][1]["properties"]["ranges"]["items"]["properties"]["source"]
    assert source_rule == {"type": "integer", "minimum": 1, "maximum": 1}

    # Valid single-clause payloads pass schema validation
    validate_selection_against_schema('{"1":null}', schema)
    validate_selection_against_schema(
        '{"1":{"ranges":[{"source":1,"start":1,"end":1}],"explanation":"甲乙丙丁四类。"}}',
        schema,
    )

    # Q35 regression payload ("2": null extra key) and empty ranges are rejected by schema
    with pytest.raises(ValueError, match="required keys"):
        validate_selection_against_schema(
            '{"1":{"ranges":[{"source":1,"start":1,"end":1}]},"2":null}',
            schema,
        )
    with pytest.raises(ValueError, match="non-empty ranges"):
        validate_selection_against_schema('{"1":{"ranges":[]}}', schema)
    with pytest.raises(ValueError, match="exceeds maximum"):
        validate_selection_against_schema('{"1":{"ranges":[{"source":2,"start":1,"end":1}]}}', schema)

    rf = response_format(single_q, contexts)
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["name"] == SCHEMA_NAME
    assert rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["schema"] == schema

    rf_resp = responses_text_format(single_q, contexts)
    assert rf_resp == {"type": "json_schema", "name": SCHEMA_NAME, "strict": True, "schema": schema}


def test_invoke_responses_structured_enforces_deepseek_flash_and_zero_retries(monkeypatch):
    from types import SimpleNamespace
    import llms

    captured = {}

    class FakeCompletions:
        def create(self, **kwargs):
            captured["create"] = kwargs
            return SimpleNamespace(
                output_text='{"1":{"ranges":[{"source":1,"start":1,"end":1}]}}',
                usage=SimpleNamespace(input_tokens=120, output_tokens=24, total_tokens=144),
            )

    class FakeClient:
        def __init__(self):
            self.responses = FakeCompletions()
            self.with_options_kwargs = None

        def with_options(self, **kwargs):
            self.with_options_kwargs = kwargs
            return self

    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-offline")
    client = FakeClient()
    fmt = responses_text_format("谁负责？", [dict(source="合成", page=1, text="蓝组负责登记。")])
    text, usage = llms.invoke_responses_structured(
        SYSTEM,
        "user payload",
        fmt,
        base_url="https://api.deepseek.com",
        api_key="sk-test-offline",
        model="deepseek-chat",
        max_output_tokens=256,
        client=client,
    )
    assert text == '{"1":{"ranges":[{"source":1,"start":1,"end":1}]}}'
    assert usage == {"prompt_tokens": 120, "completion_tokens": 24, "total_tokens": 144}
    assert client.with_options_kwargs == {"max_retries": 0, "timeout": 60}
    assert captured["create"]["model"] == "deepseek-flash"
    assert captured["create"]["extra_body"] == {"thinking": {"type": "disabled"}}
    assert captured["create"]["text"] == {"format": fmt}
    assert captured["create"]["max_output_tokens"] == 256
    assert captured["create"]["store"] is False


