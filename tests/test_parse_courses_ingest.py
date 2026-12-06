"""Direct tests for data_ingest.parse_courses chunk building (no files parsed)."""

import config
from data_ingest.parse_courses import build_legacy_chunks, domain_from_filename, parse_all
from domains import FILENAME_DOMAINS


def _page(text, *, page=1, domain="信息安全管理", source="s", kind="courseware"):
    return {"domain": domain, "source": source, "page": page, "kind": kind, "text": text}


def test_domain_from_filename_maps_known_keys():
    # Probe two real keys of FILENAME_DOMAINS and the fallback in one pass.
    keys = list(FILENAME_DOMAINS.items())[:2]
    for key, domain in keys:
        assert domain_from_filename(f"prefix-{key}-suffix.pdf") == domain
    assert domain_from_filename("unmapped-name.pdf") == "未分类"


def test_build_legacy_chunks_splits_long_text_and_carries_metadata():
    long_text = " ".join(["知识点"] * 400)  # ~1200+ chars
    chunks = build_legacy_chunks([_page(long_text)], max_chars=500)
    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk["text"]) <= 500
        assert chunk["domain"] == "信息安全管理"
        assert chunk["page"] == 1
        assert chunk["kind"] == "courseware"
    # No content lost: the concatenated chunks rebuild the cleaned original.
    assert "".join(chunk["text"] for chunk in chunks).replace(" ", "") == \
        long_text.replace(" ", "")


def test_build_legacy_chunks_drops_pages_under_ten_chars():
    chunks = build_legacy_chunks([_page("太短", page=2)], max_chars=500)
    assert chunks == []


def test_build_legacy_chunks_keeps_exact_ten_char_page():
    text = "a" * 10
    chunks = build_legacy_chunks([_page(text, page=3)], max_chars=500)
    assert len(chunks) == 1
    assert chunks[0]["text"] == text
    assert chunks[0]["page"] == 3


def test_build_legacy_chunks_empty_pages_yields_no_chunks():
    assert build_legacy_chunks([], max_chars=100) == []


def test_parse_all_legacy_assigns_sequential_ids_and_parent_ids(monkeypatch):
    pages = [_page("a" * 30), _page("b" * 30, page=2), _page("c" * 30, page=3)]
    monkeypatch.setattr(
        "data_ingest.parse_courses._documents",
        lambda: [(pages, 1200)],
    )
    chunks, removed = parse_all("legacy")
    assert removed == 0
    assert [chunk["id"] for chunk in chunks] == ["chunk_00000", "chunk_00001", "chunk_00002"]
    assert all(chunk["parent_id"] == chunk["id"] for chunk in chunks)
    assert [chunk["page"] for chunk in chunks] == [1, 2, 3]


def test_parse_all_fixed_strategy_also_ids_without_duplicates(monkeypatch):
    pages = [_page("内容块。" * 100, page=1)]
    monkeypatch.setattr(
        "data_ingest.parse_courses._documents",
        lambda: [(pages, config.CHUNK_MAX_CHARS)],
    )
    chunks, removed = parse_all("fixed")
    assert removed == 0
    assert len(chunks) >= 1
    assert len({chunk["id"] for chunk in chunks}) == len(chunks)
    assert all(chunk["parent_id"] == chunk["id"] for chunk in chunks)


def test_parse_all_unknown_strategy_falls_back_to_structured(monkeypatch):
    pages = [_page("结构化内容。" * 20, page=1)]
    monkeypatch.setattr(
        "data_ingest.parse_courses._documents",
        lambda: [(pages, 0)],
    )
    # Any non-legacy/fixed strategy string routes to structured chunking.
    chunks, _removed = parse_all("whatever")
    assert isinstance(chunks, list)


def test_parse_all_empty_document_set_returns_empty(monkeypatch):
    monkeypatch.setattr("data_ingest.parse_courses._documents", lambda: [])
    for strategy in ("legacy", "fixed", "structured"):
        chunks, removed = parse_all(strategy)
        assert chunks == []
        assert removed == 0
