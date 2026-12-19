"""Offline replay of the frozen 100-question selection trial. No model calls."""
from collections import Counter
import json
from pathlib import Path
import re

from agents.course_evidence import LINE_SYSTEM, course_relation_questions
from agents.sources import citation_is_verifiable
from retrieval.bm25 import BM25Index
from scripts.qa_inventory import PRIVATE, write
from scripts.course_excerpt_answer import (
    explanation_window_violations, number_course_contexts, render_course_question_parts,
)
from tests.eval_retrieval_gold import resolve_relevant_parent_ids
from tests.eval_title_identifier import top_six

PACKET = Path("data/evaluation/qa-flash-20261219")


def load(path):
    return json.loads(path.read_bytes())


def selection(raw, question, contexts, labels):
    flags = dict(retrieved=any(c.get("parent_id", c["id"]) in labels for c in contexts),
                 relation=bool(course_relation_questions(question)))
    if raw is None:
        return dict(flags, missing=True), None
    try:
        before, after = [
            render_course_question_parts(raw, question, contexts, allow_qualified=True,
                                         allow_explanation=True, guard_window=guard)
            for guard in (False, True)
        ]
    except (ValueError, TypeError, KeyError) as exc:
        return dict(flags, rejected=True, error=str(exc).split(":")[0][:75]), None
    parts = json.loads(raw)["parts"]
    sources = {r["source"] for part in parts for r in part["ranges"]}
    selected = {c.get("parent_id", c["id"]) for i, c in enumerate(contexts, 1) if i in sources}
    issues = explanation_window_violations(raw, contexts)
    valid = not sources or citation_is_verifiable(after, contexts)
    return dict(flags, rendered=True, evidence=bool(sources), abstained=not sources,
                partial=bool(sources) and any(not p["ranges"] for p in parts),
                selected=bool(labels & selected), guarded=before != after,
                flagged=bool(issues), flagged_lines=len(issues), invalid_citation=not valid), after if valid else None


def replay():
    questions = load(Path("tests/fixtures/retrieval_holdout.json"))
    chunks = load(Path("data/kb_chunks.json"))
    index = BM25Index.build(chunks)
    requests = load(PACKET / "requests.json")
    windows = load(PACKET / "ids.json")
    for i, (case, request, ids) in enumerate(zip(questions, requests, windows, strict=True), 1):
        question = case["question"]
        contexts = top_six(index.search_with_titles(question, 30))
        prompt = f"本轮问题\n{question}\n\n{number_course_contexts(contexts)}"
        if (case["id"] != request["id"] or [c["id"] for c in contexts] != ids
                or [m["content"] for m in request["body"]["messages"]] != [LINE_SYSTEM, prompt]):
            raise ValueError(f"Frozen case drift at {i}")
        path = PACKET / f"{i}-receipt.json"
        raw = None
        if path.exists():
            if load(PACKET / f"{i}-sent.json") != request["body"]:
                raise ValueError(f"Sent request drift at {i}")
            result = load(path)["choices"][0]
            if result["finish_reason"] == "stop":
                raw = result["message"]["content"]
        labels = resolve_relevant_parent_ids(chunks, case)
        if not labels:
            raise ValueError("Unresolved labels")
        flags, answer = selection(raw, question, contexts, labels)
        yield case, contexts, flags, answer


def report():
    counts = Counter()
    rows = []
    for i, (_, _, flags, _) in enumerate(replay(), 1):
        # Exceptions may contain text from a private response, so only retain the failure class here.
        flags.pop("error", None)
        counts.update(flags)
        rows.append(dict(index=i, **flags))
    return dict(n=len(rows), totals=dict(counts), rows=rows)


def browser_packet():
    rows = []
    for i, (_, contexts, _, answer) in enumerate(replay(), 1):
        if answer:
            refs = re.findall(r"\[资料(\d+)\]", answer.split("【出处】")[0])
            rows.append(dict(index=i, answer=answer, expected=list(dict.fromkeys(map(int, refs))),
                             sources=[dict(source=c["source"], page=c["page"]) for c in contexts]))
    return rows


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", action="store_true")
    if parser.parse_args().browser:
        write(PRIVATE / "citation-replay.json", browser_packet())
    else:
        print(json.dumps(report(), indent=2))
