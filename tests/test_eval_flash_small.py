import io
import json
from types import SimpleNamespace
from unittest.mock import patch

from scripts.eval_flash_small import run


def test_unknown_usage_stops_remaining_dispatches():
    calls = []

    def invoke(payload, timeout):
        calls.append(payload)
        return SimpleNamespace(usage=None, model="deepseek-flash")

    item = {"case_id": "c", "arm": "a", "messages": [], "estimated_input_tokens": 3}
    receipts = io.StringIO()
    with patch.object(receipts, "fileno", return_value=1), patch("os.fsync"):
        summary = run([item], invoke, receipts)
    rows = [json.loads(line) for line in receipts.getvalue().splitlines()]
    assert len(calls) == 1
    assert summary["dispatches"] == 1 and summary["stop_reason"] == "invalid_or_unknown_usage"
    assert [row["status"] for row in rows] == ["invalid", "skipped", "skipped"]


def test_valid_three_trials_preserve_usage_and_answers():
    message = SimpleNamespace(content="answer")
    response = SimpleNamespace(model="deepseek-flash", usage=SimpleNamespace(
        prompt_tokens=100, completion_tokens=10, total_tokens=110),
        choices=[SimpleNamespace(message=message, finish_reason="stop")])
    item = {"case_id": "c", "arm": "a", "messages": [], "estimated_input_tokens": 3}
    receipts = io.StringIO()
    with patch.object(receipts, "fileno", return_value=1), patch("os.fsync"):
        summary = run([item], lambda *_: response, receipts)
    rows = [json.loads(line) for line in receipts.getvalue().splitlines()]
    assert summary["dispatches"] == 3 and summary["stop_reason"] is None
    assert all(row["status"] == "valid" and row["answer"] == "answer" for row in rows)
