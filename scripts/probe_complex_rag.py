"""Freeze source-grounded cases, screen full RAG, compare equal-cap retrieval arms.

Live modes send retrieved course excerpts to configured rerank/LLM providers.
No DB, memories or persistent production caches are written.
"""
from __future__ import annotations

import argparse
import asyncio
import functools
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from langchain_core.callbacks import BaseCallbackHandler  # noqa: E402
from langchain_core.messages import HumanMessage, SystemMessage  # noqa: E402
from langchain_openai import ChatOpenAI  # noqa: E402

from agents import evidence, graph  # noqa: E402
import config  # noqa: E402
from data_ingest import manifest  # noqa: E402
import llms  # noqa: E402
from retrieval.hybrid import HybridRetriever  # noqa: E402
from retrieval import reranker  # noqa: E402
from retrieval.rank_features import fold_near_duplicate_pages, rerank_with_features  # noqa: E402
from scripts.rag_harness_contract import (  # noqa: E402
    METRIC_CONTRACT,
    answer_evaluation_state,
    build_run_manifest,
    safe_runtime_config,
    validate_dataset_role,
)
from storage import cache  # noqa: E402
from tests.eval_retrieval_gold import matches_evidence  # noqa: E402


SPECS = [
    ("disaster_planning", "灾难恢复规划案例：BIA分析什么？RTO与RPO分别衡量什么？完整、差分和增量备份有什么区别？",
     ["continuity_bia", "continuity_rto_rpo", "continuity_backup_types"]),
    ("recovery_sites", "比较灾难恢复方案：RTO和RPO有什么区别，我国重要信息系统灾难恢复有哪些等级，备用场所有哪些类型？",
     ["continuity_rto_rpo", "continuity_recovery_levels", "continuity_standby_sites"]),
    ("incident_response", "安全事件处置案例：事件按影响分为哪四级，从准备到总结怎样处置，补丁管理从评估到归档又有哪些步骤？",
     ["continuity_event_levels", "continuity_incident_process", "operations_patch_management"]),
    ("ipsec_design", "比较IPSec的协议和模式：AH与ESP分别提供什么安全能力，传输与隧道模式分别还有什么名称？",
     ["network_ipsec_ah_esp", "network_ipsec_modes"]),
    ("network_defense", "设计网络防护与监测方案：包过滤、电路代理和应用代理防火墙分别在哪些层工作，IDS误用与异常检测有什么区别，SOC有哪些核心功能？",
     ["network_firewall_type_comparison", "network_ids_detection", "network_soc_functions"]),
    ("application_review", "应用安全审查案例：SQL注入的本质、XSS发生原因与服务器端防范、代码安全审核目的和分析方法分别是什么？",
     ["computing_sql_injection", "computing_xss", "software_code_review"]),
    ("risk_assessment", "风险评估案例：评估分哪四个阶段，管理、基础平台与辅助工具分别做什么，渗透测试有哪些优点和局限？",
     ["assessment_risk_process", "assessment_tools", "software_penetration_test"]),
    ("isms_delivery", "建立ISMS案例：规划建立阶段和实施运行阶段分别做什么，体系文档有哪些层次，高层与底层分别是什么？",
     ["management_isms_plan", "management_isms_do", "management_document_hierarchy"]),
]


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def fingerprint(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def norm(text):
    return re.sub(r"\s+", "", text).lower()


def coverage(case, contexts):
    if not case["requirements"]:
        raise ValueError("coverage requires at least one atomic requirement")
    rows = []
    for req in case["requirements"]:
        exact = [i for i, c in enumerate(contexts, 1)
                 if any(matches_evidence(c, anchor) for anchor in req["evidence"])]
        # Same content on a different source/page must not be counted as a proven miss.
        equivalent = [i for i, c in enumerate(contexts, 1)
                      if any(all(norm(t) in norm(c["text"]) for t in a["must_contain"])
                             for a in req["evidence"])]
        rows.append({"id": req["id"], "anchor_chunks": exact,
                     "term_equivalent_chunks": equivalent,
                     "candidate_missing": not exact and not equivalent})
    return {"metric_id": METRIC_CONTRACT["context_coverage"]["metric_id"],
            "interpretation": METRIC_CONTRACT["context_coverage"]["meaning"],
            "limitations": METRIC_CONTRACT["context_coverage"]["does_not_establish"],
            "requirements": rows,
            "anchor_fraction": sum(bool(r["anchor_chunks"]) for r in rows) / len(rows),
            "content_proxy_fraction": sum(not r["candidate_missing"] for r in rows) / len(rows)}


def _nearest_rank(values, quantile):
    ordered = sorted(values)
    if not ordered:
        return None
    index = max(0, min(len(ordered) - 1, math.ceil(len(ordered) * quantile) - 1))
    return ordered[index]


def summarize_comparison(result):
    """Descriptive run summary; missing provider usage is unknown, never zero."""
    groups = {}
    for case in result.get("cases", []):
        for arm in case.get("arms", []):
            groups.setdefault(arm.get("name", "unknown"), []).append(arm)
    summary = {}
    for name, arms in groups.items():
        latencies = [row["elapsed_ms"] for row in arms if isinstance(row.get("elapsed_ms"), (int, float))]
        total_tokens = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        usage_known = 0
        usage_unknown = 0
        model_names = set()
        for arm in arms:
            calls = arm.get("llm_calls", [])
            known_calls = bool(calls) and all(
                isinstance(call.get("usage"), dict)
                and all(isinstance(call["usage"].get(key), int)
                        for key in total_tokens)
                for call in calls
            )
            if known_calls:
                usage_known += 1
                for call in calls:
                    for key in total_tokens:
                        total_tokens[key] += call["usage"][key]
            else:
                usage_unknown += 1
            model_names.update(call.get("model_name") for call in calls if call.get("model_name"))
        summary[name] = {
            "attempts": len(arms),
            "valid": sum(row.get("status") == "valid" for row in arms),
            "invalid": sum(row.get("status") != "valid" for row in arms),
            "elapsed_ms_p50": _nearest_rank(latencies, 0.50),
            "elapsed_ms_p95": _nearest_rank(latencies, 0.95),
            "latency_sample_count": len(latencies),
            "llm_usage_known_attempts": usage_known,
            "llm_usage_unknown_attempts": usage_unknown,
            "llm_token_totals_known_attempts_only": total_tokens,
            "provider_reported_models": sorted(model_names),
        }
    return {"scope": "descriptive_only_small_sample; no significance claim",
            "token_scope": "LLM usage only; embedding and reranker provider cost not included",
            "by_arm": summary}


def cap_contexts(contexts, question, *, rank=True):
    """Identical 5-parent/6000-character answer budget, with no gold-informed selection."""
    if rank:
        contexts = fold_near_duplicate_pages(rerank_with_features(question, contexts))
    kept, seen, remaining = [], set(), 6000
    for c in contexts:
        key = c.get("parent_id", c["id"])
        if key in seen:
            continue
        seen.add(key)
        if not remaining or len(kept) == 5:
            break
        text = c["text"][:remaining]
        kept.append({**c, "text": text})
        remaining -= len(text)
    return kept


class Usage(BaseCallbackHandler):
    def __init__(self):
        self.calls = []

    def on_llm_end(self, response, **kwargs):
        for generation in response.generations:
            message = getattr(generation[0], "message", None)
            metadata = getattr(message, "response_metadata", {}) or {}
            llm_output = getattr(response, "llm_output", {}) or {}
            self.calls.append({"usage": getattr(message, "usage_metadata", None),
                               "model_name": metadata.get("model_name") or llm_output.get("model_name"),
                               "system_fingerprint": metadata.get("system_fingerprint"),
                               "finish_reason": metadata.get("finish_reason")})


def model(usage, answer=False):
    return ChatOpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY,
                      model=config.LLM_MODEL if answer else config.SIMPLE_LLM_MODEL,
                      temperature=0, request_timeout=60 if answer else 20, max_retries=0,
                      extra_body={"max_tokens": 8192 if answer else 700},
                      callbacks=[usage])


def prepare(directory):
    output_path = directory / "cases.json"
    if output_path.exists():
        raise FileExistsError(f"Preserve frozen dataset: {output_path}")
    gold = {c["id"]: c for c in read(ROOT / "tests/fixtures/retrieval_gold.json")}
    chunks = read(config.KB_CHUNKS_PATH)
    cases = []
    for case_id, question, ids in SPECS:
        requirements = [gold[i] for i in ids]
        proof = {}
        for req in requirements:
            found = [c for c in chunks if any(matches_evidence(c, a) for a in req["evidence"])]
            if not found:
                raise ValueError(f"unresolved evidence: {req['id']}")
            unique = {c.get("parent_id", c["id"]): c for c in found}
            proof[req["id"]] = list(unique.values())
        cases.append({"id": case_id, "question": question, "requirements": requirements,
                      "corpus_proof": proof})
    payload = {"dataset_role": "development",
               "independent_from_development": False,
               "scope": "source-derived development cases; no external holdout labels",
               "kb_sha256": fingerprint(config.KB_CHUNKS_PATH),
               "gold_sha256": fingerprint(ROOT / "tests/fixtures/retrieval_gold.json"),
               "selection_rule": "first three baseline cases with missing content proxy",
               "budgets": {"planning_model_calls_max": 3, "retrieval_queries_max": 6,
                           "planning_and_retrieval_seconds_max": 90,
                           "results_per_query_max": 2, "answer_parents_max": 5,
                           "answer_characters_max": 6000, "answer_output_tokens_max": 1600},
               "cases": cases}
    save(output_path, payload)
    print(json.dumps({"prepared": len(cases), "dataset_role": payload["dataset_role"],
                      "case_file_sha256": fingerprint(output_path)}))


def setup():
    config.ENABLE_EVIDENCE_SUBAGENT = False
    config.ALLOW_DENSE_DEGRADATION = False
    config.EMBEDDING_CLIENT_TIMEOUT = 10
    config.DASHSCOPE_EMBEDDING_MAX_RETRIES = 0
    config.DASHSCOPE_RERANK_MAX_RETRIES = 0
    count = len(read(config.QUESTIONS_PATH))
    manifest.validate_index = functools.partial(manifest.validate_index, active_question_count=count)
    cache._mem_store = {}
    cache._client, cache._live = cache._MemClient(), False
    # Read existing model-matched caches; new values stay in this process only.
    if config.ENABLE_DENSE_RETRIEVAL:
        embedding = llms.get_embeddings()
        embedding._save_cache = lambda: None
    if config.ENABLE_RERANKING:
        remote_ranker = llms.get_reranker()
        remote_ranker._save_cache = lambda: None
    failures = []
    original = reranker._rerank_remote

    def checked(*args):
        try:
            return original(*args)
        except Exception as exc:
            failures.append(type(exc).__name__)
            raise

    reranker._rerank_remote = checked
    retriever = HybridRetriever.get()

    def retrieve(query, k=2, variants=None):
        before = len(failures)
        result = retriever.retrieve(query, k, None, None, variants or [])
        if retriever._dense_degraded or len(failures) != before:
            raise RuntimeError("full retrieval invalid: provider fallback")
        return result

    return retrieve


async def screen(directory):
    dataset = read(directory / "cases.json")
    dataset_role = validate_dataset_role(dataset, directory / "cases.json")
    assert dataset["kb_sha256"] == fingerprint(config.KB_CHUNKS_PATH)
    retrieve = setup()
    usage = Usage()
    graph.get_simple_llm = lambda: model(usage)
    original = llms.invoke_structured
    graph.invoke_structured = lambda llm, cls, msgs: original(llm, cls, msgs, max_retries=1)
    result = {"dataset_sha256": fingerprint(directory / "cases.json"),
              "dataset_role": dataset_role,
              "metric_contract": METRIC_CONTRACT,
              "answer_evaluation": answer_evaluation_state(dataset_role),
              "run_manifest": build_run_manifest(
                  ROOT, mode="screen", dataset_path=directory / "cases.json",
                  dataset_role=dataset_role,
                  safe_config=safe_runtime_config(config),
              ),
              "pipeline": "configured RAG; external rerank " + ("enabled" if config.ENABLE_RERANKING else "disabled by user"),
              "config": {k: getattr(config, k) for k in (
                  "ENABLE_DENSE_RETRIEVAL", "ENABLE_QUERY_VARIANTS", "ENABLE_RERANKING",
                  "RERANK_BACKEND", "ENABLE_FEATURE_RERANKING", "ENABLE_LEARNED_RANKING",
                  "RETRIEVER_K", "LLM_MODEL", "EMBEDDING_BACKEND")}, "cases": []}
    for case in dataset["cases"]:
        t0, start = time.perf_counter(), len(usage.calls)
        row = {"id": case["id"], "question": case["question"], "status": "invalid"}
        try:
            state = {"question": case["question"], "messages": [HumanMessage(content=case["question"])]}
            state.update(await graph.route(state))
            if len(usage.calls) == start:
                raise RuntimeError("route provider failed; not a full baseline")
            if state["intent"] != "knowledge":
                raise RuntimeError("route rejected knowledge question")
            state.update(await graph.rewrite(state))
            if config.ENABLE_QUERY_VARIANTS and not state["query_variants"]:
                raise RuntimeError("query variants failed; not a full baseline")
            if any(c["finish_reason"] == "length" for c in usage.calls[start:]):
                raise RuntimeError("planning response truncated")
            contexts = await asyncio.to_thread(retrieve, state["search_query"], 5, state["query_variants"])
            final = cap_contexts(contexts, state["search_query"], rank=False)
            row.update(status="valid", search_query=state["search_query"],
                       variants=state["query_variants"], contexts=contexts,
                       coverage=coverage(case, contexts), capped_coverage=coverage(case, final),
                       relevance_gate_rejects=graph._below_relevance_floor(contexts))
        except Exception as exc:
            row["error_type"] = type(exc).__name__
            row["error"] = str(exc)[:300]
        row.update(elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
                   llm_calls=usage.calls[start:])
        result["cases"].append(row)
        save(directory / "screen.json", result)
        print(json.dumps({k: row[k] for k in ("id", "status", "elapsed_ms")}
                         | {"coverage": row.get("coverage", {}).get("content_proxy_fraction")}))
    misses = [r["id"] for r in result["cases"]
              if r["status"] == "valid" and r["coverage"]["content_proxy_fraction"] < 1]
    save(directory / "selection.json", {"screen_sha256": fingerprint(directory / "screen.json"),
                                        "selected_ids": misses[:3], "candidate_miss_ids": misses,
                                        "status": "requires local semantic review"})


def validate_selection(selection, screening):
    if not selection.get("semantic_review_complete"):
        raise ValueError("semantic review required before final-answer comparison")
    ids = selection["selected_ids"]
    if not ids or len(ids) > 3 or len(set(ids)) != len(ids):
        raise ValueError("select between one and three unique verified misses")
    rows = {row["id"]: row for row in screening["cases"]}
    if any(rows[i]["status"] != "valid" for i in ids):
        raise ValueError("invalid full-RAG baseline cannot enter comparison")


def local_diagnostics(directory):
    """Safe partial-pipeline diagnostics, explicitly never a full baseline."""
    dataset = read(directory / "cases.json")
    dataset_role = validate_dataset_role(dataset, directory / "cases.json")
    config.ENABLE_DENSE_RETRIEVAL = False
    config.ENABLE_RERANKING = False
    config.ENABLE_QUERY_VARIANTS = False
    retrieve = setup()
    result = {"scope": "local sparse + configured feature ranking only; not full RAG",
              "dataset_role": dataset_role,
              "metric_contract": METRIC_CONTRACT,
              "answer_evaluation": answer_evaluation_state(dataset_role),
              "run_manifest": build_run_manifest(
                  ROOT, mode="local_diagnostics", dataset_path=directory / "cases.json",
                  dataset_role=dataset_role,
                  safe_config=safe_runtime_config(
                      config, {"ENABLE_DENSE_RETRIEVAL": False, "ENABLE_RERANKING": False,
                               "ENABLE_QUERY_VARIANTS": False}
                  ),
              ),
              "dataset_sha256": fingerprint(directory / "cases.json"), "cases": []}
    for case in dataset["cases"]:
        contexts = retrieve(case["question"], 5)
        row = {"id": case["id"], "coverage": coverage(case, contexts), "contexts": contexts}
        result["cases"].append(row)
        print(json.dumps({"id": case["id"], "partial_coverage": row["coverage"]["content_proxy_fraction"]}))
    save(directory / "local-diagnostics.json", result)


async def compare(directory):
    dataset = read(directory / "cases.json")
    dataset_role = validate_dataset_role(dataset, directory / "cases.json")
    screening = read(directory / "screen.json")
    selection = read(directory / "selection.json")
    assert selection["screen_sha256"] == fingerprint(directory / "screen.json")
    validate_selection(selection, screening)
    if screening["config"]["ENABLE_RERANKING"] != config.ENABLE_RERANKING:
        raise ValueError("rerank configuration changed between screen and comparison")
    retrieve = setup()
    result = {"dataset_sha256": fingerprint(directory / "cases.json"),
              "dataset_role": dataset_role,
              "metric_contract": METRIC_CONTRACT,
              "answer_evaluation": answer_evaluation_state(dataset_role),
              "run_manifest": build_run_manifest(
                  ROOT, mode="compare", dataset_path=directory / "cases.json",
                  dataset_role=dataset_role,
                  safe_config=safe_runtime_config(config),
                  extra_inputs=(directory / "screen.json", directory / "selection.json"),
              ),
              "screen_sha256": selection["screen_sha256"], "budgets": dataset["budgets"],
              "selection_sampling": "failure_enriched_development_sample; not representative performance",
              "pipeline": screening["pipeline"],
              "note": "equal upper caps, actual spending differs; baseline is natural production budget",
              "cases": []}
    result["budgets"] = {**result["budgets"], "answer_output_tokens_max": 8192}
    result["answer_budget_revision"] = "All arms use 8192 total output tokens including reasoning; the archived 1600-token run truncated all nine answers."
    by_id = {r["id"]: r for r in screening["cases"]}
    for case in dataset["cases"]:
        if case["id"] not in selection["selected_ids"]:
            continue
        baseline = by_id[case["id"]]
        row = {"id": case["id"], "question": case["question"], "arms": []}
        row["shared_screen_preprocessing_calls"] = baseline["llm_calls"]
        for arm in ("production_baseline", "static_decomposition", "adaptive_subagent"):
            t0, usage, searches = time.perf_counter(), Usage(), []

            async def search(query, searches=searches, started=t0):
                if len(searches) >= 6:
                    raise RuntimeError("retrieval query budget exhausted")
                searches.append(query)
                async with asyncio.timeout(max(0, 90 - (time.perf_counter() - started))):
                    return await asyncio.to_thread(retrieve, query, 2)

            arm_result = {"name": arm, "status": "invalid"}
            try:
                if arm == "production_baseline":
                    contexts = cap_contexts(baseline["contexts"], case["question"], rank=False)
                    searches.extend([baseline["search_query"], *baseline["variants"]])
                elif arm == "static_decomposition":
                    resp = await model(usage).ainvoke([
                        SystemMessage(content=evidence.SYSTEM),
                        HumanMessage(content=case["question"] + "\n只规划一次，输出最多三个检索请求。"),
                    ])
                    plan = evidence.Decision.model_validate_json(str(resp.content))
                    if plan.action != "search" or not plan.searches:
                        raise ValueError("empty static plan")
                    queries = list(dict.fromkeys([baseline["search_query"], *baseline["variants"],
                                                   *[s.query for s in plan.searches]]))[:6]
                    pool = []
                    for query in queries:
                        pool.extend(await search(query))
                    contexts = cap_contexts(pool, case["question"])
                else:
                    found = await evidence.run_evidence_agent(case["question"], model=model(usage),
                                                              search=search, deadline_seconds=90)
                    arm_result["agent_report"] = found["evidence_report"]
                    if found["evidence_report"]["status"] == "fallback":
                        raise RuntimeError("agent fallback; not an adaptive success")
                    contexts = cap_contexts(found["contexts"], case["question"])
                graph.get_answer_llm = lambda usage=usage: model(usage, answer=True)
                # Identical answer prompt, no memories or agent commentary in any arm.
                answered = await graph.answer({"question": case["question"], "contexts": contexts,
                                              "messages": [], "evidence_report": None})
                if any(c["finish_reason"] == "length" for c in usage.calls):
                    raise RuntimeError("model response truncated; invalid quality comparison")
                arm_result.update(status="valid", contexts=contexts, coverage=coverage(case, contexts),
                                  answer=answered["answer"], answer_usage=answered["usage"],
                                  relevance_gate_rejects=graph._below_relevance_floor(contexts),
                                  cited_chunk_ids=[int(n) for n in re.findall(r"\[资料(\d+)\]", answered["answer"])])
            except Exception as exc:
                arm_result["error_type"] = type(exc).__name__
            arm_result.update(search_queries=searches, llm_calls=usage.calls,
                              elapsed_ms=round((time.perf_counter() - t0) * 1000, 1))
            row["arms"].append(arm_result)
            partial = result | {"cases": [*result["cases"], row]}
            partial["descriptive_summary"] = summarize_comparison(partial)
            save(directory / "comparison.json", partial)
            print(json.dumps({"id": case["id"], "arm": arm, "status": arm_result["status"],
                              "coverage": arm_result.get("coverage", {}).get("content_proxy_fraction")}))
        result["cases"].append(row)
    result["descriptive_summary"] = summarize_comparison(result)
    save(directory / "comparison.json", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "local", "screen", "compare"])
    parser.add_argument("--directory", type=Path, default=ROOT / "docs/rag-complex-experiment")
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    if args.mode == "prepare":
        prepare(args.directory)
    elif args.mode == "local":
        local_diagnostics(args.directory)
    else:
        # Windows TLS verification uses the already trusted OS certificate store.
        # No certificate installation, verify=False or production configuration change.
        if sys.platform == "win32":
            import truststore

            truststore.inject_into_ssl()
        if args.mode in ("screen", "compare"):
            filename = "screen" if args.mode == "screen" else "comparison"
            existing = args.directory / f"{filename}.json"
            if existing.exists():
                shutil.copyfile(existing, args.directory / f"{filename}-{fingerprint(existing)[:12]}.json")
        asyncio.run(screen(args.directory) if args.mode == "screen" else compare(args.directory))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
