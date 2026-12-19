"""Explicit local pytest benchmark. Needs frozen private packets, no model or Redis access."""
import json
from math import ceil
import os
import random
import socket
from threading import Thread
from time import perf_counter, sleep
from unittest.mock import MagicMock

import httpx
from langchain_core.messages import AIMessage
import uvicorn

from agents import course_evidence, graph, memory
import config
import server
from storage import cache, repos
from test_http_identity import accounts as accounts
from tests.eval_qa_cache import BM25Index, HybridRetriever, SETTINGS
from tests.eval_qa_windows import PACKET, load, replay
from scripts.qa_inventory import PRIVATE, ROOT, write


def stats(rows):
    good = [r for r in rows if r["done"]]
    result = dict(n=len(rows), done=len(good), protocol_rejections=len(rows) - len(good),
                  serial_per_second=round(len(rows) / sum(r["total_ms"] / 1000 for r in rows), 2))
    for key in ("first_ms", "total_ms"):
        values = sorted(r[key] for r in good)
        result[key] = [values[ceil(p * len(values)) - 1] for p in (.5, .95)]
    return result


def send(client, user_id, question, expected, mode):
    thread = repos.create_thread(user_id)["id"]
    start = perf_counter()
    first = None
    tokens, events = [], []
    with client.stream("POST", "/chat/stream", json={"thread_id": thread, "query": question}) as stream:
        stream.raise_for_status()
        for line in stream.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            events.append(event)
            if event["type"] == "token":
                if first is None:
                    first = perf_counter()
                tokens.append(event["content"])
    end = perf_counter()
    done = events[-1]["type"] == "done"
    history = client.get("/api/history", params={"thread_id": thread}).raise_for_status().json()
    if expected is None:
        assert not history and not tokens and events[-1].get("code") == "course_selection_rejected"
    else:
        assert done and "".join(tokens) == expected == history[-1]["content"]
    record = client.get("/api/traces/" + stream.headers["X-Request-ID"]).raise_for_status().json()
    assert record["status"] == ("completed" if done else "failed")
    observed = [e["outcome"] for e in record["trace"]["events"] if e["stage"] == "retrieval_cache"]
    assert observed == [mode]
    return dict(done=done, first_ms=round(1000 * (first - start), 3) if first else None,
                total_ms=round(1000 * (end - start), 3))


def test_loopback(accounts, monkeypatch):
    seed = int(os.getenv("CISP_LOOPBACK_SEED", "0"))
    if seed not in (0, 1, 2):
        raise ValueError("Unregistered seed")
    target = PRIVATE / ("loopback.json" if not seed else f"loopback-{seed}.json")
    if target.exists():
        raise FileExistsError("Use an empty private packet directory for a new trial")
    users, clients, _ = accounts
    for key, value in dict(SETTINGS, RETRIEVER_K=6, RATE_LIMIT_PER_MIN=1000,
                           ENABLE_EVIDENCE_SUBAGENT=False, ENABLE_QUERY_VARIANTS=False).items():
        monkeypatch.setattr(config, key, value)
    chunks = load(ROOT / "data/kb_chunks.json")
    engine = HybridRetriever.__new__(HybridRetriever)
    engine._chunks_by_id = {c["id"]: c for c in chunks}
    engine._bm25 = BM25Index.build(chunks)
    engine._dense_degraded = False
    monkeypatch.setattr(HybridRetriever, "_instance", engine)
    requests = load(PACKET / "requests.json")
    answers = {}
    inputs = []
    for i, (case, _, flags, expected) in enumerate(replay(), 1):
        if flags["relation"]:
            continue
        messages = requests[i - 1]["body"]["messages"]
        key = tuple(m["content"] for m in messages)
        answers[key] = load(PACKET / f"{i}-receipt.json")["choices"][0]["message"]["content"]
        inputs.append((i, case["question"], expected))
    assert len(inputs) == len(answers) == 96
    if seed:
        random.Random(seed).shuffle(inputs)

    async def route(_):
        return {"intent": "knowledge", "domain": None}

    async def invoke(_, messages):
        return AIMessage(content=answers[tuple(m.content for m in messages)])

    monkeypatch.setattr(graph, "route", route)
    monkeypatch.setattr(graph, "get_answer_llm", MagicMock())
    monkeypatch.setattr(course_evidence, "llm_ainvoke_with_retry", invoke)
    monkeypatch.setattr(memory, "_save_vector_round", lambda *_: None)
    monkeypatch.setattr(memory, "search_long_memory", lambda *_: [])
    assert isinstance(cache._client, cache._MemClient)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        monkeypatch.setattr(config, "CISP_PUBLIC_ORIGIN", origin)
        app = uvicorn.Server(uvicorn.Config(server.app, lifespan="off", log_config=None, access_log=False))
        thread = Thread(target=app.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if app.started:
                    break
                sleep(.05)
            assert app.started
            headers = {"Origin": origin, "X-CSRF-Token": clients[0].headers["X-CSRF-Token"]}
            results = {}
            with httpx.Client(base_url=origin, cookies=dict(clients[0].cookies), headers=headers,
                              timeout=30, trust_env=False) as client:
                modes = ("miss", "hit")
                if seed == 2:
                    for _, question, _ in inputs:
                        engine.retrieve(question, 6)
                    modes = ("hit", "miss")
                for mode in modes:
                    if mode == "miss" and seed == 2:
                        keys = [k for k in cache._client._data if k.startswith("ret:")]
                        assert len(keys) == len(inputs)
                        cache.delete_keys(*keys)
                    rows = []
                    for i, question, answer in inputs:
                        item = send(client, users[0]["id"], question, answer, mode)
                        rows.append(dict(index=i, **item))
                    results[mode] = dict(summary=stats(rows), rows=rows)
            write(target, results)
        finally:
            app.should_exit = True
            thread.join(10)
            assert not thread.is_alive()
