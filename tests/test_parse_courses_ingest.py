"""Direct tests for data_ingest.parse_courses chunk building (no files parsed)."""

import config
from data_ingest.parse_courses import build_legacy_chunks, domain_from_filename, parse_all
from data_ingest.tables import body_text_without_tables, order_page_text_blocks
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


def test_order_page_text_blocks_fixes_two_column_interleaving_and_upside_down_stream():
    # Mirrors a two-column slide with a title, interleaved left paragraphs,
    # upside-down right diagram items (PA03..PA01), and a bottom page-number footer.
    # PyMuPDF block tuple shape: (x0, y0, x1, y1, text, block_no, block_type=0 for text).
    blocks = [
        (49.0, 26.0, 400.0, 58.0, "域维-过程控制", 0, 0),
        (49.0, 110.0, 160.0, 140.0, "工程类", 1, 0),
        (468.0, 334.0, 628.0, 350.0, "PA03 评估风险", 2, 0),
        (85.0, 150.0, 420.0, 178.0, "11个PA，描述与安全直接相关的活动。", 3, 0),
        (468.0, 208.0, 628.0, 224.0, "PA02 评估威胁", 4, 0),
        (49.0, 185.0, 420.0, 260.0, "组织类：11个PA用于度量过程能力成熟度。", 5, 0),
        (468.0, 114.0, 628.0, 130.0, "PA01 管理安全控制", 6, 0),
        (357.0, 514.0, 700.0, 528.0, "风险过程 | 23", 7, 0),
    ]
    ordered = order_page_text_blocks(blocks, 720.0, 540.0)
    texts = [b[4] for b in ordered]
    assert texts == [
        "域维-过程控制",
        "工程类",
        "11个PA，描述与安全直接相关的活动。",
        "组织类：11个PA用于度量过程能力成熟度。",
        "PA01 管理安全控制",
        "PA02 评估威胁",
        "PA03 评估风险",
        "风险过程 | 23",
    ]


def test_order_page_text_blocks_keeps_footer_last_and_body_text_without_tables_two_col():
    blocks = [
        (357.0, 516.0, 368.0, 528.0, "15", 0, 0),
        (50.0, 200.0, 300.0, 230.0, "第二段说明", 1, 0),
        (50.0, 120.0, 300.0, 150.0, "第一段说明", 2, 0),
        (50.0, 26.0, 380.0, 58.0, "分层结构", 3, 0),
        (50.0, 300.0, 300.0, 330.0, "图片说明不应出现", 4, 1),
    ]
    ordered = order_page_text_blocks(blocks, 720.0, 540.0)
    assert [b[4] for b in ordered] == ["分层结构", "第一段说明", "第二段说明", "15"]

    # body_text_without_tables remains backward-compatible without page dimensions
    body = body_text_without_tables(blocks, [])
    assert body.splitlines() == ["分层结构", "第一段说明", "第二段说明", "15"]

