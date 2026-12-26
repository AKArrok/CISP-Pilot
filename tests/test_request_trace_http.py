"""Real graph traces remain private and distinguish observation from commit."""
import asyncio
import json
from uuid import UUID

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError

from agents import graph, memory
from agents.tracing import RequestTrace, current_trace
from storage import db, request_traces
import server
from test_chat_sql_recovery import local_chat as local_chat, events
from test_http_identity import accounts as accounts


def test_real_graph_owned_durable_trace(local_chat):
    (_, clients, threads), _ = local_chat
    response = clients[0].post("/chat/stream", json={"thread_id": threads[0], "query": "private question"},
                               headers={"X-Request-ID": "untrusted-id"})
    request_id = response.headers["x-request-id"]
    assert str(UUID(request_id)) == request_id
    output = events(response)
    assert output[-1] == {"type": "done"}
    receipt = next(row for row in output if row["type"] == "trace")
    assert receipt == {"type": "trace", "request_id": request_id, "trace_persisted": True,
                       "conversation_commit": "confirmed"}
    response = clients[0].get(f"/api/traces/{request_id}")
    assert response.headers["cache-control"] == "no-store"
    trace = response.json()
    assert trace["status"] == "completed"
    observations = trace["trace"]["events"]
    for stage in ("history", "graph", "route", "chitchat", "persist"):
        assert {"started", "completed"} <= {row["outcome"] for row in observations if row["stage"] == stage}
    assert "private question" not in json.dumps(trace)
    assert clients[1].get(f"/api/traces/{request_id}").status_code == 404
    assert clients[0].get("/api/traces/unknown").status_code == 404
    old_engine = db.get_engine()
    reopened = create_engine(old_engine.url)
    db.override_engine(reopened)
    try:
        assert clients[0].get(f"/api/traces/{request_id}").json() == trace
    finally:
        db.override_engine(old_engine)
        reopened.dispose()


def test_graph_failure_is_safe_and_durable(local_chat, monkeypatch):
    (_, clients, threads), _ = local_chat

    async def failure(_):
        raise RuntimeError("private provider credential")

    monkeypatch.setattr(graph, "chitchat", failure)
    response = clients[0].post("/chat/stream", json={"thread_id": threads[0], "query": "test"})
    output = events(response)
    assert output[-1]["type"] == "error"
    assert output[-1]["trace_persisted"] is True
    assert output[-1]["conversation_commit"] == "not_confirmed"
    assert not any(row["type"] == "done" for row in output)
    trace = clients[0].get(f"/api/traces/{response.headers['x-request-id']}").json()
    assert trace["status"] == "failed"
    assert "private provider credential" not in json.dumps([trace, output])


def test_trace_write_failure_does_not_invent_durability(local_chat, monkeypatch):
    (_, clients, threads), _ = local_chat

    def failure(*_, **__):
        raise OperationalError("private sql", {}, Exception("private password"))

    monkeypatch.setattr(request_traces, "update", failure)
    response = clients[0].post("/chat/stream", json={"thread_id": threads[0], "query": "test"})
    output = events(response)
    receipt = next(row for row in output if row["type"] == "trace")
    assert receipt["trace_persisted"] is False
    assert receipt["conversation_commit"] == "confirmed"
    assert output[-1] == {"type": "done"}
    assert clients[0].get(f"/api/traces/{receipt['request_id']}").status_code == 404


def test_history_failure_records_failed_trace(local_chat, monkeypatch):
    (_, clients, threads), _ = local_chat
    monkeypatch.setattr(memory, "load_short_context", lambda *_, **__: (_ for _ in ()).throw(RuntimeError("secret")))
    response = clients[0].post("/chat/stream", json={"thread_id": threads[0], "query": "test"})
    assert response.status_code == 503
    assert response.json()["trace_persisted"] is True
    trace = clients[0].get(f"/api/traces/{response.headers['x-request-id']}").json()
    assert trace["status"] == "failed"
    assert trace["trace"]["conversation_commit"] == "not_confirmed"
    assert "secret" not in json.dumps(trace)


def test_trace_bounds_and_thread_context_propagation():
    async def run():
        trace = RequestTrace("test")
        token = current_trace.set(trace)
        try:
            from agents.tracing import observe
            await asyncio.to_thread(observe, "conversation_commit", "confirmed")
            for _ in range(200):
                trace.observe("retrieve", "completed")
            snapshot = trace.snapshot()
            assert snapshot["conversation_commit"] == "confirmed"
            assert len(snapshot["events"]) == 128
            assert snapshot["dropped_events"] == 73
        finally:
            current_trace.reset(token)
    asyncio.run(run())


@pytest.mark.parametrize("stage", ["sql_commit", "optional_memory"])
def test_trace_distinguishes_commit_failure_and_optional_degradation(local_chat, monkeypatch, stage):
    (_, clients, threads), _ = local_chat
    engine = db.get_engine()

    def fault(*args, **kwargs):
        raise RuntimeError("optional secret")

    def insert_fault(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO conversations") and "assistant" in parameters:
            raise OperationalError("private sql", {}, Exception("secret"))

    if stage == "sql_commit":
        event.listen(engine, "before_cursor_execute", insert_fault)
    else:
        monkeypatch.setattr(memory, "_save_vector_round", fault)
    try:
        response = clients[0].post("/chat/stream", json={"thread_id": threads[0], "query": "test"})
    finally:
        if stage == "sql_commit":
            event.remove(engine, "before_cursor_execute", insert_fault)
    output = events(response)
    trace = clients[0].get(f"/api/traces/{response.headers['x-request-id']}").json()
    assert trace["status"] == ("failed" if stage == "sql_commit" else "completed")
    assert trace["trace"]["conversation_commit"] == ("not_confirmed" if stage == "sql_commit" else "confirmed")
    assert output[-1]["type"] == ("error" if stage == "sql_commit" else "done")
    if stage == "optional_memory":
        assert any(row["stage"] == "long_memory_write" and row["outcome"] == "degraded"
                   for row in trace["trace"]["events"])


def test_closed_stream_records_cancelled_without_claiming_rollback(local_chat):
    (users, clients, threads), _ = local_chat

    async def run():
        response = await server.chat_stream(server.ChatRequest(thread_id=threads[0], query="test"), users[0])
        first = await anext(response.body_iterator)
        assert '"type": "intent"' in first
        await response.body_iterator.aclose()
        assert current_trace.get() is None
        return response.headers["x-request-id"]

    request_id = asyncio.run(run())
    trace = clients[0].get(f"/api/traces/{request_id}").json()
    assert trace["status"] == "cancelled"
    assert trace["trace"]["conversation_commit"] == "not_confirmed"


def test_history_task_cancellation_leaves_terminal_trace(local_chat, monkeypatch):
    (users, _, threads), _ = local_chat

    async def run():
        started = asyncio.Event()

        class WaitingGraph:
            async def aget_state(self, _):
                started.set()
                await asyncio.Future()

        monkeypatch.setattr(server.SessionStore, "get", lambda *_: WaitingGraph())
        task = asyncio.create_task(server.chat_stream(server.ChatRequest(thread_id=threads[0], query="test"), users[0]))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    from sqlalchemy import select
    from storage.models import RequestTrace as TraceRow

    with db.session() as session:
        row = session.scalars(select(TraceRow).where(TraceRow.thread_id == threads[0])).one()
        assert row.status == "cancelled"
        trace = json.loads(row.trace_json)
    assert trace["events"][-1]["stage"] == "history"
    assert trace["events"][-1]["outcome"] == "cancelled"
    assert trace["conversation_commit"] == "not_confirmed"
