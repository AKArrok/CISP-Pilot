"""Provider observations retain receipts without storing inputs or credentials."""
import asyncio
import json

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_openai import ChatOpenAI
from pydantic import BaseModel
from tenacity import retry, stop_after_attempt, retry_if_exception_type, wait_none
from openai import APIError

import llms
from agents import evidence
from agents.tracing import RequestTrace, current_trace
from retrieval import reranker
from test_chat_sql_recovery import local_chat as local_chat, events
from test_http_identity import accounts as accounts


@pytest.fixture
def traced():
    trace = RequestTrace("test")
    token = current_trace.set(trace)
    try:
        yield trace
    finally:
        current_trace.reset(token)


def raw_reply():
    return AIMessage(content="private answer", response_metadata={"model_name": "actual-model", "api_key": "secret"},
                     usage_metadata={"input_tokens": 3, "output_tokens": 2, "total_tokens": 5})


def test_sync_retry_keeps_failed_attempt_unknown(traced, monkeypatch):
    attempts = []

    class Model:
        model_name = "requested-model"

        def invoke(self, messages, **kwargs):
            attempts.append(messages)
            if len(attempts) == 1:
                raise APIError("secret", request=httpx.Request("POST", "https://private.example"), body=None)
            return raw_reply()

    monkeypatch.setattr(llms, "_make_retry", lambda count: retry(stop=stop_after_attempt(count), wait=wait_none(),
                         retry=retry_if_exception_type(APIError), reraise=True))
    llms.llm_invoke_with_retry(Model(), [HumanMessage(content="private question")], max_retries=2)
    calls = traced.snapshot()["model_calls"]
    assert [call["status"] for call in calls] == ["failed", "completed"]
    assert calls[0]["usage"] == {"prompt_tokens": None, "completion_tokens": None}
    assert calls[1]["usage"] == {"prompt_tokens": 3, "completion_tokens": 2}
    assert calls[1]["requested_model"] == "requested-model"
    assert calls[1]["response_model"] == "actual-model"
    assert "secret" not in json.dumps(calls) and "private question" not in json.dumps(calls)


@pytest.mark.parametrize("mode", ["parsed", "parse_failure"])
def test_callback_retains_raw_receipt_after_structured_parse(traced, mode):
    class Parsed(BaseModel):
        intent: str

    class Model:
        model_name = "requested-model"

        def invoke(self, _, config):
            config["callbacks"][0].on_llm_end(LLMResult(generations=[[ChatGeneration(message=raw_reply())]]))
            if mode == "parse_failure":
                raise ValueError("private parsed answer")
            return Parsed(intent="knowledge")

    if mode == "parse_failure":
        with pytest.raises(ValueError):
            llms.llm_invoke_with_retry(Model(), [], max_retries=1)
    else:
        assert llms.llm_invoke_with_retry(Model(), [], max_retries=1).intent == "knowledge"
    call = traced.snapshot()["model_calls"][0]
    assert call["status"] == ("failed" if mode == "parse_failure" else "completed")
    assert call["response_observed"] is True
    assert call["usage"] == {"prompt_tokens": 3, "completion_tokens": 2}


def test_real_chatopenai_structured_callback_with_mock_http(traced):
    class Parsed(BaseModel):
        intent: str

    def respond(request):
        return httpx.Response(200, json={"id": "test", "object": "chat.completion", "created": 1,
             "model": "actual-model", "choices": [{"index": 0, "message": {"role": "assistant", "content": '{"intent":"knowledge"}'},
                                                       "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 7, "completion_tokens": 4, "total_tokens": 11}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        model = ChatOpenAI(model="gpt-4o-mini", api_key="test-key", max_retries=0, http_client=client)
        assert llms.invoke_structured(model, Parsed, [HumanMessage(content="private question")]).intent == "knowledge"
    call = traced.snapshot()["model_calls"][0]
    assert call["requested_model"] == "gpt-4o-mini"
    assert call["response_model"] == "actual-model"
    assert call["usage"] == {"prompt_tokens": 7, "completion_tokens": 4}


def test_async_cancellation_keeps_unknown_receipt(traced):
    class Model:
        async def ainvoke(self, _, **kwargs):
            raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(llms.llm_ainvoke_with_retry(Model(), [], max_retries=1))
    call = traced.snapshot()["model_calls"][0]
    assert call["status"] == "cancelled" and call["response_model"] is None
    assert call["usage"]["prompt_tokens"] is None


def test_evidence_call_is_traced_once(traced):
    class Model:
        async def ainvoke(self, _, **kwargs):
            return AIMessage(content='{"action":"finish"}')

    asyncio.run(evidence.run_evidence_agent("private", model=Model(), search=lambda *_: None))
    assert len(traced.snapshot()["model_calls"]) == 1
    assert traced.snapshot()["model_calls"][0]["response_observed"] is True
    assert traced.snapshot()["model_calls"][0]["usage"]["completion_tokens"] is None


def test_trace_cap_is_observation_cap_and_snapshots_are_detached(traced):
    for _ in range(34):
        call = traced.start_model_call("https://secret.example")
        traced.finish_model_call(call, "completed", raw_reply())
    snapshot = traced.snapshot()
    assert len(snapshot["model_calls"]) == 32 and snapshot["dropped_model_calls"] == 2
    assert snapshot["model_calls"][0]["requested_model"] is None
    snapshot["model_calls"][0]["usage"]["prompt_tokens"] = 99
    assert traced.snapshot()["model_calls"][0]["usage"]["prompt_tokens"] == 3


@pytest.mark.parametrize("mode", ["failure", "invalid", "success"])
def test_rerank_internal_degradation_is_observed(traced, monkeypatch, mode):
    import config
    monkeypatch.setattr(config, "RERANK_BACKEND", "dashscope")

    def scores(*_):
        if mode == "failure":
            raise RuntimeError("private backend secret")
        return [] if mode == "invalid" else [0.1, 0.9]

    monkeypatch.setattr(reranker, "_rerank_remote", scores)
    result = reranker.rerank("private query", [{"id": "a"}, {"id": "b"}], 2)
    assert len(result) == 2
    observed = traced.snapshot()["events"]
    assert observed[-1]["outcome"] == {"failure": "failed_degraded", "invalid": "unavailable_or_invalid_scores_degraded",
                                        "success": "scores_received"}[mode]
    assert "secret" not in json.dumps(observed)


def test_http_graph_persists_actual_model_receipt(local_chat, monkeypatch):
    from agents import graph
    (_, clients, threads), _ = local_chat

    class Model:
        model_name = "requested-model"

        async def ainvoke(self, _, **kwargs):
            return raw_reply()

    async def reply(state):
        response = await llms.llm_ainvoke_with_retry(Model(), state["messages"], max_retries=1)
        return {"answer": response.content, "messages": [response], "usage": {}}

    monkeypatch.setattr(graph, "chitchat", reply)
    response = clients[0].post("/chat/stream", json={"query": "private question", "thread_id": threads[0]})
    assert events(response)[-1] == {"type": "done"}
    trace = clients[0].get(f"/api/traces/{response.headers['x-request-id']}").json()
    call = trace["trace"]["model_calls"][0]
    assert call["stage"] == "chitchat"
    assert call["requested_model"] == "requested-model"
    assert call["response_model"] == "actual-model"
    assert call["usage"] == {"prompt_tokens": 3, "completion_tokens": 2}
    assert trace["trace"]["conversation_commit"] == "confirmed"
    assert "private question" not in json.dumps(trace) and "private answer" not in json.dumps(trace)
    assert clients[1].get(f"/api/traces/{response.headers['x-request-id']}").status_code == 404
