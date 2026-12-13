from domains import DOMAINS
from quiz.diagnosis import _choose_domain, _focus_domain
from tests.eval_diagnostic_policy import Bank, POLICIES, evaluate, replay, student


def test_replay_pairs_and_limits():
    order, outcomes = student(7, True)
    for policy in POLICIES:
        session, stats = replay(policy, order[:2], outcomes, 7, Bank())
        assert 6 <= len(session["responses"]) <= 12
        assert len(set(session["question_ids"])) == len(session["responses"])
        for d, row in stats.items():
            assert row["correct"] == sum(outcomes[d][:row["attempts"]])


def test_seeded_comparison_repeats():
    assert evaluate(False, 2, range(4)) == evaluate(False, 2, range(4))


def test_control_error_is_rechecked_only_in_supported_setting():
    bank = Bank()
    focus = DOMAINS[:2]
    control = DOMAINS[2]
    rows = [{"domain": d, "correct": True} for d in focus * 2]
    rows.append({"domain": control, "correct": False})
    session = dict(responses=rows, selected_domains=focus, question_ids=[], max_questions=12)
    assert _choose_domain(session, bank) == control
    for limit in (6, 11, 13, 20):
        assert _choose_domain(dict(session, max_questions=limit), bank) == focus[0]
    rows.append({"domain": control, "correct": True})
    assert _choose_domain(session, bank) == control
    rows.append({"domain": control, "correct": False})
    assert _choose_domain(session, bank) == DOMAINS[3]
    bank.items[DOMAINS[3]] = []
    assert _choose_domain(session, bank) == _focus_domain(session, bank)
