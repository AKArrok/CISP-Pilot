"""Permanent provider errors must leave an attempt for structured fallback."""
import asyncio
import httpx
import pytest
from langchain_core.messages import AIMessage
from openai import BadRequestError, APIStatusError
from pydantic import BaseModel

import llms
from agents.budget import RequestBudget, current_budget


def provider_error(status):
    request = httpx.Request("POST", "https://provider.invalid/chat/completions")
    response = httpx.Response(status, request=request)
    cls = BadRequestError if status == 400 else APIStatusError
    return cls("response_format unavailable", response=response, body=None)


@pytest.mark.parametrize("status", [400, 401, 403, 422])
def test_permanent_status_is_not_retried(status):
    class Model:
        calls = 0

        def invoke(self, messages, **kwargs):
            self.calls += 1
            raise provider_error(status)

    model = Model()
    token = current_budget.set(RequestBudget())
    try:
        with pytest.raises(APIStatusError):
            llms.llm_invoke_with_retry(model, [], max_retries=2)
        assert model.calls == 1
        assert current_budget.get().snapshot()["total_calls"] == 1
    finally:
        current_budget.reset(token)


def test_rejected_native_format_can_fallback_within_two_attempts():
    class Parsed(BaseModel):
        intent: str

    class Native:
        def invoke(self, messages, **kwargs):
            raise provider_error(400)

    class JsonMode:
        def invoke(self, messages, **kwargs):
            return AIMessage(content='{"intent":"knowledge"}')

    class Model:
        def with_structured_output(self, schema):
            return Native()

        def bind(self, **kwargs):
            assert kwargs == {"response_format": {"type": "json_object"}}
            return JsonMode()

    budget = RequestBudget(max_attempts_per_call=2)
    token = current_budget.set(budget)
    try:
        assert llms.invoke_structured(Model(), Parsed, []).intent == "knowledge"
        assert budget.snapshot()["total_calls"] == 2
        assert not budget.snapshot()["closed"]
    finally:
        current_budget.reset(token)


@pytest.mark.parametrize("status", [429, 500, 502])
def test_transient_status_still_retries(status):
    class Model:
        calls = 0

        def invoke(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise provider_error(status)
            return AIMessage(content="ok")

    model = Model()
    token = current_budget.set(RequestBudget())
    try:
        assert llms.llm_invoke_with_retry(model, []).content == "ok"
        assert model.calls == 2
        assert current_budget.get().snapshot()["total_calls"] == 2
    finally:
        current_budget.reset(token)


def test_async_permanent_status_is_not_retried():
    class Model:
        calls = 0

        async def ainvoke(self, messages, **kwargs):
            self.calls += 1
            raise provider_error(400)

    model = Model()
    token = current_budget.set(RequestBudget())
    try:
        with pytest.raises(BadRequestError):
            asyncio.run(llms.llm_ainvoke_with_retry(model, []))
        assert model.calls == 1
        assert current_budget.get().snapshot()["total_calls"] == 1
    finally:
        current_budget.reset(token)
