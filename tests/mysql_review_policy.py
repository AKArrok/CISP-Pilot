"""Synthetic policy trade-off and MySQL plan test. No app data or real user accounts."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import random
import re
from statistics import mean, median
from tempfile import TemporaryDirectory
import time

from tests.linux_runtime_smoke import request
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_smoke import MODULE, instance

SQL = MODULE / "src/main/resources/review.sql"
SCOPE = SQL.with_name("review-scope.sql")
REVIEW_QUERY = SCOPE.read_text("utf8") + "\n" + SQL.read_text("utf8")
SCENARIOS = ("one", "uniform", "skew", "sparse")
SEED = 20261223


def fixtures(cur, now):
    rng = random.Random(SEED)
    cur.execute("INSERT INTO users VALUES ('review-owner','synthetic','unused',NOW())")
    questions = {}
    rows = []
    queues = {}
    for scenario in SCENARIOS:
        for i in range(40):
            thread = f"{scenario}-{i}"
            cur.execute("INSERT INTO threads VALUES (%s,'review-owner',NOW())", (thread,))
            due = []
            for j in range(500):
                domain = 0 if scenario == "one" else rng.randrange(10)
                if scenario == "skew":
                    domain = 0 if rng.random() < 0.8 else rng.randrange(1, 10)
                label = f"d-{domain}"
                qid = f"policy-{domain}-{j:03}"
                questions[qid] = label
                late = j < (25 if scenario == "sparse" else 250)
                ts = now - rng.randint(1, 720) * 3600 if late else now + 86400
                lapses = rng.randrange(5)
                rows.append((thread, qid, label, ts, lapses))
                if late:
                    due.append((ts, -lapses, qid, label))
            queues[thread] = sorted(due)
    cur.executemany(
        """INSERT INTO questions
      (id,source,num,stem,options,answer,analysis,domain,needs_review)
      VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        [
            (qid, "fixture", 0, "synthetic", '{"A":"one","B":"two"}', "A", "", label, 0)
            for qid, label in questions.items()
        ],
    )
    cur.executemany(
        """INSERT INTO question_attributions
        (question_id,attribution_status,agreement_count,evidence_json,reason,classifier_version,created_at,updated_at)
        VALUES (%s,'confirmed',1,'{}','','fixture',%s,%s)""",
        [(qid, now, now) for qid in questions],
    )
    cur.executemany(
        """INSERT INTO learner_review_cards
        (thread_id,question_id,domain,due,lapses,state,stability,difficulty,reps)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        [(*row, 2, 1, 5, 6) for row in rows],
    )
    cur.execute("ANALYZE TABLE learner_review_cards")
    cur.fetchall()
    return queues


def schedule(sorted_cards):
    # Independent reference: annotate every eligible card with its ordinal in that domain.
    ranks = Counter()
    choices = []
    for card in sorted_cards:
        ranks[card[3]] += 1
        choices.append((ranks[card[3]], card))
    return [card for rank, card in sorted(choices)[:5]]


def compare(internal, token, queues):
    by_case = {s: [] for s in SCENARIOS}
    for thread, cards in queues.items():
        items = request(
            internal,
            "GET",
            "/internal/review",
            params={"thread": thread},
            headers={"X-Owner-Id": "review-owner", "X-Analytics-Key": token},
        ).json()["items"]
        picked = schedule(cards)
        assert [(v["id"], v["domain"], v["lapses"]) for v in items] == [
            (c[2], c[3], -c[1]) for c in picked
        ]
        assert cards[0] == picked[0]
        oldest = cards[:5]
        fifo = request(
            internal,
            "GET",
            "/internal/review",
            params={"thread": thread, "order": "OLDEST"},
            headers={"X-Owner-Id": "review-owner", "X-Analytics-Key": token},
        ).json()["items"]
        assert [(v["id"], v["domain"], v["lapses"]) for v in fifo] == [
            (c[2], c[3], -c[1]) for c in oldest
        ]
        # Reference built from the entire queue, without the SQL candidate cap.
        seen = {c[3] for c in cards[:4]}
        nearby = [c for c in cards[4:] if c[3] not in seen and c[0] - cards[4][0] <= 86400]
        expected = cards[:4] + [min(nearby, default=cards[4])]
        mixed = request(
            internal,
            "GET",
            "/internal/review",
            params={"thread": thread, "order": "MIXED"},
            headers={"X-Owner-Id": "review-owner", "X-Analytics-Key": token},
        ).json()["items"]
        assert [(v["id"], v["domain"], v["lapses"]) for v in mixed] == [
            (c[2], c[3], -c[1]) for c in expected
        ]
        by_case[thread.split("-")[0]].append(
            dict(
                mixed=[(i["id"], i["domain"], i["overdueMinutes"] // 60) for i in mixed],
                mixed_domains=len({c[3] for c in expected}),
                mixed_swap=int(expected != oldest),
                fifo=[(i["id"], i["domain"], i["overdueMinutes"] // 60) for i in fifo],
                balanced=[(i["id"], i["domain"], i["overdueMinutes"] // 60) for i in items],
                fifo_domains=len({c[3] for c in oldest}),
                plan_domains=len({c[3] for c in picked}),
                retained=len(set(oldest) & set(picked)),
                due_gap_hours=round(
                    (mean(c[0] for c in picked) - mean(c[0] for c in oldest)) / 3600, 2
                ),
            )
        )
    for name, values in by_case.items():
        print(
            name,
            {
                k: round(mean(r[k] for r in values), 3)
                for k in values[0]
                if k not in ("balanced", "fifo", "mixed")
            },
        )
    return by_case


def verify_eligibility(cur, internal, token, cards):
    # Use the single-domain queue after comparison. Removing five eligible rows
    # must pull in the next five, not leave the page empty after window ranking.
    def ids():
        response = request(
            internal, "GET", "/internal/review", params={"thread": "one-0"},
            headers={"X-Owner-Id": "review-owner", "X-Analytics-Key": token},
        )
        return [item["id"] for item in response.json()["items"]]

    expected = [row[2] for row in cards[:10]]
    assert ids() == expected[:5]
    # Duplicate IDs, closed records and identical IDs from another learner
    # must not remove the next candidate or multiply the remaining cards.
    cur.executemany(
        """INSERT INTO calibration_hypotheses
        (thread_id,knowledge_point_id,trigger_question_id,trigger_correct,status,evidence_json,
         calibration_reason,presentation_count,created_at,updated_at)
        VALUES (%s,'fixture','trigger',0,%s,%s,'',1,0,0)""",
        [
            ("one-0", "pending", json.dumps([{"question_id": expected[0]}] * 2)),
            ("one-0", "pending", "malformed"),
            ("one-0", "resolved", json.dumps([{"question_id": expected[1]}])),
            ("one-1", "pending", json.dumps([{"question_id": expected[1]}])),
        ],
    )
    assert ids() == expected[1:6]
    cur.execute("UPDATE calibration_hypotheses SET status='resolved' WHERE thread_id='one-0'")
    assert ids() == expected[:5]
    cur.executemany("DELETE FROM question_attributions WHERE question_id=%s",
                    [(qid,) for qid in expected[:5]])
    assert ids() == expected[5:10]
    cur.executemany(
        """INSERT INTO knowledge_points
           (id,domain,name,evidence_count,question_count,status)
           VALUES (%s,'d-0','test',1,1,'active')""", [("kp-a",), ("kp-b",)]
    )
    cur.executemany(
        """INSERT INTO question_knowledge_points
           (question_id,knowledge_point_id,confidence,is_primary,tag_source)
           VALUES (%s,%s,1,1,%s)""",
        [(expected[0], "kp-a", "heuristic"), (expected[1], "kp-a", "manual"),
         (expected[1], "kp-b", "manual"), (expected[2], "kp-a", "manual")],
    )
    assert ids() == [expected[2], *expected[5:9]]
    print("PASS pre-window refill, missing attribution, heuristic, ambiguous and single manual tag")


def measure(cur, thread, now):
    stmt = re.sub(r":(\w+)", r"%(\1)s", REVIEW_QUERY)
    params = dict(thread=thread, owner="review-owner", now=now, batchSize=5)
    cur.execute("EXPLAIN ANALYZE " + stmt, params)
    plan = cur.fetchone()[0].splitlines()
    cur.execute(stmt, params)
    expected = sorted(cur.fetchall())
    samples = []
    for _ in range(30):
        start = time.perf_counter_ns()
        cur.execute(stmt, params)
        rows = cur.fetchall()
        samples.append(time.perf_counter_ns() - start)
        assert sorted(rows) == expected
    return dict(
        plan=plan,
        ns=samples,
        p50=median(samples) / 1e6,
        p95=sorted(samples)[math.ceil(0.95 * len(samples)) - 1] / 1e6,
        digest=sha256(str(expected).encode()).hexdigest(),
    )


def experiment(out, db, owner, other, internal, origin, token, java):
    now = int(time.time())
    result = dict(seed=SEED, now=now, sql_sha256=sha256(REVIEW_QUERY.encode()).hexdigest())
    with db.cursor() as cur:
        queues = fixtures(cur, now)
        for state in ("INVISIBLE", "VISIBLE"):
            cur.execute(f"ALTER TABLE learner_review_cards ALTER INDEX ix_review_due {state}")
            result[state] = {name: measure(cur, name + "-0", now) for name in ("uniform", "sparse")}
            for name, metrics in result[state].items():
                print(state, name, metrics["p50"], metrics["p95"])
        for name, metrics in result["VISIBLE"].items():
            assert metrics["digest"] == result["INVISIBLE"][name]["digest"]
        result["cases"] = compare(internal, token, queues)
        verify_eligibility(cur, internal, token, queues["one-0"])
    json.dump(result, out, indent=2)
    out.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with (
        TemporaryDirectory(prefix="cisp-policy-") as tmp,
        args.output.open("x", encoding="utf8") as out,
    ):
        with instance(Path(tmp)) as (db, env, number, version):
            print("MySQL", version)
            run(
                Path(tmp),
                db,
                env,
                number,
                check=lambda *values: experiment(out, *values),
                review=True,
            )
