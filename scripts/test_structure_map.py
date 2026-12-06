"""Read-only static structure map of the CISP test suite.

Scans every ``*.py`` file under ``tests/``, counts symbols via ``ast`` (no
execution), classifies each file into a conservative keyword domain, extracts
imported local product modules, and builds a reverse "module -> protecting
tests" map. The default database and all product code are never opened for
writing; the scanner only reads ``tests/`` sources and, for the repo summary,
directory listings under the repo root.

Run:  python -I scripts/test_structure_map.py --root <repo> [--json out.json]
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path
from typing import Iterable

# Local product packages discovered in this repository. ``tests`` itself and
# sibling test helpers under ``tests/`` are excluded from the product mapping.
PRODUCT_PACKAGES: tuple[str, ...] = (
    "agents",
    "alembic",
    "data_ingest",
    "quiz",
    "retrieval",
    "scripts",
    "storage",
)
ROOT_MODULES: tuple[str, ...] = ("config", "domains", "document_library", "llms", "server")

# Domain classification rules, evaluated in order: filename keywords first,
# then docstring/content keywords. Conservative by design: anything that
# matches no rule is reported as ``unclassified`` instead of guessed.
DOMAIN_RULES: dict[str, dict[str, tuple[str, ...]]] = {
    "retrieval": {
        "file": (
            "retrieval", "bm25", "dense", "rerank", "rank", "citation", "chunk",
            "taxonomy", "parser", "corpus", "title_recall", "relevance",
            "query_rewrite", "learning_ranker", "embedding", "vector",
            "source_locator", "source_links", "parsers", "table_chunking",
        ),
        "content": (
            "retrieval", "bm25", "dense", "rerank", "ranker", "citation",
            "chunk", "召回", "检索", "rerank", "rrf", "vector store",
            "query rewrite", "重写", "hybrid", "召回率", "hit@", "证据选择",
        ),
    },
    "auth": {
        "file": (
            "auth", "password", "session", "identity", "credential", "login",
            "http_identity", "profile_isolation",
        ),
        "content": (
            "auth", "password", "session", "identity", "登录", "密码",
            "scrypt", "token", "限流", "rate limit", "会话",
        ),
    },
    "evaluation": {
        "file": (
            "eval", "review", "audit", "judge", "calibration", "attribution",
            "profile_accuracy", "profile_holdout", "atomic", "holdout",
            "blind", "grading", "flash", "nist", "quality", "ai_review",
        ),
        "content": (
            "review", "eval", "judge", "attribution", "profile", "画像",
            "审计", "评审", "评分", "评测", "calibration", "calibrat",
            "holdout", "audit", "审阅", "判决", "盲审", "逐行", "判定",
        ),
    },
    "infra": {
        "file": (
            "ci", "container", "browser", "startup", "readiness", "lifespan",
            "load", "smoke", "runtime", "docker", "redis", "cache_probe",
            "alembic", "migration", "migrate", "db", "rate_limit", "storage",
            "conversations", "trace", "submissions", "data_catalog",
            "memory", "metrics", "usage", "budget", "outgoing",
        ),
        "content": (
            "container", "browser", "启动", "startup", "readiness", "限流",
            "rate limit", "rate-limit", "rate_limit", "smoke", "docker",
            "redis", "缓存", "cache", "alembic", "migration", "迁移", "负载",
            "load", "端口", "trace", "诊断", "diagnostic", "ci ", "stderr",
        ),
    },
    "answer": {
        "file": (
            "answer", "abstain", "chat", "card", "question", "workflow",
            "grader", "generator", "diagnosis", "prompt", "multiturn",
            "conversation", "graph", "policy", "translation", "route",
            "evidence", "sources", "course", "signals", "prompts",
        ),
        "content": (
            "answer", "abstain", "拒答", "回答", "答题", "card", "卡片",
            "chat", "多轮", "multiturn", "作答", "翻译", "translate",
            "拒绝回答", "insufficient", "证据不足", "边界", "答题卡",
        ),
    },
}

# File names under tests/ that are harness/runners rather than test modules.
# They still get scanned and counted, but only classified by the same keyword
# rules as every other file; this list is informational for the report.
RUNNER_HINTS: tuple[str, ...] = (
    "run_", "eval_", "simulate_", "stress_", "live_", "compare_", "tune_",
    "train_", "func_suite", "local_load", "docker_", "linux_",
    "http_auth_helpers", "conv_", "smoke",
)


def default_root() -> str:
    """Repository root: parent of this script's directory."""
    return str(Path(__file__).resolve().parents[1])


def _inherits_testcase(node: ast.ClassDef) -> bool:
    """True when the class bases include ``unittest.TestCase`` in any form.

    Handles both the plain ``TestCase`` (ast.Name) and the qualified
    ``unittest.TestCase`` (ast.Attribute) spellings found in this suite.
    """
    for base in node.bases:
        if isinstance(base, ast.Name) and base.id in ("TestCase",):
            return True
        if isinstance(base, ast.Attribute) and base.attr == "TestCase":
            return True
    return False


def classify_domain(path_str: str, content: str) -> str:
    """Classify one test file into a domain by filename then content keywords.

    Conservative: returns ``unclassified`` when nothing matches. When multiple
    domains would match, the fixed evaluation order decides.
    """
    name = Path(path_str).name.lower()
    for domain, rules in DOMAIN_RULES.items():
        for keyword in rules["file"]:
            if keyword in name:
                return domain
    lowered = content.lower()
    for domain, rules in DOMAIN_RULES.items():
        for keyword in rules["content"]:
            if keyword in lowered:
                return domain
    return "unclassified"


def extract_file_info(
    tree: ast.Module,
    *,
    path_str: str,
    size_bytes: int,
    content: str = "",
) -> dict:
    """Return the per-file structure record from an already parsed tree."""
    functions = 0
    classes = 0
    test_functions = 0
    test_classes = 0
    class_based_tests = 0

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions += 1
            if node.name.startswith("test_"):
                test_functions += 1
        elif isinstance(node, ast.ClassDef):
            classes += 1
            is_test_class = node.name.startswith("Test") or _inherits_testcase(node)
            if is_test_class:
                test_classes += 1
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    functions += 1
                    if is_test_class and child.name.startswith("test_"):
                        class_based_tests += 1

    local_imports = extract_local_imports(tree, path_str=path_str)
    domain = classify_domain(path_str, content)

    return {
        "path": path_str,
        "size_bytes": size_bytes,
        "functions": functions,
        "classes": classes,
        "test_functions": test_functions,
        "test_classes": test_classes,
        "class_based_tests": class_based_tests,
        "total_tests": test_functions + class_based_tests,
        "domain": domain,
        "local_imports": sorted(local_imports),
    }


def extract_local_imports(tree: ast.Module, *, path_str: str) -> set[str]:
    """Extract the local product modules imported by a test file.

    Only absolute imports of the repository's product packages and root modules
    are considered product references. Relative imports and imports of other
    test files living in ``tests/`` are ignored because they are test
    infrastructure, not product code.
    """
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_pkg = alias.name.split(".")[0]
                if root_pkg in PRODUCT_PACKAGES:
                    modules.add(alias.name)
                elif alias.name in ROOT_MODULES or root_pkg in ROOT_MODULES:
                    modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                continue  # relative import, not a product module reference
            if node.module is None:
                continue
            root_pkg = node.module.split(".")[0]
            if root_pkg in PRODUCT_PACKAGES:
                modules.add(node.module)
                # ``from <pkg> import <name>``: ``name`` may be a submodule of the
                # product package (verified against the filesystem below) or a
                # symbol re-exported from its ``__init__``. Only real submodule
                # files count as product modules; symbols never do.
                if node.module in PRODUCT_PACKAGES:
                    for alias in node.names:
                        candidate = f"{node.module}.{alias.name}"
                        if _is_product_submodule(candidate, path_str):
                            modules.add(candidate)
            elif node.module in ROOT_MODULES or root_pkg in ROOT_MODULES:
                modules.add(node.module)
            # Imports of sibling test files under tests/ are test infrastructure,
            # not product references; they are intentionally dropped here.
    return modules


def _is_product_submodule(dotted: str, importing_path: str) -> bool:
    """True when ``<pkg>.<name>`` resolves to a real product source file.

    Resolution is read-only and relative to the importing file's repository
    root. ``importing_path`` lives under ``tests/`` in this repository, so the
    product package sits at ``<repo>/<pkg>/``. Used to separate ``from storage
    import db`` (submodule) from ``from storage import Base`` (re-exported
    symbol).
    """
    root = Path(importing_path).resolve().parents[1]
    candidate = root.joinpath(*dotted.split("."))
    return candidate.with_suffix(".py").is_file() or (candidate / "__init__.py").is_file()


def build_module_protection_map(files: Iterable[dict]) -> dict[str, list[str]]:
    """Build the reverse mapping: product module -> sorted protecting tests."""
    mapping: dict[str, set[str]] = {}
    for info in files:
        for module in info.get("local_imports", []):
            mapping.setdefault(module, set()).add(info["path"])
    return {module: sorted(paths) for module, paths in mapping.items()}


def _iter_test_py(root: Path) -> Iterable[tuple[Path, int]]:
    """Yield every ``*.py`` under ``tests/`` with its byte size (read-only)."""
    for path in sorted((root / "tests").rglob("*.py")):
        if not path.is_file():
            continue
        yield path, path.stat().st_size


def scan_tests(root: str) -> dict:
    """Scan ``<root>/tests`` and return the full structure summary."""
    root_path = Path(root)
    files: list[dict] = []
    for path, size_bytes in _iter_test_py(root_path):
        content = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(content, filename=str(path))
        info = extract_file_info(tree, path_str=path.relative_to(root_path).as_posix(), size_bytes=size_bytes, content=content)
        files.append(info)

    domains: dict[str, int] = {}
    for entry in files:
        domains[entry["domain"]] = domains.get(entry["domain"], 0) + 1
    files.sort(key=lambda entry: entry["path"])
    return {
        "root": str(root_path),
        "files_scanned": len(files),
        "total_tests": sum(entry["total_tests"] for entry in files),
        "domains": domains,
        "files": files,
    }


def _dir_snapshot(directory: str) -> list[tuple[str, int]]:
    """Read-only listing snapshot used by contract tests to prove no writes."""
    entries: list[tuple[str, int]] = []
    for path in sorted(Path(directory).rglob("*")):
        if path.is_file():
            entries.append((path.as_posix(), path.stat().st_size))
    return entries


def _print_summary(summary: dict) -> None:
    files = summary["files"]
    print(f"root: {summary['root']}")
    print(f"files scanned: {summary['files_scanned']}")
    print(f"total test items: {summary['total_tests']}")
    print("domain distribution:")
    for domain in sorted(summary["domains"], key=lambda name: (-summary["domains"][name], name)):
        file_count = summary["domains"][domain]
        case_count = sum(e["total_tests"] for e in files if e["domain"] == domain)
        print(f"  {domain:<14} files={file_count:<4} test_items={case_count}")
    print("module protection map (top 20 by protecting test count):")
    mapping = build_module_protection_map(files)
    for module, tests in sorted(mapping.items(), key=lambda item: (-len(item[1]), item[0]))[:20]:
        print(f"  {module:<40} {len(tests):>3} test file(s)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only structure map of tests/")
    parser.add_argument("--root", default=default_root(), help="repository root")
    parser.add_argument("--json", dest="json_path", default=None, help="write summary JSON to this path")
    args = parser.parse_args(argv)

    summary = scan_tests(args.root)
    _print_summary(summary)
    if args.json_path:
        payload = dict(summary)
        payload["module_protection"] = build_module_protection_map(summary["files"])
        Path(args.json_path).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"wrote {args.json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
