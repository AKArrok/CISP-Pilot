"""Contract tests for the read-only test structure map.

The fixtures are small embedded snippets of source text so this suite never
imports, executes, or depends on real repository test files. It only exercises
the static analysis helpers exported by ``scripts/test_structure_map.py``.
"""
from __future__ import annotations

import ast

from scripts import test_structure_map as tsm


SAMPLE_MIXED = '''\
"""Mixed sample: retrieval-flavoured module with an async helper."""
import json
from pathlib import Path

import pytest

from retrieval.bm25 import BM25Index
from scripts import audit_public_http
from test_something_local import helper


def _helper_private():
    return 1


def test_bm25_ranks_numerals_first():
    assert True


def test_dense_fallback_rank():
    assert True


async def test_async_retrieval_call():
    assert True


class TestReranker:
    def test_rerank_with_features(self):
        assert True

    def test_fold_near_duplicate(self):
        assert True


class NotATest:
    def method(self):
        return 2
'''


SAMPLE_AUTH = '''\
"""Auth sample."""
import pytest

from storage import http_auth


def test_password_profile_boundaries():
    assert True


class TestSessionIdentity:
    def test_session_expiry(self):
        assert True
'''


SAMPLE_EVALUATION = '''\
"""Evaluation sample with review, profile and judgement wording."""
from scripts import audit_ai_review


def test_review_outcome_is_recorded():
    assert True


def test_profile_holdout_is_disjoint():
    assert True


def test_judge_calibration_contract():
    assert True


def test_atomic_attribution_audit():
    assert True
'''


SAMPLE_INFRA = '''\
"""Infra sample: container, startup and rate limiting."""
import server


def test_container_runtime_smoke():
    assert True


def test_startup_cache_probe_ready():
    assert True


def test_rate_limit_window_expiry():
    assert True


def test_ci_skip_audit_rejects_unaudited():
    assert True
'''


SAMPLE_ANSWER = '''\
"""Answer sample: answer card rendering and refusal behaviour."""
from agents import graph


def test_answer_card_contract_translation():
    assert True


def test_abstain_when_insufficient_evidence():
    assert True


def test_chat_restores_previous_conversation():
    assert True


def test_question_card_render():
    assert True
'''


SAMPLE_UNCLASSIFIED = '''\
"""Sample that matches no domain keyword rule."""


def test_widget_packs_items():
    assert True
'''


def _parse(text: str) -> ast.Module:
    return ast.parse(text, filename="<embedded fixture>")


def _info(text: str, path_str: str) -> dict:
    return tsm.extract_file_info(
        _parse(text), path_str=path_str, size_bytes=len(text.encode("utf-8")), content=text
    )


class TestSymbolCounts:
    def test_counts_functions_classes_and_test_items_from_mixed_source(self):
        info = _info(SAMPLE_MIXED, "tests/test_bm25_numerals.py")
        # 4 top-level defs (1 private helper + 3 test functions) + 3 methods
        assert info["functions"] == 7
        assert info["classes"] == 2
        # Top-level ``test_*`` functions only (async included), methods excluded
        assert info["test_functions"] == 3
        # Test classes by naming convention, methods counted separately
        assert info["test_classes"] == 1
        assert info["class_based_tests"] == 2
        assert info["total_tests"] == 5
        assert info["size_bytes"] == len(SAMPLE_MIXED.encode("utf-8"))
        assert info["path"] == "tests/test_bm25_numerals.py"

    def test_counts_sync_and_async_defs_equally(self):
        info = _info("async def call():\n    pass\n", "tests/test_async.py")
        assert info["functions"] == 1

    def test_empty_source_reports_zero_counts(self):
        info = _info("", "tests/test_empty.py")
        assert info["functions"] == 0
        assert info["total_tests"] == 0

    def test_counts_are_invariant_under_file_size_argument(self):
        # ``size_bytes`` is reported verbatim and never derived from the tree.
        info = tsm.extract_file_info(_parse("def test_x():\n    pass\n"), path_str="a.py", size_bytes=42)
        assert info["size_bytes"] == 42

    def test_unittest_testcase_base_counts_as_test_class(self):
        # The suite mixes plain and ``unittest.TestCase``-derived classes; the
        # qualified base is an ``ast.Attribute`` node, not ``ast.Name``.
        source = (
            "import unittest\n\n"
            "class TestWidget(unittest.TestCase):\n"
            "    def test_widget(self):\n"
            "        pass\n"
        )
        info = _info(source, "tests/test_widget_packing.py")
        assert info["test_classes"] == 1
        assert info["class_based_tests"] == 1
        assert info["total_tests"] == 1


class TestDomainClassification:
    def test_retrieval_domain_from_filename_and_keywords(self):
        info = _info(SAMPLE_MIXED, "tests/test_bm25_numerals.py")
        assert info["domain"] == "retrieval"

    def test_auth_domain(self):
        info = _info(SAMPLE_AUTH, "tests/test_auth_profile_audit.py")
        assert info["domain"] == "auth"

    def test_evaluation_domain_covers_review_profile_judge(self):
        info = _info(SAMPLE_EVALUATION, "tests/test_ai_review_audit.py")
        assert info["domain"] == "evaluation"

    def test_infra_domain_covers_container_startup_rate_limit_ci(self):
        info = _info(SAMPLE_INFRA, "tests/test_startup_cache_probe.py")
        assert info["domain"] == "infra"

    def test_answer_domain_covers_abstain_and_chat(self):
        info = _info(SAMPLE_ANSWER, "tests/test_answer_card_contract.py")
        assert info["domain"] == "answer"

    def test_unclassified_when_no_rule_matches(self):
        info = _info(SAMPLE_UNCLASSIFIED, "tests/test_widget_packing.py")
        assert info["domain"] == "unclassified"

    def test_classification_is_conservative_for_unmatched_names(self):
        rules = tsm.DOMAIN_RULES
        for domain in ("retrieval", "auth", "evaluation", "infra", "answer"):
            assert domain in rules
        assert tsm.classify_domain("tests/test_mystery_box.py", "") == "unclassified"

    def test_classification_uses_filename_before_content(self):
        # The filename wins even when the content would suggest another domain;
        # this keeps the rule deterministic and easy to audit.
        info = _info("def test_rate_limit():\n    pass\n", "tests/test_bm25_special.py")
        assert info["domain"] == "retrieval"

    def test_content_keywords_classify_when_filename_has_no_signal(self):
        content = "def test_rate_limit_window():\n    pass\n"
        assert tsm.classify_domain("tests/test_widget_packing.py", content) == "infra"

    def test_cjk_phrases_classify_domains(self):
        assert tsm.classify_domain("tests/test_widget.py", "# 拒答行为\n") == "answer"


class TestImportAnalysis:
    def test_extracts_local_modules_from_import_and_from_import(self):
        local_modules = tsm.extract_local_imports(
            _parse(SAMPLE_MIXED), path_str="tests/test_bm25_numerals.py"
        )
        assert "retrieval.bm25" in local_modules
        assert "scripts.audit_public_http" in local_modules

    def test_sibling_test_helpers_are_not_product_modules(self):
        local_modules = tsm.extract_local_imports(
            _parse(SAMPLE_MIXED), path_str="tests/test_bm25_numerals.py"
        )
        assert "test_something_local" not in local_modules
        assert "http_auth_helpers" not in tsm.extract_local_imports(
            _parse("from http_auth_helpers import authenticated_http\n"), path_str="tests/test_x.py"
        )

    def test_stdlib_and_third_party_are_excluded(self):
        tree = _parse(
            "import json\n"
            "import pytest\n"
            "from pathlib import Path\n"
            "from langchain_core.messages import AIMessage\n"
            "from retrieval.hybrid import HybridRetriever\n"
        )
        local_modules = tsm.extract_local_imports(tree, path_str="tests/test_x.py")
        assert local_modules == {"retrieval.hybrid"}

    def test_relative_imports_are_skipped_not_mapped_to_products(self):
        tree = _parse("from . import neighbour\nfrom .. import container\n")
        local_modules = tsm.extract_local_imports(tree, path_str="tests/test_x.py")
        assert local_modules == set()

    def test_root_level_modules_are_local_products(self):
        tree = _parse("import config\nfrom domains import DOMAINS\nimport server\n")
        local_modules = tsm.extract_local_imports(tree, path_str="tests/test_x.py")
        assert local_modules == {"config", "domains", "server"}


class TestReverseMapping:
    def test_builds_module_to_protecting_tests_mapping(self):
        info = _info(SAMPLE_MIXED, "tests/test_bm25_numerals.py")
        mapping = tsm.build_module_protection_map([info])
        assert mapping["retrieval.bm25"] == ["tests/test_bm25_numerals.py"]
        assert mapping["scripts.audit_public_http"] == ["tests/test_bm25_numerals.py"]

    def test_protecting_tests_are_sorted_and_deduplicated(self):
        first = tsm.extract_file_info(
            _parse("from retrieval.bm25 import BM25Index\n"), path_str="tests/test_a.py", size_bytes=0
        )
        second = tsm.extract_file_info(
            _parse("import retrieval.bm25\nfrom retrieval.bm25 import scorer\n"),
            path_str="tests/test_b.py",
            size_bytes=0,
        )
        mapping = tsm.build_module_protection_map([second, first])
        assert mapping["retrieval.bm25"] == ["tests/test_a.py", "tests/test_b.py"]

    def test_modules_without_tests_do_not_appear_in_mapping(self):
        assert tsm.build_module_protection_map([]) == {}


class TestRealRepositoryScan:
    """These two tests scan the real worktree; they assert structure only."""

    def _scan(self):
        import os

        root = os.environ.get("CISP_TSM_ROOT") or tsm.default_root()
        return tsm.scan_tests(root)

    def test_scan_reports_every_python_file_under_tests(self):
        summary = self._scan()
        assert summary["files_scanned"] >= 100
        domains = {entry["domain"] for entry in summary["files"]}
        assert {"retrieval", "auth", "evaluation", "infra", "answer"} <= domains
        assert "unclassified" in domains
        # ``tests/fixtures`` holds JSON, not Python, so it must not be scanned.
        assert all(not entry["path"].startswith("tests/fixtures") for entry in summary["files"])
        for entry in summary["files"]:
            assert entry["total_tests"] >= entry["test_functions"]
            assert entry["total_tests"] >= entry["class_based_tests"]

    def test_summary_counts_are_consistent_with_file_entries(self):
        summary = self._scan()
        assert summary["files_scanned"] == len(summary["files"])
        assert sum(entry["total_tests"] for entry in summary["files"]) == summary["total_tests"]
        domain_counts: dict[str, int] = {}
        for entry in summary["files"]:
            domain_counts[entry["domain"]] = domain_counts.get(entry["domain"], 0) + 1
        assert summary["domains"] == domain_counts
        assert summary["files_scanned"] == sum(summary["domains"].values())
