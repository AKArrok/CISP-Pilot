"""Public, deterministic demonstration of citation identity vs selected evidence."""
import json

from agents.sources import citation_is_verifiable
from scripts.course_excerpt_answer import explanation_window_violations, render_course_question_parts


def demo():
    question = "蓝组何时提交日报？"
    contexts = [{"source": "合成交接手册", "page": 3, "text": "蓝组每天九时提交日报。\n绿组每天十时提交日报。"}]
    selection = dict(ask=question, ranges=[{"source": 1, "start": 1, "end": 1}])

    def render(explanation, guard):
        raw = json.dumps({"parts": [dict(selection, explanation=explanation)]}, ensure_ascii=False)
        answer = render_course_question_parts(raw, question, contexts, allow_explanation=True, guard_window=guard)
        return answer, explanation_window_violations(raw, contexts)

    unsupported = "根据交接手册，蓝组每天十时提交日报。"
    supported = "根据交接手册，蓝组每天九时提交日报。"
    before, flags = render(unsupported, False)
    after, _ = render(unsupported, True)
    correct, _ = render(supported, True)
    return dict(question=question, source=contexts[0]["text"], before=before,
                citation_matches=citation_is_verifiable(before, contexts),
                outside_lines=[flag["line"] for flag in flags], after=after, control=correct)


if __name__ == "__main__":
    result = demo()
    print(f"问题：{result['question']}\n原文（仅选第 1 行）\n{result['source']}")
    print(f"\n检查前\n{result['before']}")
    print(f"\n来源编号匹配：{result['citation_matches']}，说明命中未选行：{result['outside_lines']}")
    print(f"\n检查后\n{result['after']}\n\n正确解释对照\n{result['control']}")
