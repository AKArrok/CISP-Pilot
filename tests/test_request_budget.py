"""Request limits reserve application attempts atomically and isolate request contexts."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest

from agents.budget import BudgetExceeded, RequestBudget, current_budget


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_defaults_and_snapshot_expose_only_limits_and_counts():
    clock = Clock()
    budget = RequestBudget(clock=clock)
    budget.reserve("chat")
    assert budget.snapshot() == {
        "max_calls": 12, "timeout_seconds": 60, "max_output_tokens": 1024,
        "max_attempts_per_call": 2, "total_calls": 1,
        "counts": {"chat": 1, "embedding": 0, "rerank": 0,
                   "local_embedding": 0, "local_rerank": 0},
        "closed": False, "reason": None, "remaining_seconds": 60.0,
    }
    snapshot = budget.snapshot()
    snapshot["counts"]["chat"] = 99
    assert budget.snapshot()["counts"]["chat"] == 1


def test_all_dispatch_kinds_share_one_limit():
    budget = RequestBudget(max_calls=5)
    for kind in ("chat", "embedding", "rerank", "local_embedding", "local_rerank"):
        budget.reserve(kind)
    budget.check()
    with pytest.raises(BudgetExceeded, match="^call_limit$") as caught:
        budget.reserve("chat")
    assert caught.value.reason == "call_limit"
    assert budget.snapshot()["total_calls"] == 5
    assert budget.snapshot()["closed"] is True
    with pytest.raises(BudgetExceeded, match="^call_limit$"):
        budget.check()


def test_real_threads_cannot_reserve_more_than_max_calls():
    budget = RequestBudget(max_calls=7)
    barrier = Barrier(24)

    def reserve(_):
        barrier.wait(timeout=10)
        try:
            budget.reserve("embedding")
        except BudgetExceeded as exc:
            return exc.reason
        return "reserved"

    with ThreadPoolExecutor(max_workers=24) as pool:
        outcomes = list(pool.map(reserve, range(24)))
    assert outcomes.count("reserved") == 7
    assert outcomes.count("call_limit") == 17
    snapshot = budget.snapshot()
    assert snapshot["total_calls"] == snapshot["counts"]["embedding"] == 7
    assert snapshot["closed"] is True


@pytest.mark.parametrize("action", ["check", "reserve"])
def test_deadline_closes_at_exact_boundary(action):
    clock = Clock()
    budget = RequestBudget(timeout_seconds=3, clock=clock)
    clock.now = 102.999
    budget.check()
    assert budget.remaining_seconds == pytest.approx(0.001)
    clock.now = 103.0
    with pytest.raises(BudgetExceeded, match="^deadline$") as caught:
        budget.check() if action == "check" else budget.reserve("chat")
    assert caught.value.reason == "deadline"
    assert budget.remaining_seconds == 0
    assert budget.snapshot()["closed"] is True
    assert budget.snapshot()["total_calls"] == 0
    clock.now = 104.0
    with pytest.raises(BudgetExceeded, match="^deadline$"):
        budget.reserve("rerank")


def test_cancel_blocks_future_dispatch_and_preserves_first_reason():
    budget = RequestBudget()
    budget.reserve("chat")
    budget.cancel()
    budget.cancel("deadline")
    for operation in (budget.check, lambda: budget.reserve("chat")):
        with pytest.raises(BudgetExceeded, match="^cancelled$"):
            operation()
    assert budget.snapshot()["reason"] == "cancelled"
    assert budget.snapshot()["total_calls"] == 1


def test_cancel_does_not_stop_an_already_running_thread():
    budget = RequestBudget()
    started, resume = Event(), Event()

    def dispatch():
        budget.reserve("chat")
        started.set()
        assert resume.wait(timeout=10)
        return "finished"

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(dispatch)
        assert started.wait(timeout=10)
        budget.cancel()
        resume.set()
        assert future.result(timeout=10) == "finished"
    with pytest.raises(BudgetExceeded):
        budget.reserve("chat")


def test_unknown_reason_never_exposes_raw_text():
    budget = RequestBudget()
    budget.cancel("private request or error text")
    with pytest.raises(BudgetExceeded, match="^cancelled$") as caught:
        budget.check()
    assert caught.value.reason == "cancelled"
    assert budget.snapshot()["reason"] == "cancelled"
    assert str(BudgetExceeded("private provider error")) == "cancelled"


@pytest.mark.parametrize("reason", ["output_limit", "completed", "failed"])
def test_application_close_reasons_are_fixed_and_block_future_actions(reason):
    budget = RequestBudget()
    budget.cancel(reason)
    with pytest.raises(BudgetExceeded) as caught:
        budget.reserve("chat")
    assert caught.value.reason == reason
    assert str(caught.value) == reason
    assert budget.snapshot()["reason"] == reason
    assert budget.snapshot()["total_calls"] == 0


@pytest.mark.parametrize("name", ["max_calls", "max_output_tokens", "max_attempts_per_call"])
@pytest.mark.parametrize("value", [True, False, 0, -1, 1.5, "2", None, float("inf"), float("nan")])
def test_positive_integer_limits_reject_invalid_values(name, value):
    with pytest.raises(ValueError, match=f"^{name} must be a positive integer$"):
        RequestBudget(**{name: value})


@pytest.mark.parametrize("value", [True, False, 0, -1, "2", None,
                                    float("inf"), float("-inf"), float("nan")])
def test_timeout_rejects_nonfinite_nonpositive_and_nonnumeric_values(value):
    with pytest.raises(ValueError, match="^timeout_seconds must be finite and positive$"):
        RequestBudget(timeout_seconds=value)


@pytest.mark.parametrize("kind", ["private provider name", None, ["chat"]])
def test_unknown_kind_is_rejected_without_consuming_or_closing_budget(kind):
    budget = RequestBudget()
    with pytest.raises(ValueError, match="^unknown budget kind$"):
        budget.reserve(kind)
    assert budget.snapshot()["total_calls"] == 0
    assert budget.snapshot()["closed"] is False


def test_independent_request_contexts_do_not_share_budgets():
    assert current_budget.get() is None

    async def request(max_calls):
        budget = RequestBudget(max_calls=max_calls)
        token = current_budget.set(budget)
        try:
            await asyncio.sleep(0)
            assert current_budget.get() is budget
            for _ in range(max_calls):
                current_budget.get().reserve("chat")
            return budget.snapshot()["total_calls"]
        finally:
            current_budget.reset(token)

    async def run_requests():
        return await asyncio.gather(request(1), request(3))

    assert asyncio.run(run_requests()) == [1, 3]
    assert current_budget.get() is None
