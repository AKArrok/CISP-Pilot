"""Exercise a client disconnect on a loopback TCP connection, without model calls."""
import asyncio
import json
import socket

import httpx
import pytest
import uvicorn

import config
import server
from agents import graph
from test_chat_sql_recovery import local_chat as local_chat
from test_http_identity import accounts as accounts


@pytest.mark.parametrize("disconnect", [True, False], ids=["client-close", "server-deadline"])
def test_interrupt_releases_graph_and_allows_next_turn(local_chat, monkeypatch, disconnect):
    (_, clients, threads), _ = local_chat
    owner = clients[0]
    answer = graph.chitchat
    original_timeout = config.CHAT_TIMEOUT_SECONDS

    async def exercise(sock):
        started, released = asyncio.Event(), asyncio.Event()

        async def pending(state):
            if state["question"] != "pending":
                return await answer(state)
            try:
                started.set()
                await asyncio.Future()
            finally:
                released.set()

        monkeypatch.setattr(graph, "chitchat", pending)
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        monkeypatch.setattr(config, "CISP_PUBLIC_ORIGIN", origin)
        service = uvicorn.Server(uvicorn.Config(server.app, lifespan="off", log_config=None,
                                                ws="none", timeout_graceful_shutdown=3))
        task = asyncio.create_task(service.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(5):
                while not service.started:
                    if task.done():
                        await task
                        raise AssertionError("Server stopped before startup")
                    await asyncio.sleep(.01)
            headers = {"Origin": origin, "X-CSRF-Token": owner.headers["X-CSRF-Token"]}
            async with httpx.AsyncClient(base_url=origin, trust_env=False, headers=headers,
                                         cookies=dict(owner.cookies), timeout=10) as client:
                payload = {"thread_id": threads[0], "query": "pending"}
                if not disconnect:
                    monkeypatch.setattr(config, "CHAT_TIMEOUT_SECONDS", 2)
                async with client.stream("POST", "/chat/stream", json=payload) as response:
                    assert response.status_code == 200
                    request_id = response.headers["x-request-id"]
                    lines = response.aiter_lines()
                    async for line in lines:
                        if line.startswith("data: ") and json.loads(line[6:])["type"] == "intent":
                            break
                    else:
                        raise AssertionError("Missing intent before disconnect")
                    await asyncio.wait_for(started.wait(), 5)
                    if not disconnect:
                        remaining = [json.loads(line[6:])["type"] async for line in lines
                                     if line.startswith("data: ")]
                        assert remaining[-1] == "error" and "done" not in remaining
                await asyncio.wait_for(released.wait(), 5)
                async with asyncio.timeout(5):
                    while True:
                        trace = (await client.get(f"/api/traces/{request_id}")).json()
                        if trace["status"] != "running":
                            break
                        await asyncio.sleep(.02)
                assert trace["status"] == ("cancelled" if disconnect else "failed")
                assert trace["trace"]["conversation_commit"] == "not_confirmed"
                params = {"thread_id": threads[0]}
                assert (await client.get("/api/history", params=params)).json() == []
                monkeypatch.setattr(config, "CHAT_TIMEOUT_SECONDS", original_timeout)
                followup = await client.post("/chat/stream", json={**payload, "query": "next"})
                assert '"type": "done"' in followup.text
                history = (await client.get("/api/history", params=params)).json()
                assert [row["content"] for row in history] == ["next", "reply:next"]
        finally:
            service.should_exit = True
            await task

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        asyncio.run(exercise(sock))
