import pytest

from tests.eval_review_retention import DAILY, DAYS, POLICIES, probability, simulate, summarize


@pytest.mark.parametrize("curve", ["power", "exponential"])
def test_half_life_and_limits(curve):
    assert probability(0, curve) == .95
    assert probability(1, curve) == .60
    assert .25 <= probability(100, curve) < .3


def test_fixed_workload_and_repeatable_schedule():
    for policy in POLICIES + ("rotation", "daily_fsrs"):
        row = simulate(3, policy, "power", 6)
        assert row == simulate(3, policy, "power", 6)
        assert row["attempts"] == DAILY * DAYS
        assert row["day_30"] < row["day_7"]
        if policy in ("rotation", "daily_fsrs"):
            assert row["same_day"] == 0


def test_additional_policies_do_not_change_comparators():
    basic = summarize(range(3), "exponential", 2)
    expanded = summarize(range(3), "exponential", 2, True)
    assert all(expanded[k] == value for k, value in basic.items())
