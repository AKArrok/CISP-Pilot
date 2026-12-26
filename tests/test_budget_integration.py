"""Budget limits apply before dispatch and SQL commit, including late threads."""
import asyncio
import threading
from contextvars import copy_context
from types import SimpleNamespace

import httpx
import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import event
from tenacity import wait_none
from openai import APIError

import config
import llms
from agents import graph, memory
from agents.memory import _save_vector_round as real_save_vector_round
from agents.budget import BudgetExceeded, RequestBudget, current_budget
from agents.tracing import RequestTrace, current_trace
from storage import conversations, db
from test_chat_sql_recovery import local_chat as local_chat, events
from test_http_identity import accounts as accounts


def test_chat_retry_and_factory_protocol_limits(monkeypatch):
    budget = RequestBudget(max_calls=4, max_attempts_per_call=2, max_output_tokens=80)
    token = current_budget.set(budget)
    monkeypatch.setattr(config, "LLM_API_KEY", "test-key")
    try:
        llm = llms.get_answer_llm()
        payload = llm._get_request_payload([])
        assert payload["extra_body"]["max_tokens"] == 80
        assert llm.max_retries == 0 and llm.root_client.max_retries == 0
        assert llm.root_async_client.max_retries == 0
        assert llm.request_timeout <= budget.timeout_seconds
        attempts = []

        class Model:
            def invoke(self, _):
                attempts.append(1)
                raise APIError("private", request=httpx.Request("POST", "https://example.invalid"), body=None)

        original_retry = llms.retry
        monkeypatch.setattr(llms, "retry", lambda **kwargs: original_retry(**dict(kwargs, wait=wait_none())))
        with pytest.raises(APIError):
            llms.llm_invoke_with_retry(Model(), [], max_retries=5)
        assert len(attempts) == budget.snapshot()["counts"]["chat"] == 2
    finally:
        current_budget.reset(token)


@pytest.mark.parametrize("provider", [llms.ArkCodingEmbeddings, llms.DashScopeEmbeddings])
def test_embedding_sdk_retry_disabled_and_dispatch_counted(provider):
    budget = RequestBudget(max_calls=1)
    token = current_budget.set(budget)
    options, calls = [], []
    client = SimpleNamespace(embeddings=SimpleNamespace(create=lambda **kwargs: calls.append(kwargs) or "reply"))
    client.with_options = lambda **kwargs: options.append(kwargs) or client
    model = provider.__new__(provider)
    model.client, model.model, model.dimension = client, "test-model", 1
    model.max_retries, model._last_request_at, model.request_interval = 5, 0, 0
    try:
        assert model._create_embeddings(["private"]) == "reply"
        with pytest.raises(BudgetExceeded):
            model._create_embeddings(["private"])
        assert len(calls) == 1
        assert options[0]["max_retries"] == 0
        assert 0 < options[0]["timeout"] <= 60
        assert budget.snapshot()["counts"]["embedding"] == 1
    finally:
        current_budget.reset(token)


def test_rerank_dispatch_count_and_timeout():
    budget = RequestBudget(max_calls=1)
    token = current_budget.set(budget)
    calls = []
    model = llms.DashScopeReranker.__new__(llms.DashScopeReranker)
    model.model, model._url, model._headers = "test", "https://example.invalid", {}
    model.max_retries, model._last_request_at, model.request_interval = 4, 0, 0
    model._client = SimpleNamespace(post=lambda *args, **kwargs: calls.append(kwargs) or httpx.Response(200, json={}))
    try:
        assert model._post("private", ["private"], 1) == {}
        with pytest.raises(BudgetExceeded):
            model._post("private", ["private"], 1)
        assert len(calls) == 1 and calls[0]["timeout"] <= 60
        assert budget.snapshot()["counts"]["rerank"] == 1
    finally:
        current_budget.reset(token)


def test_http_exhaustion_withholds_commit(local_chat, monkeypatch):
    (_, clients, threads), _ = local_chat
    monkeypatch.setattr(config, "CHAT_MAX_CALLS", 1)

    class Model:
        async def ainvoke(self, _, **kwargs):
            return AIMessage(content="reply")

    async def reply(state):
        await llms.llm_ainvoke_with_retry(Model(), [], max_retries=1)
        await llms.llm_ainvoke_with_retry(Model(), [], max_retries=1)

    monkeypatch.setattr(graph, "chitchat", reply)
    response = clients[0].post("/chat/stream", json={"thread_id": threads[0], "query": "test"})
    assert events(response)[-1]["type"] == "error"
    assert conversations.load_history(threads[0]) == []
    trace = clients[0].get(f"/api/traces/{response.headers['x-request-id']}").json()["trace"]
    assert trace["budget"]["reason"] == "call_limit"
    assert trace["budget"]["total_calls"] == 1
    assert trace["conversation_commit"] == "not_confirmed"


def test_timeout_blocks_late_thread_commit(local_chat, monkeypatch):
    (_, clients, threads), _ = local_chat
    monkeypatch.setattr(config, "CHAT_TIMEOUT_SECONDS", 0.05)
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    result = []

    def late_write(state):
        entered.set()
        release.wait(2)
        try:
            memory.save_round(threads[0], "late", "late reply", "chitchat")
        except BudgetExceeded as exc:
            result.append(exc.reason)
        finally:
            finished.set()

    async def reply(state):
        await asyncio.to_thread(late_write, state)
        return {"answer": "late reply"}

    monkeypatch.setattr(graph, "chitchat", reply)
    try:
        response = clients[0].post("/chat/stream", json={"thread_id": threads[0], "query": "test"})
        assert entered.is_set()
        assert events(response)[-1]["type"] == "error"
        trace = clients[0].get(f"/api/traces/{response.headers['x-request-id']}").json()["trace"]
        assert trace["budget"]["reason"] == "deadline"
    finally:
        release.set()
        assert finished.wait(3)
    assert result == ["deadline"]
    assert conversations.load_history(threads[0]) == []


def test_deadline_after_flush_rolls_back_pair(local_chat):
    (_, _, threads), _ = local_chat
    clock = [0.0]
    budget = RequestBudget(timeout_seconds=1, clock=lambda: clock[0])
    token = current_budget.set(budget)
    engine = db.get_engine()

    def expire(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO conversations") and "assistant" in parameters:
            clock[0] = 1

    event.listen(engine, "after_cursor_execute", expire)
    try:
        with pytest.raises(BudgetExceeded):
            conversations.save_round(threads[0], "test", "reply", "chitchat")
    finally:
        event.remove(engine, "after_cursor_execute", expire)
        current_budget.reset(token)
    assert conversations.load_history(threads[0]) == []


def test_observed_output_violation_closes_budget():
    budget = RequestBudget(max_output_tokens=1)
    budget_token = current_budget.set(budget)
    trace_token = current_trace.set(RequestTrace("test"))

    class Model:
        def invoke(self, _, **kwargs):
            return AIMessage(content="private", usage_metadata={"input_tokens": 1, "output_tokens": 2, "total_tokens": 3})

    try:
        with pytest.raises(BudgetExceeded, match="output_limit"):
            llms.llm_invoke_with_retry(Model(), [], max_retries=1)
        assert current_trace.get().snapshot()["model_calls"][0]["usage"]["completion_tokens"] == 2
    finally:
        current_trace.reset(trace_token)
        current_budget.reset(budget_token)


def test_structured_fallback_shares_attempt_limit(monkeypatch):
    from pydantic import BaseModel
    class Parsed(BaseModel):
        value: str

    calls = []
    class Model:
        def with_structured_output(self, _):
            return self
        def bind(self, **kwargs):
            return self
        def invoke(self, _):
            calls.append(1)
            raise APIError("response_format unavailable", request=httpx.Request("POST", "https://example.invalid"), body=None)

    original_retry = llms.retry
    monkeypatch.setattr(llms, "retry", lambda **kwargs: original_retry(**dict(kwargs, wait=wait_none())))
    budget = RequestBudget(max_calls=12, max_attempts_per_call=2)
    token = current_budget.set(budget)
    try:
        with pytest.raises(BudgetExceeded, match="attempt_limit"):
            llms.invoke_structured(Model(), Parsed, [])
        assert len(calls) == budget.snapshot()["total_calls"] == 2
    finally:
        current_budget.reset(token)


@pytest.mark.parametrize("trace_full", [False, True])
def test_output_limit_independent_of_trace_storage(trace_full):
    trace = RequestTrace("test")
    for _ in range(32):
        trace.start_model_call("test")
    budget_token = current_budget.set(RequestBudget(max_calls=40, max_output_tokens=1))
    trace_token = current_trace.set(trace if trace_full else None)
    class Model:
        def invoke(self, _, **kwargs):
            return AIMessage(content="private", usage_metadata={"input_tokens": 1, "output_tokens": 2, "total_tokens": 3})
    try:
        with pytest.raises(BudgetExceeded, match="output_limit"):
            llms.llm_invoke_with_retry(Model(), [], max_retries=1)
    finally:
        current_budget.reset(budget_token)
        current_trace.reset(trace_token)


def test_evidence_factory_clamps_protocol_budget(monkeypatch):
    from agents.evidence import make_model
    monkeypatch.setattr(config, "LLM_API_KEY", "test-key")
    token = current_budget.set(RequestBudget(max_output_tokens=80))
    try:
        model = make_model()
        assert model._get_request_payload([])["extra_body"]["max_tokens"] == 80
        assert model.max_retries == 0
    finally:
        current_budget.reset(token)


def test_optional_memory_budget_failure_does_not_write_fallback(local_chat, monkeypatch):
    (_, _, threads), _ = local_chat
    budget = RequestBudget(max_calls=1)
    budget.reserve("chat")
    token = current_budget.set(budget)
    monkeypatch.setattr(memory, "_save_vector_round", real_save_vector_round)
    writes, fallbacks = [], []
    import numpy as np
    monkeypatch.setattr(memory, "_load_store", lambda: (np.zeros((0, 0)), []))
    monkeypatch.setattr(memory, "_fallback_embed", lambda *_: fallbacks.append(1) or [1.0])
    monkeypatch.setattr(memory, "_save_store", lambda *_: writes.append(1))
    class Embedding:
        model = "test"
        def embed_query(self, _):
            budget.reserve("embedding")
    monkeypatch.setattr(llms, "get_embeddings", lambda: Embedding())
    try:
        memory.save_round(threads[0], "test", "reply", "chitchat")
        assert writes == [] and fallbacks == [] and budget.snapshot()["reason"] == "call_limit"
        assert [row["content"] for row in conversations.load_history(threads[0])] == ["test", "reply"]
    finally:
        current_budget.reset(token)


def test_entered_commit_can_finish_after_budget_cancellation(local_chat):
    (_, _, threads), _ = local_chat
    budget = RequestBudget()
    token = current_budget.set(budget)
    entered, release = threading.Event(), threading.Event()
    failures = []
    engine = db.get_engine()

    def mark(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO conversations"):
            conn.info["budget_test_commit"] = True

    def block_commit(conn):
        if conn.info.pop("budget_test_commit", False):
            entered.set()
            assert release.wait(3)

    def write():
        try:
            conversations.save_round(threads[0], "in flight", "reply", "chitchat")
        except Exception as exc:
            failures.append(exc)

    event.listen(engine, "before_cursor_execute", mark)
    event.listen(engine, "commit", block_commit)
    worker = threading.Thread(target=copy_context().run, args=(write,))
    try:
        worker.start()
        assert entered.wait(3)
        budget.cancel("deadline")
    finally:
        release.set()
        worker.join(3)
        event.remove(engine, "before_cursor_execute", mark)
        event.remove(engine, "commit", block_commit)
        current_budget.reset(token)
    assert not worker.is_alive() and failures == []
    assert [row["content"] for row in conversations.load_history(threads[0])] == ["in flight", "reply"]


def test_factory_sends_output_limit_on_mock_wire(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "test-key")
    bodies = []

    def respond(request):
        import json
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "test", "object": "chat.completion", "created": 1,
                  "model": "test", "choices": [{"index": 0, "message": {"role": "assistant", "content": "reply"},
                                                    "finish_reason": "stop"}],
                  "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

    token = current_budget.set(RequestBudget(max_output_tokens=80, max_calls=1))
    try:
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            model = llms.get_answer_llm(http_client=client)
            assert llms.llm_invoke_with_retry(model, [], max_retries=1).content == "reply"
        assert len(bodies) == 1 and bodies[0]["max_tokens"] == 80
        assert current_budget.get().snapshot()["counts"]["chat"] == 1
    finally:
        current_budget.reset(token)
