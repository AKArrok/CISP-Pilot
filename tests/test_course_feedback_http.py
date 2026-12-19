"""Real graph and SQL, fixed course selections. No provider traffic."""
import json
from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import AIMessage
import pytest

from agents import course_evidence, graph, memory
from test_chat_sql_recovery import events
from test_http_identity import accounts as accounts


@pytest.mark.parametrize("mode", ["anchor", "empty", "guard", "normal"])
def test_course_feedback(accounts, monkeypatch, mode):
    _, clients, threads = accounts
    q = "蓝组何时提交日报？"
    part = dict(ask=q, ranges=[dict(source=1, start=1, end=1)], explanation="蓝组每天九时提交日报。")
    if mode == "anchor":
        part["ask"] = "reconstructed-secret"
    if mode == "empty":
        part.update(ranges=[], explanation="")
    if mode == "guard":
        part.update(explanation="蓝组每天十时提交日报。")
    raw = json.dumps({"parts": [part]}, ensure_ascii=False)
    context = dict(source="合成", page=4, domain="实验", text="蓝组每天九时提交日报。\n绿组每天十时提交日报。")
    monkeypatch.setattr(graph.config, "CISP_COURSE_EVIDENCE_MODE", True)
    monkeypatch.setattr(graph, "route", AsyncMock(return_value={"intent": "knowledge", "domain": None}))
    monkeypatch.setattr(graph, "rewrite", AsyncMock(return_value={"search_query": q, "query_variants": []}))
    monkeypatch.setattr(graph, "retrieve", AsyncMock(return_value={"contexts": [context]}))
    monkeypatch.setattr(graph, "recall_memory", AsyncMock(return_value={"memories": []}))
    monkeypatch.setattr(graph, "get_answer_llm", MagicMock())
    invoke = AsyncMock(return_value=AIMessage(content=raw))
    monkeypatch.setattr(course_evidence, "llm_ainvoke_with_retry", invoke)
    monkeypatch.setattr(memory, "_save_vector_round", lambda *_: None)
    stream = events(clients[0].post("/chat/stream", json={"thread_id": threads[0], "query": q}))
    invoke.assert_awaited_once()
    history = clients[0].get("/api/history", params={"thread_id": threads[0]}).json()
    if mode in ("anchor", "empty"):
        assert stream[-1]["type"] == "error" and stream[-1]["code"] == "course_selection_rejected"
        assert "reconstructed-secret" not in json.dumps(stream)
        assert not any(r["type"] in ("token", "done") for r in stream)
        assert not history
    else:
        assert stream[-1]["type"] == "done"
        trace = next(r for r in stream if r["type"] == "trace")
        assert trace.get("excerpt_only", False) is (mode == "guard")
        assert "十时" not in history[-1]["content"]
        assert history[-1]["content"] == "".join(r["content"] for r in stream if r["type"] == "token")
