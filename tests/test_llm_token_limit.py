"""Explicit DeepSeek token limits must use the provider's request field."""

import pytest
from langchain_core.messages import HumanMessage

import config
from llms import get_answer_llm, get_simple_llm, reset_llms


@pytest.mark.parametrize("factory", [get_answer_llm, get_simple_llm])
def test_explicit_token_limit_uses_deepseek_max_tokens(factory, monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "test-key")
    reset_llms()
    llm = factory(max_tokens=80, max_retries=0)

    payload = llm._get_request_payload([HumanMessage(content="probe")])

    assert payload["extra_body"]["max_tokens"] == 80
    assert payload.get("max_completion_tokens") is None
    reset_llms()


def test_conflicting_token_limits_are_rejected(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "test-key")
    reset_llms()

    with pytest.raises(ValueError, match="only once"):
        get_simple_llm(max_tokens=80, extra_body={"max_tokens": 100})

    reset_llms()
