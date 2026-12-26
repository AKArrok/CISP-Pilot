"""Mock HTTP service receipts persist through the real owned graph trace."""
import asyncio
import json
import threading

import httpx
from langchain_core.messages import AIMessage
from openai import OpenAI

import config
import llms
from agents import graph
from agents.tracing import RequestTrace, current_trace
from test_chat_sql_recovery import local_chat as local_chat, events
from test_http_identity import accounts as accounts


def test_empty_rerank_does_not_claim_cache_hit(monkeypatch):
    monkeypatch.setattr(config, "RERANK_CACHE_ENABLED", False)
    trace = RequestTrace("empty-service")
    token = current_trace.set(trace)
    try:
        reranker = llms.DashScopeReranker.__new__(llms.DashScopeReranker)
        assert reranker.rerank("private", []) == []
    finally:
        current_trace.reset(token)
    assert trace.snapshot()["service_calls"] == []
    assert trace.snapshot()["events"][-1]["outcome"] == "skipped_empty"


def test_sdk_embedding_receipt_survives_graph_sql_and_owner_read(local_chat, monkeypatch):
    (_, clients, threads), _ = local_chat
    monkeypatch.setattr(config, "EMBEDDING_CACHE_ENABLED", False)
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            "object": "list", "model": "actual-embedding",
            "data": [{"object": "embedding", "index": 0, "embedding": [0.5]}],
            "usage": {"prompt_tokens": 7, "total_tokens": 7},
        })

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with OpenAI(api_key="test-private-key", http_client=client, max_retries=0) as sdk:
            embedder = llms.DashScopeEmbeddings.__new__(llms.DashScopeEmbeddings)
            embedder.client = sdk
            embedder.model = "requested-embedding"
            embedder.dimension = 1
            embedder.request_interval = embedder.max_retries = embedder.max_backoff = 0
            embedder._last_request_at = 0
            embedder._cache = {}
            embedder._cache_lock = threading.Lock()

            async def reply(state):
                assert await asyncio.to_thread(embedder.embed_documents, ["private input"]) == [[0.5]]
                return {"answer": "private answer", "messages": [AIMessage(content="private answer")], "usage": {}}

            monkeypatch.setattr(graph, "chitchat", reply)
            response = clients[0].post("/chat/stream", json={"query": "private question", "thread_id": threads[0]})
    assert events(response)[-1] == {"type": "done"}
    request_id = response.headers["x-request-id"]
    saved = clients[0].get(f"/api/traces/{request_id}")
    assert saved.headers["cache-control"] == "no-store"
    trace = saved.json()["trace"]
    assert len(requests) == len(trace["service_calls"]) == 1
    call = trace["service_calls"][0]
    assert call["kind"] == "embedding" and call["client_backend"] == "dashscope"
    assert call["stage"] == "chitchat" and call["status"] == "completed"
    assert call["requested_model"] == "requested-embedding"
    assert call["response_model"] == "actual-embedding"
    assert call["usage"] == {"prompt_tokens": 7, "completion_tokens": None, "total_tokens": 7}
    assert call["response_observed"] is True
    assert trace["conversation_commit"] == "confirmed"
    assert trace["cost"] == {"amount": None, "currency": None, "rate_source": None,
                             "status": "unknown_unbound_pricing", "scope": "observed_receipts_not_provider_invoice"}
    assert not any(secret in json.dumps(trace) for secret in ["private input", "private question", "private answer", "test-private-key"])
    assert clients[1].get(f"/api/traces/{request_id}").status_code == 404
