"""Shared provenance and evaluation claims for the experimental RAG harness."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import platform
from pathlib import Path
import re
import subprocess
import unicodedata
from urllib.parse import urlsplit


METRIC_CONTRACT = {
    "context_coverage": {
        "metric_id": "normalized_term_containment_proxy_v1",
        "meaning": "A retrieved context contains the configured evidence terms.",
        "does_not_establish": [
            "that the generated answer is correct",
            "that the context entails the claim",
            "that the cited passage supports the nearby sentence",
            "generalization to unseen questions",
        ],
    },
    "answer_quality": "not_scored_without_bound_human_review",
    "citation_quality": "not_scored_without_bound_human_review",
}

SOURCE_INPUTS = (
    "scripts/probe_complex_rag.py",
    "scripts/replay_complex_context_selection.py",
    "scripts/audit_context_selector_offline.py",
    "scripts/rag_harness_contract.py",
    "scripts/rag_answer_review.py",
    "config.py",
    "llms.py",
    "agents/graph.py",
    "agents/prompts.py",
    "agents/evidence.py",
    "data_ingest/manifest.py",
    "storage/cache.py",
    "tests/eval_retrieval_gold.py",
    "uv.lock",
    "requirements-windows-py311.lock.txt",
)

SAFE_CONFIG_KEYS = (
    "LLM_MODEL", "SIMPLE_LLM_MODEL", "EMBEDDING_BACKEND", "DASHSCOPE_EMBEDDING_MODEL",
    "DASHSCOPE_EMBEDDING_DIMENSIONS", "LOCAL_EMBEDDING_MODEL", "LOCAL_EMBEDDING_DEVICE",
    "ENABLE_DENSE_RETRIEVAL", "ALLOW_DENSE_DEGRADATION", "DENSE_K", "SPARSE_K",
    "DENSE_DEGRADED_SPARSE_K", "RETRIEVER_K", "RRF_K", "ENABLE_QUERY_REWRITE",
    "ENABLE_QUERY_VARIANTS", "QUERY_VARIANT_MAX", "ENABLE_FEATURE_RERANKING",
    "ENABLE_RERANKING", "RERANK_BACKEND", "RERANK_FUSION", "RERANK_FUSION_ALPHA",
    "RERANK_TOP_K", "DASHSCOPE_RERANK_MODEL", "ENABLE_LEARNED_RANKING",
    "LEARNED_RANKER_QUERY_TYPES", "ENABLE_RELEVANCE_GATE", "RELEVANCE_FLOOR",
    "ENABLE_EVIDENCE_SUBAGENT", "EMBEDDING_CLIENT_TIMEOUT", "DASHSCOPE_EMBEDDING_MAX_RETRIES",
    "DASHSCOPE_RERANK_MAX_RETRIES", "EMBEDDING_CACHE_ENABLED", "RERANK_CACHE_ENABLED",
)


def _normalize_question(value: object) -> str:
    text = unicodedata.normalize("NFKC", value if isinstance(value, str) else "").lower()
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)


def _collect_records(value, records: list[dict]) -> None:
    if isinstance(value, dict):
        if value.get("id") and value.get("question"):
            records.append(value)
        for child in value.values():
            _collect_records(child, records)
    elif isinstance(value, list):
        for child in value:
            _collect_records(child, records)


def _collect_source_pages(value, source_pages: set[tuple[str, str]]) -> None:
    if isinstance(value, dict):
        source, page = value.get("source"), value.get("page")
        if source and page is not None:
            source_pages.add((str(source).casefold(), str(page)))
        for child in value.values():
            _collect_source_pages(child, source_pages)
    elif isinstance(value, list):
        for child in value:
            _collect_source_pages(child, source_pages)


REQUIRED_DEVELOPMENT_INPUTS = (
    "tests/fixtures/retrieval_gold.json",
    "tests/fixtures/retrieval_holdout.json",
    "docs/rag-complex-experiment/cases.json",
    "docs/rag-complex-experiment/offline-selector-audit/cases.json",
)


def _known_development_material(
    root: Path, exclude_path: Path | None = None, input_hashes: dict | None = None,
):
    records: list[dict] = []
    source_pages: set[tuple[str, str]] = set()
    excluded = exclude_path.resolve() if exclude_path else None
    required = {root / name for name in REQUIRED_DEVELOPMENT_INPUTS}
    if excluded and any(path.resolve() == excluded for path in required):
        raise ValueError("locked_test cannot exclude a required development input")
    # This existing split contains IDs only, not historical question records.
    split = root / "tests/fixtures/retrieval_gold_split.json"
    paths = required | set((root / "tests/fixtures").glob("retrieval_*.json"))
    for path in sorted(paths - {split}):
        if excluded and path.resolve() == excluded:
            continue
        try:
            content = path.read_bytes()
            payload = json.loads(content.decode("utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"locked_test cannot read development input: {path}") from exc
        file_records: list[dict] = []
        _collect_records(payload, file_records)
        if not any(_normalize_question(row.get("question")) for row in file_records):
            raise ValueError(f"locked_test development input has no comparable questions: {path}")
        records.extend(file_records)
        _collect_source_pages(payload, source_pages)
        if input_hashes is not None:
            input_hashes[path.resolve()] = hashlib.sha256(content).hexdigest()
    ids = {str(row["id"]) for row in records if row.get("id")}
    questions = {_normalize_question(row.get("question")) for row in records}
    questions.discard("")
    return ids, questions, source_pages


def sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def validate_dataset_role(dataset: dict, dataset_path: Path | None = None) -> str:
    """Keep development data labeled as such; reject unproven locked-test claims."""
    root = Path(__file__).resolve().parents[1]
    return _validate_dataset_role(dataset, dataset_path, root)[0]


def _validate_dataset_role(dataset: dict, dataset_path: Path | None, root: Path):
    input_hashes = {}
    if not isinstance(dataset, dict):
        raise ValueError("dataset must be a JSON object")
    role = dataset.get("dataset_role", "development")
    if role not in {"development", "locked_test"}:
        raise ValueError(f"unsupported dataset_role: {role}")
    if role == "locked_test":
        separation = dataset.get("separation", {})
        provenance = dataset.get("review_provenance", {})
        if not isinstance(separation, dict) or not isinstance(provenance, dict):
            raise ValueError("locked_test separation and review provenance must be objects")
        reviewers = provenance.get("reviewers", [])
        adjudication = provenance.get("adjudication", {})
        if not isinstance(reviewers, list) or not isinstance(adjudication, dict):
            raise ValueError("locked_test reviewer and adjudication records are malformed")
        reviewer_ids = [r.get("reviewer_id") for r in reviewers if isinstance(r, dict)]
        required_separation = (
            "case_ids_disjoint",
            "question_content_disjoint",
            "source_groups_disjoint",
        )
        if not dataset.get("independent_from_development"):
            raise ValueError("locked_test requires independent_from_development=true")
        if not all(separation.get(name) is True for name in required_separation):
            raise ValueError("locked_test requires all source and question separation checks")
        if (len(reviewers) != 2 or len(reviewer_ids) != 2
                or not all(isinstance(value, str) and value.strip() for value in reviewer_ids)
                or len(set(reviewer_ids)) != 2):
            raise ValueError("locked_test requires two distinct human reviewers")
        if not all(
            r.get("independent_human") is True
            and r.get("blinded_to_predictions") is True
            and r.get("blinded_to_other_reviewer") is True
            and r.get("reviewed_at_utc")
            for r in reviewers
        ):
            raise ValueError("locked_test reviewer provenance is incomplete")
        if not (
            adjudication.get("completed") is True
            and adjudication.get("adjudicator_id")
            and adjudication.get("completed_at_utc")
            and adjudication.get("adjudicator_id") not in reviewer_ids
        ):
            raise ValueError("locked_test requires a recorded independent human adjudication")
        cases = dataset.get("cases")
        if not isinstance(cases, list) or not cases:
            raise ValueError("locked_test requires a non-empty cases list")
        canonical_cases = json.dumps(
            cases, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        actual_cases_hash = hashlib.sha256(canonical_cases).hexdigest()
        if dataset.get("frozen_cases_sha256") != actual_cases_hash:
            raise ValueError("locked_test case payload does not match frozen_cases_sha256")
        review_annotations = dataset.get("review_annotations")
        if not isinstance(review_annotations, list) or not review_annotations:
            raise ValueError("locked_test requires human review_annotations")
        annotation_bytes = json.dumps(
            review_annotations, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        actual_annotation_hash = hashlib.sha256(annotation_bytes).hexdigest()
        if dataset.get("review_annotations_sha256") != actual_annotation_hash:
            raise ValueError("review_annotations do not match review_annotations_sha256")
        expected_pairs = {
            (str(case.get("id")), str(requirement.get("id")))
            for case in cases if isinstance(case, dict)
            for requirement in case.get("requirements", [])
            if isinstance(requirement, dict) and requirement.get("id")
        }
        annotation_index = {}
        for row in review_annotations:
            if not isinstance(row, dict):
                raise ValueError("review_annotations entries must be objects")
            pair = (str(row.get("case_id")), str(row.get("requirement_id")))
            if pair in annotation_index or pair not in expected_pairs:
                raise ValueError("review_annotations contain duplicate or unknown requirements")
            labels = row.get("reviewer_labels")
            final_label = row.get("adjudicated_label")
            if (not isinstance(labels, dict) or set(labels) != set(reviewer_ids)
                    or not all(isinstance(label, dict) and label for label in labels.values())
                    or not isinstance(final_label, dict) or not final_label):
                raise ValueError("each requirement needs two labels and one adjudicated label")
            annotation_index[pair] = row
        if set(annotation_index) != expected_pairs or not expected_pairs:
            raise ValueError("review_annotations must cover every case requirement exactly once")
        dev_ids, dev_questions, dev_source_pages = _known_development_material(
            root, dataset_path, input_hashes
        )
        test_records: list[dict] = []
        test_source_pages: set[tuple[str, str]] = set()
        _collect_records(cases, test_records)
        _collect_source_pages(cases, test_source_pages)
        test_ids = {str(row["id"]) for row in test_records if row.get("id")}
        test_questions = {_normalize_question(row.get("question")) for row in test_records}
        test_questions.discard("")
        if overlap := sorted(test_ids & dev_ids):
            raise ValueError(f"locked_test IDs overlap known development data: {overlap[:5]}")
        if test_questions & dev_questions:
            raise ValueError("locked_test contains a normalized question seen in development")
        if overlap := sorted(test_source_pages & dev_source_pages):
            raise ValueError(f"locked_test evidence pages overlap development data: {overlap[:5]}")
    return role, input_hashes


def _git_value(root: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def _safe_origin(value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = urlsplit(value)
        if not parsed.scheme or not parsed.hostname:
            return None
        return f"{parsed.scheme}://{parsed.hostname}" + (f":{parsed.port}" if parsed.port else "")
    except ValueError:
        return None


def safe_runtime_config(config_module, overrides: dict | None = None) -> dict:
    """Snapshot retrieval settings without serializing credentials or local paths."""
    values = {name: getattr(config_module, name) for name in SAFE_CONFIG_KEYS
              if hasattr(config_module, name)}
    values["provider_origins"] = {
        name: _safe_origin(getattr(config_module, name, None))
        for name in ("LLM_BASE_URL", "DASHSCOPE_EMBEDDING_BASE_URL", "DASHSCOPE_RERANK_BASE_URL")
    }
    if overrides:
        values.update(overrides)
    return values


def build_run_manifest(
    root: Path,
    *,
    mode: str,
    dataset_path: Path,
    dataset_role: str,
    safe_config: dict,
    extra_inputs: tuple[Path, ...] = (),
) -> dict:
    """Bind results to relevant source, data, dependency, runtime and safe config hashes."""
    root = root.resolve()
    checked_input_hashes = {}
    if dataset_role == "locked_test":
        try:
            dataset_bytes = dataset_path.read_bytes()
            dataset = json.loads(dataset_bytes.decode("utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("locked_test manifest requires a readable dataset") from exc
        if not isinstance(dataset, dict) or dataset.get("dataset_role") != dataset_role:
            raise ValueError("locked_test manifest dataset_role does not match its dataset")
        _, checked_input_hashes = _validate_dataset_role(dataset, dataset_path, root)
        checked_input_hashes[dataset_path.resolve()] = hashlib.sha256(dataset_bytes).hexdigest()
    inputs = [dataset_path, root / "tests/fixtures/retrieval_gold.json"]
    inputs.extend(checked_input_hashes)
    try:
        import config

        for name in (
            "KB_CHUNKS_PATH", "QUESTIONS_PATH", "VECTORS_PATH",
            "EMBEDDING_CACHE_PATH", "RERANK_CACHE_PATH",
        ):
            value = getattr(config, name, None)
            if value:
                path = Path(value)
                inputs.append(path if path.is_absolute() else root / path)
    except (ImportError, AttributeError):
        pass
    inputs.extend(extra_inputs)
    input_hashes = {}
    labeled_paths = {}
    for path in inputs:
        path = path.resolve()
        try:
            label = path.relative_to(root).as_posix()
        except ValueError:
            label = f"external:{path.name}"
        if dataset_role == "locked_test":
            if label in labeled_paths and labeled_paths[label] != path:
                raise ValueError(f"locked_test manifest input labels collide: {label}")
            labeled_paths[label] = path
        input_hashes[label] = (
            checked_input_hashes[path] if path in checked_input_hashes else sha256_file(path)
        )

    source_names = set(SOURCE_INPUTS)
    for source_dir in ("agents", "retrieval"):
        source_names.update(
            path.relative_to(root).as_posix()
            for path in (root / source_dir).glob("*.py")
            if path.is_file()
        )
    source_hashes = {
        name: sha256_file(root / name)
        for name in sorted(source_names)
        if (root / name).is_file()
    }
    try:
        import config

        provider_origin = _safe_origin(getattr(config, "LLM_BASE_URL", None))
    except ImportError:
        provider_origin = None

    status = _git_value(root, "status", "--porcelain")
    return {
        "schema_version": 1,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace(
            "+00:00", "Z"
        ),
        "mode": mode,
        "dataset_role": dataset_role,
        "repository": {
            "head": _git_value(root, "rev-parse", "HEAD"),
            "worktree_dirty": bool(status),
            "source_sha256": source_hashes,
        },
        "runtime": {"python": platform.python_version(), "platform": platform.platform()},
        "provider_origin": provider_origin,
        "safe_config": safe_config,
        "input_sha256": input_hashes,
    }


def answer_evaluation_state(dataset_role: str) -> dict:
    """Prevent proxy coverage from being presented as answer or holdout quality."""
    return {
        "context_coverage": "diagnostic_proxy_only",
        "answer_quality": "not_scored_without_bound_human_review",
        "citation_quality": "not_scored_without_bound_human_review",
        "independent_generalization": (
            "blocked" if dataset_role == "development" else "requires_scored_review_artifact"
        ),
    }
