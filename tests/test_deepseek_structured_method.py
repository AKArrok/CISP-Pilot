from types import SimpleNamespace
import json

import httpx

from pydantic import BaseModel

import llms
from agents.budget import RequestBudget, current_budget


class Parsed(BaseModel):
    intent: str


def test_deepseek_uses_native_tools_with_one_attempt(monkeypatch):
    methods = []

    class Model:
        model_name = "deepseek-flash"

        def with_structured_output(self, schema, **kwargs):
            methods.append(kwargs.get("method"))
            if kwargs.get("method") != "function_calling":
                raise ValueError("response_format unavailable")
            return self

        def invoke(self, messages, **kwargs):
            return Parsed(intent="knowledge")

    token = current_budget.set(RequestBudget(max_attempts_per_call=1))
    try:
        assert llms.invoke_structured(Model(), Parsed, []).intent == "knowledge"
        assert methods == ["function_calling"]
    finally:
        current_budget.reset(token)


def test_other_providers_keep_existing_method(monkeypatch):
    calls = []
    model = SimpleNamespace(model_name="other-model", with_structured_output=lambda schema: calls.append(schema) or "structured")
    monkeypatch.setattr(llms, "llm_invoke_with_retry", lambda *args, **kwargs: Parsed(intent="knowledge"))
    assert llms.invoke_structured(model, Parsed, []).intent == "knowledge"
    assert calls == [Parsed]


def test_real_sdk_payload_uses_tools_and_disables_thinking(monkeypatch):
    payloads = []

    def handle(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "synthetic", "object": "chat.completion", "created": 0,
            "model": "deepseek-flash", "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None, "tool_calls": [{"id": "tool1", "type": "function",
                    "function": {"name": "Parsed", "arguments": '{"intent":"knowledge"}'}}]}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})

    monkeypatch.setattr(llms, "_simple_llm", None)
    token = current_budget.set(RequestBudget(max_attempts_per_call=1, max_output_tokens=256))
    try:
        with httpx.Client(transport=httpx.MockTransport(handle)) as client:
            model = llms.get_simple_llm(base_url="https://fixture.invalid/v1", api_key="synthetic", model="deepseek-flash",
                                       http_client=client, extra_body={"thinking": {"type": "disabled"}})
            assert llms.invoke_structured(model, Parsed, []).intent == "knowledge"
        assert len(payloads) == 1 and "tools" in payloads[0] and "response_format" not in payloads[0]
        assert payloads[0]["thinking"] == {"type": "disabled"}
        assert payloads[0]["max_tokens"] == 256
    finally:
        current_budget.reset(token)
