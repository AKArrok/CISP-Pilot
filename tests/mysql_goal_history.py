"""Compare keyset and offset paging on synthetic daily goal revisions only."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from tests.mysql_analytics_smoke import MODULE, instance, migrate

SOURCE = MODULE / "src/main/resources/goal-history.sql"
SIZE = 20_000
INSERT = """INSERT INTO review_goal_revisions (thread_id,version,capacity,submission_id)
            VALUES ('goal-history',%s,%s,%s)"""


def run(cur, version):
    cur.execute((MODULE / "mysql/005_review_goals.sql").read_text("utf8"))
    cur.execute("INSERT INTO users VALUES ('history-owner','fixture','unused',NOW())")
    cur.execute("INSERT INTO threads VALUES ('goal-history','history-owner',NOW())")
    cur.executemany(INSERT, [(i, i % 31, str(i)) for i in range(1, SIZE + 1)])
    cur.execute("ANALYZE TABLE review_goal_revisions")
    cur.fetchall()
    sql = SOURCE.read_text("utf8").replace("?", "%s").strip()
    params = ("goal-history", "goal-history", "history-owner")
    report = dict(mysql=version, size=SIZE, sql_sha256=sha256(SOURCE.read_bytes()).hexdigest(),
                  benchmark_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), cases={})
    for skip in [0, 10000, 19900]:
        conditions = {
            "offset": (sql + " OFFSET %s", (2**31, *params, 6, skip)),
            "keyset": (sql, (SIZE - skip + 1, *params, 6)),
        }
        metrics = report["cases"][skip] = {}
        for name, (stmt, args) in conditions.items():
            cur.execute("EXPLAIN ANALYZE " + stmt, args)
            metrics[name] = dict(plan=cur.fetchone()[0].splitlines(), ns=[])
        for i in range(-2, 20):
            pair = []
            for name in (list(conditions) if i % 2 else reversed(conditions)):
                stmt, args = conditions[name]
                start = perf_counter_ns()
                cur.execute(stmt, args)
                rows = cur.fetchall()
                elapsed = perf_counter_ns() - start
                pair.append(rows)
                if i >= 0:
                    metrics[name]["ns"].append(elapsed)
            assert pair[0] == pair[1]
            assert [r[0] for r in pair[0]] == [SIZE - skip - j for j in range(6)]
        for m in metrics.values():
            m["p50_ms"] = median(m["ns"]) / 1e6
            m["p95_ms"] = sorted(m["ns"])[18] / 1e6
        print(skip, [(k, m["p50_ms"], m["p95_ms"]) for k, m in metrics.items()])

    cur.execute(sql, (2**31, *params, 6))
    cursor = cur.fetchall()[4][0]
    cur.execute(INSERT, (SIZE + 1, 7, "new"))
    cur.execute(sql, (cursor, *params, 6))
    page = [r[0] for r in cur.fetchall()[:5]]
    assert page == list(range(cursor - 1, cursor - 6, -1))
    cur.execute(sql + " OFFSET %s", (2**31, *params, 6, 5))
    offset_page = [r[0] for r in cur.fetchall()[:5]]
    assert offset_page[0] == cursor
    report["after_append"] = dict(before=cursor, by_offset=offset_page, by_keyset=page)
    print("PASS", report["after_append"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="cisp-goal-history-") as tmp:
        with instance(Path(tmp)) as (db, env, _, version):
            migrate(env, "d5e6f7a8b9c0")
            with db.cursor() as cur:
                result = run(cur, version)
        with args.output.open("x", encoding="utf8") as out:
            json.dump(result, out, indent=2)
            out.write("\n")
