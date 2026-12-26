from random import Random

from retrieval.bm25 import _BM25Core
from tests.eval_bm25_postings import ScanCore, benchmark


def test_score_sequence_matches_scan():
    rng = Random(20261220)
    words = ["词", "abc", "abc", "v9", "。", "汉字", "x"]
    for n in (0, 1, 3, 20, 100):
        docs = [rng.choices(words, k=rng.randrange(18)) for _ in range(n)]
        docs.extend([[], []])
        a, b = ScanCore(docs), _BM25Core(docs)
        for q in [[], ["oov"], words * 3] + [rng.choices(words + ["oov"], k=i) for i in range(25)]:
            assert a.score(q) == b.score(q)
    assert _BM25Core([]).score(["x"]) == []


def test_ties_mixed_oov_title_and_body():
    chunks = [
        dict(id=str(i), text="故障演练 ABC v9", title="演练" if i % 3 else "计划")
        for i in range(34)
    ]
    chunks.append(dict(id="last", text="", title="无关"))
    result = benchmark(chunks, ["", "故障 故障", "ABC v9", "演练新增生词", "计划", "故张演练"])
    assert len(result["search_with_titles"]["rounds"]) == 3


def test_title_index_lazy_init_is_thread_safe(monkeypatch):
    import time
    from concurrent.futures import ThreadPoolExecutor

    from retrieval import bm25 as bm25_mod

    chunks = [dict(id=f"c{i}", text=f"安全 控制 演练 {i}", title=f"指南 {i % 4}") for i in range(20)]
    index = bm25_mod.BM25Index.build(chunks)
    orig_cls = bm25_mod.BM25Index
    builds = []

    class CountingBM25(orig_cls):
        def __init__(self, docs_tokens, metadata):
            builds.append(len(docs_tokens))
            time.sleep(0.02)
            super().__init__(docs_tokens, metadata)

    monkeypatch.setattr(bm25_mod, "BM25Index", CountingBM25)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: index.search_with_titles("安全 演练", 5), range(6)))
    assert len(builds) == 1
    assert all(r == results[0] for r in results)

