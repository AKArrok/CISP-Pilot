from scripts.audit_flash_answers import citation_checks


def test_nested_titles_and_bracket_variants_match_without_claiming_support():
    result = citation_checks('【出处】[资料1]《CISP《管理》总结》第1页',
                             [{"source": "CISP〈管理〉总结", "page": 1}])
    assert result["parsed_citations"] == 1 and not result["errors"]
    assert result["semantic_citation_support"] == "not_scored"


def test_existing_page_from_wrong_reference_is_rejected():
    contexts = [{"source": "A", "page": 1}, {"source": "B", "page": 2}]
    result = citation_checks('【出处】[资料1]《B》第2页', contexts)
    assert result["errors"][0]["code"] == "source_page_mismatch"


def test_empty_and_unknown_citations_are_not_passed():
    assert citation_checks('回答', [])['errors'][0]['code'] == 'no_parseable_citation'
    result = citation_checks('[资料8]【出处】[资料8]《A》第1页', [{"source": "A", "page": 1}])
    assert {e['code'] for e in result['errors']} == {'unknown_reference', 'unknown_inline_reference'}
