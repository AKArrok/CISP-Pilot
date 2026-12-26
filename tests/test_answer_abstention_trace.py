import asyncio

import config
from agents import graph
from agents.tracing import RequestTrace, current_trace


def test_empty_retrieval_and_low_relevance_have_distinct_trace_reasons(monkeypatch):
    monkeypatch.setattr(config, "ENABLE_RELEVANCE_GATE", True)
    monkeypatch.setattr(config, "RELEVANCE_FLOOR", .45)
    monkeypatch.setattr(graph, "get_answer_llm", lambda: (_ for _ in ()).throw(AssertionError("must not call model")))
    for contexts, reason in (([], "abstained_no_context"),
                             ([{"dense_score": .44}], "abstained_low_relevance")):
        trace = RequestTrace("synthetic")
        token = current_trace.set(trace)
        try:
            result = asyncio.run(graph.answer({"question": "test", "contexts": contexts}))
        finally:
            current_trace.reset(token)
        assert result["answer"] == graph.NO_ANSWER
        assert any(e["stage"] == "answer" and e["outcome"] == reason for e in trace.snapshot()["events"])


def test_threshold_boundary_and_missing_dense_score_keep_existing_policy(monkeypatch):
    monkeypatch.setattr(config, "ENABLE_RELEVANCE_GATE", True)
    monkeypatch.setattr(config, "RELEVANCE_FLOOR", .45)
    assert not graph._below_relevance_floor([{"dense_score": .45}])
    assert not graph._below_relevance_floor([{}])
    assert graph._below_relevance_floor([{"dense_score": .449}])
