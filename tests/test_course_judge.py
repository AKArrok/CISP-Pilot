import pytest

from tests.eval_course_judge import evaluate, score


def test_failed_and_incomplete_pairs_are_not_a_pass():
    assert score([True], [["pass"]])["incomplete"] == [1]
    with pytest.raises(ValueError):
        score([True], [])
    result = score([False, True, False], [["pass", "pass"], ["pass", "fail"], ["invalid", "invalid"]])
    assert result["false_accept"] == [1]
    assert result["disagreements"] == result["false_reject"] == [2]
    assert result["invalid"] == [3]
    assert not result["passed"]
    assert not score([False], [["uncertain", "uncertain"]])["passed"]


def test_original_frequency_failure_remains_counted():
    results = evaluate()
    assert 14 in results["baseline"]["false_accept"]
    for key in ("baseline", "candidate"):
        assert results[key]["n"] == 24
        assert results[key]["positives"] == 12
