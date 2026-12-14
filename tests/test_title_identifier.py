from retrieval.bm25 import _preserve_identifiers


def test_restore_body_hit_without_promoting_partial_matches():
    body = [{"id": i, "text": t} for i, t in enumerate(("intro", "Z9Q guide", "Z9Q2", "overview"))]
    ranked = [body[3], body[2], body[0], body[1]]
    assert [c["id"] for c in _preserve_identifiers("z9q guide", body, ranked)] == [3, 1, 2, 0]
    assert _preserve_identifiers("guide 2026", body, ranked) == ranked
    assert _preserve_identifiers("Z9", body, ranked) == ranked
    assert _preserve_identifiers("Z9Q", body, body) == body
    assert ranked[-1]["id"] == 1
