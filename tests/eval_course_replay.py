"""Offline audit of the Dec 15 Flash trials. Requires local packets. Never dispatches."""
import asyncio
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage

from agents.course_evidence import answer_from_course_evidence
from scripts.audit_receipt_sources import audit, digest
from scripts.course_excerpt_answer import (
    build_course_review_message, explanation_window_violations, render_course_question_parts,
)

REPORT = Path("docs/engineering-delivery/flash-retention-20261215")
BATCHES = ("", "identifier", "remaining", "guard")


def read(path):
    return json.loads(path.read_bytes())


def require(condition, field):
    if not condition:
        raise ValueError(f"Replay mismatch: {field}")


async def replay(selection, case):
    """No provider object is constructed, even when the prompt has drifted."""
    state = {"question": case["question"], "contexts": case["contexts"]}
    with patch("agents.course_evidence.llm_ainvoke_with_retry", return_value=AIMessage(content=selection)) as invoke:
        response = await answer_from_course_evidence(state, MagicMock(), {})
        invoke.assert_awaited_once()
        messages = invoke.await_args.args[1]
    require(response["messages"][0].content == response["answer"], "message")
    return response["answer"], [m.content for m in messages]


async def main():
    audit(Path.cwd())
    changed = {}
    output = {}
    for batch in BATCHES:
        folder = Path("data/evaluation/flash-20261215" + ("-" + batch if batch else ""))
        summary = read(REPORT / ((batch + "-" if batch else "") + "flash.json"))
        frozen = read(folder / "inputs.json")
        encoded = json.dumps(frozen, sort_keys=True, ensure_ascii=False).encode()
        require(digest(encoded) == summary["fingerprint"], "frozen input")
        require(digest((folder / "batch.py").read_bytes()) == frozen["script"], "runner")
        require(summary == read(folder / "summary.json"), "summary")
        log = (folder / "receipts.jsonl").read_bytes()
        ledger = read(folder / "ledger-reconciliation.json")
        snapshot = "audit" + ("-" + batch if batch else "") + ".json"
        require(digest((folder / "ledger-reconciliation.json").read_bytes()) == read(REPORT / snapshot)["ledger_sha256"],
                "audit snapshot")
        require(digest(log) == ledger["batches"][-1]["raw_sha256"], "receipt log")
        rows = [json.loads(line)["response"] for line in log.splitlines()]
        index = 0
        gaps = flags = 0

        def take(stage, key, *, summary=summary, rows=rows, folder=folder, frozen=frozen):
            nonlocal index
            row = summary["ledger"][index]
            result = rows[index]
            index += 1
            require((row["case"], row["stage"]) == (key, stage), "case order")
            require(result == read(folder / f"{index}-receipt.json"), "response")
            request = read(folder / f"{index}-request.json")
            messages = request.pop("messages")
            require(request == frozen["options"], "options")
            require([m["role"] for m in messages] == ["system", "user"], "roles")
            return result["choices"][0]["message"]["content"], [m["content"] for m in messages]

        for case in frozen["cases"]:
            key, question, contexts = case["id"], case["question"], case["contexts"]
            if batch == "guard":
                require(changed.pop(key) == case, "changed case")
                answer = case["answer"]
            else:
                raw, messages = take("select", key)
                current, prompt = await replay(raw, case)
                require(prompt == messages, "selection prompt")
                answer = render_course_question_parts(raw, question, contexts,
                                                      allow_qualified=True, allow_explanation=True)
                require(answer == read(folder / f"{key}-answer.json"), "original answer")
                count = len(explanation_window_violations(raw, contexts))
                require(count == summary["results"][key]["window_issues"], "raw flags")
                require(bool(count) == (answer != current), "fallback")
                if count:
                    flags += 1
                    changed[key] = dict(case, answer=current)
            evidence = "\n\n".join(f"资料{i}: 来源 {c['source']} 第{c['page']}页\n{c['text']}"
                                    for i, c in enumerate(contexts, 1))
            for n in (1, 2):
                raw, messages = take(f"review{n}", key)
                require(messages == [frozen["review"], build_course_review_message(question, evidence, answer)],
                        "review prompt")
                result = json.loads(raw)
                require(result["verdict"] == summary["results"][key]["reviews"][n - 1] == "pass"
                        and result["issues"] == [], "verdict")
                gaps += bool(result["gaps"])
        require(index == len(rows) == len(summary["ledger"]), "count")
        output[batch or "legacy_questions"] = dict(calls=index, reviews_with_gaps=gaps, flagged_selections=flags)
    require(not changed, "unreviewed fallback")
    return output


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), indent=2))
