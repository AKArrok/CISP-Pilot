import pytest

from tests.eval_cached_retrieval import metrics, parents


def test_partial_hit_and_duplicate_children():
    score = metrics(["a", "a", "x", "y", "z", "b"], {"a", "b"})
    assert score["hit5"] == 1 and score["recall5"] == .5
    assert 0 < score["ndcg10"] < 1
    assert metrics(["a"] * 10, {"a"})["ndcg10"] == 1
    assert metrics(["x"] * 10 + ["a"], {"a"})["mrr10"] == 0
    with pytest.raises(ValueError):
        metrics([], set())


def test_keep_highest_ranked_child():
    items = [{"id": i, "parent_id": i // 2} for i in range(4)]
    assert [c["id"] for c in parents(items, items)] == [0, 2]
