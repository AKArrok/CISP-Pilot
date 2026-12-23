"""Paired review query experiment on an isolated server with synthetic calibration data."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from tests.mysql_analytics_smoke import MODULE, ROOT, instance, migrate
from tests.mysql_review_policy import fixtures, REVIEW_QUERY, SCOPE, SQL, SEED

ARCHIVE = ROOT / "docs/engineering-delivery/review-pending-20261223"
NOW = 1_790_000_000
THREAD = "uniform-0"
ROUNDS = 20


def insert_tasks(cur, thread, ids, start, stop):
    rows = []
    for index in range(start, stop):
        question = ids[index % len(ids)]
        evidence = json.dumps([
            {"question_id": question, "correct": None},
            {"question_id": question, "correct": True},
            {"question_id": "other", "correct": False},
        ])
        rows.append((thread, f"fixture-{index}", evidence, index, index))
    if rows:
        cur.executemany(
            """INSERT INTO calibration_hypotheses
            (thread_id,knowledge_point_id,trigger_question_id,trigger_correct,status,evidence_json,
             calibration_reason,presentation_count,created_at,updated_at)
            VALUES (%s,%s,'trigger',0,'pending',%s,'',1,%s,%s)""", rows,
        )


def expected_cards(cards, blocked):
    seen = Counter()
    expected = []
    for due, neg_lapses, qid, domain in cards:
        if qid not in blocked:
            seen[domain] += 1
            if seen[domain] <= 5:
                expected.append((qid, domain, float(due), -neg_lapses))
    return sorted(expected)


def measure(cur, statements, expected):
    params = dict(owner="review-owner", thread=THREAD, now=NOW, batchSize=5)
    result = {}
    for key, sql in statements.items():
        cur.execute("EXPLAIN ANALYZE " + sql, params)
        result[key] = dict(plan=cur.fetchone()[0].splitlines(), ns=[])
    for pair in range(-2, ROUNDS):
        order = list(statements)
        if pair % 2:
            order.reverse()
        for key in order:
            start = perf_counter_ns()
            cur.execute(statements[key], params)
            rows = cur.fetchall()
            elapsed = perf_counter_ns() - start
            assert sorted(rows) == expected, (key, pair, len(rows), len(expected))
            if pair >= 0:
                result[key]["ns"].append(elapsed)
    for metrics in result.values():
        samples = metrics["ns"]
        metrics["p50_ms"] = median(samples) / 1e6
        metrics["p95_ms"] = sorted(samples)[18] / 1e6
    result["paired_wins"] = sum(
        new < old for old, new in zip(result["before"]["ns"], result["after"]["ns"], strict=True)
    )
    result["expected_sha256"] = sha256(json.dumps(expected).encode()).hexdigest()
    return result


def benchmark(cur, version):
    with_files = [ARCHIVE / "baseline-view.sql", MODULE / "mysql/003_review_eligibility.sql",
                  MODULE / "mysql/004_review_pending.sql"]
    for stmt in (MODULE / "mysql/002_due_window.sql").read_text("utf8").split(";"):
        if stmt.strip():
            cur.execute(stmt)
    for path in with_files:
        cur.execute(path.read_text("utf8"))
    statements = {
        k: re.sub(r":(\w+)", r"%(\1)s", query)
        for k, query in (("before", (ARCHIVE / "baseline.sql").read_text("utf8")), ("after", REVIEW_QUERY))
    }
    cards = fixtures(cur, NOW)[THREAD]
    ids = [row[2] for row in cards]
    insert_tasks(cur, "uniform-1", ids, 0, 1000)
    cur.executemany(
        """INSERT INTO calibration_hypotheses
        (thread_id,knowledge_point_id,trigger_question_id,trigger_correct,status,evidence_json,
         calibration_reason,presentation_count,created_at,updated_at)
        VALUES (%s,'fixture','trigger',0,%s,%s,'',1,0,0)""",
        [(THREAD, "resolved", json.dumps([{"question_id": ids[-1]}])),
         (THREAD, "pending", "malformed")],
    )
    result = dict(version=version, seed=SEED, now=NOW, rounds=ROUNDS, cases={})
    result["files"] = {p.name: sha256(p.read_bytes()).hexdigest()
                       for p in [*with_files, SCOPE, SQL, ARCHIVE / "baseline.sql", Path(__file__)]}
    last = 0
    for n in (0, 3, 30, 100):
        insert_tasks(cur, THREAD, ids, last, n)
        last = n
        cur.execute("ANALYZE TABLE calibration_hypotheses")
        cur.fetchall()
        result["cases"][n] = metrics = measure(cur, statements, expected_cards(cards, set(ids[:n])))
        print(n, [(k, metrics[k]["p50_ms"], metrics[k]["p95_ms"]) for k in statements],
              "wins", metrics["paired_wins"], flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="cisp-pending-") as tmp:
        with instance(Path(tmp)) as (db, env, _, version):
            migrate(env, "d5e6f7a8b9c0")
            with db.cursor() as cur:
                report = benchmark(cur, version)
        with args.output.open("x", encoding="utf8") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
