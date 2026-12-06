"""Direct tests for agents.usage token receipt accounting.

Unknown or invalid provider counts must never be silently coerced to zero:
they propagate as None so budgets stay honest (USAGE_SCOPE guard).
"""
from types import SimpleNamespace

import pytest

from agents import budget, usage


def test_token_count_accepts_nonnegative_integers_only():
    assert usage.token_count(0) == 0
    assert usage.token_count(123) == 123
    # bool is an int subclass but must not count as a token count.
    assert usage.token_count(True) is None
    assert usage.token_count(-1) is None
    assert usage.token_count(1.5) is None
    assert usage.token_count("12") is None
    assert usage.token_count(None) is None


def test_receipt_reads_message_usage_metadata():
    message = SimpleNamespace(usage_metadata={"input_tokens": 7, "output_tokens": 9})
    assert usage.receipt(message) == {"prompt_tokens": 7, "completion_tokens": 9}


def test_receipt_missing_or_invalid_metadata_becomes_unknown():
    assert usage.receipt(SimpleNamespace()) == {"prompt_tokens": None, "completion_tokens": None}
    assert usage.receipt(SimpleNamespace(usage_metadata={})) == {
        "prompt_tokens": None, "completion_tokens": None,
    }
    invalid = SimpleNamespace(usage_metadata={"input_tokens": "many", "output_tokens": -3})
    assert usage.receipt(invalid) == {"prompt_tokens": None, "completion_tokens": None}


def test_service_receipt_supports_dict_and_attribute_responses():
    as_dict = {"usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}}
    assert usage.service_receipt(as_dict) == {
        "prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7,
    }
    as_object = SimpleNamespace(usage=SimpleNamespace(
        prompt_tokens=3, completion_tokens=4, total_tokens=7))
    assert usage.service_receipt(as_object)["total_tokens"] == 7


def test_service_receipt_openai_style_input_output_fallback():
    response = {"usage": {"input_tokens": 11, "output_tokens": 13, "total_tokens": 24}}
    assert usage.service_receipt(response) == {
        "prompt_tokens": 11, "completion_tokens": 13, "total_tokens": 24,
    }


def test_service_receipt_invalid_counts_stay_unknown_not_zero():
    response = {"usage": {"prompt_tokens": None, "completion_tokens": "n/a"}}
    assert usage.service_receipt(response) == {
        "prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
    }
    assert usage.service_receipt({}) == {
        "prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
    }


def test_add_receipts_sums_known_counts_and_poisons_on_unknown():
    first = {"prompt_tokens": 10, "completion_tokens": 20}
    second = {"prompt_tokens": 1, "completion_tokens": 2}
    assert usage.add_receipts(first, second) == {"prompt_tokens": 11, "completion_tokens": 22}
    # An unknown component stays unknown per key; known keys still sum.
    unknown = {"prompt_tokens": None, "completion_tokens": 5}
    assert usage.add_receipts(first, unknown) == {
        "prompt_tokens": None, "completion_tokens": 25,
    }
    assert usage.add_receipts() == {"prompt_tokens": 0, "completion_tokens": 0}


def test_check_output_budget_cancels_when_completion_exceeds_limit():
    class RecordingBudget:
        max_output_tokens = 8
        cancelled = []

        def cancel(self, reason):
            self.cancelled.append(reason)

    recording = RecordingBudget()
    token = budget.current_budget.set(recording)
    try:
        message = SimpleNamespace(usage_metadata={"input_tokens": 5, "output_tokens": 9})
        usage.check_output_budget(message)
        assert recording.cancelled == ["output_limit"]
    finally:
        budget.current_budget.reset(token)


@pytest.mark.parametrize("scene", ["within", "unknown_count", "no_budget"])
def test_check_output_budget_does_not_cancel_on_non_exceeding_scenes(scene):
    class RecordingBudget:
        max_output_tokens = 8
        cancelled = []

        def cancel(self, reason):
            self.cancelled.append(reason)  # pragma: no cover - must not happen

    if scene == "within":
        token = budget.current_budget.set(RecordingBudget())
        message = SimpleNamespace(usage_metadata={"input_tokens": 5, "output_tokens": 8})
    elif scene == "unknown_count":
        token = budget.current_budget.set(RecordingBudget())
        message = SimpleNamespace(usage_metadata={})
    else:
        token = budget.current_budget.set(None)
        message = SimpleNamespace(usage_metadata={"input_tokens": 5, "output_tokens": 99})
    try:
        usage.check_output_budget(message)  # no exception, no cancel side effect
    finally:
        budget.current_budget.reset(token)
