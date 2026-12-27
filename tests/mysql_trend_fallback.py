"""Test optional trend availability and simultaneous JVM probes with a fresh MySQL only."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from hashlib import sha256
import json
import multiprocessing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

import httpx
import pymysql

from storage.analytics_failover import Failover
from tests.linux_runtime_smoke import request
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_smoke import MODULE, ROOT, instance
from tests.mysql_goal_resilience import GOAL, JAVA, READS, rows, setup, wait_for
from tests.mysql_rolling_upgrade import READY, traffic_switch

WORKERS = 3
PROBE = ("GET", READY)
TREND = ("GET", "/internal/trends")
SAVE = ("POST", JAVA)
POOL = ("GET", JAVA + "/pool")


def worker(pipe, primary, standby, token, thread, user):
    # Separate interpreters and separate httpx pools, with no coordination in production code.
    with pipe, httpx.Client(trust_env=False) as client:
        route = Failover(client, primary, standby, token, True)
        base = f"http://127.0.0.1:{primary}"
        auth = {"X-Analytics-Key": token}
        pipe.send("started")
        assert pipe.recv() == "deny"
        rejected = 0
        for _ in range(4):
            try:
                route.send(httpx.Request("GET", base + JAVA + "/history", params={"thread": thread},
                                         headers={**auth, "X-Owner-Id": user}))
            except httpx.TransportError:
                rejected += 1
        pipe.send(rejected)
        assert pipe.recv() == "recover"
        # The pool metrics endpoint needs admission but executes no trend SQL.
        try:
            return route.send(httpx.Request("GET", base + POOL[1], headers=auth)).status_code
        except httpx.TransportError:
            return "unavailable"


def simultaneous(report, db, primary, backup, token, thread, user, restore, nodes):
    def selects():
        with db.cursor() as cur:
            cur.execute("SELECT COUNT_STAR FROM performance_schema.events_statements_summary_by_user_by_event_name "
                        "WHERE USER='trend_reader' AND EVENT_NAME='statement/sql/select'")
            count, = cur.fetchone()
            assert count > 0
            return count

    def reset():
        primary.calls.clear()
        backup.calls.clear()

    ctx = multiprocessing.get_context("spawn")
    pipes = [ctx.Pipe() for _ in range(WORKERS)]
    parents = [p for p, _ in pipes]
    with ProcessPoolExecutor(max_workers=WORKERS, mp_context=ctx) as pool:
        tasks = [pool.submit(worker, child, primary.server_port, backup.server_port, token, thread, user)
                 for _, child in pipes]
        try:
            for pipe in parents:
                assert pipe.poll(30) and pipe.recv() == "started"
            reset()
            start = selects()
            for pipe in parents:
                pipe.send("deny")
            rejected = []
            for pipe in parents:
                assert pipe.poll(10)
                rejected.append(pipe.recv())
            report["workers_denied"] = dict(blocked=rejected, a=primary.calls.copy(), b=backup.calls.copy(),
                                            trend_selects=selects() - start)
            assert rejected == [4] * WORKERS
            assert primary.calls == backup.calls == [PROBE] * WORKERS

            restore()
            sleep(2.1)
            auth = {"X-Analytics-Key": token}
            report["precheck"] = [node.get(READY, headers=auth).status_code for node in nodes]
            reset()
            start = selects()
            with db.cursor() as cur:
                cur.execute("LOCK TABLES analytics_demo.learner_attempts WRITE")
                try:
                    for pipe in parents:
                        pipe.send("recover")
                    wait_for(lambda: primary.calls.count(PROBE) == WORKERS, timeout=1)
                    sleep(.2)
                finally:
                    cur.execute("UNLOCK TABLES")
            statuses = [task.result(timeout=10) for task in tasks]
            report["workers_restored"] = dict(status=statuses, a=primary.calls.copy(), b=backup.calls.copy(),
                                              trend_selects=selects() - start)
            with db.cursor() as cur:
                cur.execute("SELECT USER, ERROR_NUMBER, SUM_ERROR_RAISED FROM "
                            "performance_schema.events_errors_summary_by_user_by_error "
                            "WHERE USER IN ('trend_reader','goal_writer') AND SUM_ERROR_RAISED>0")
                report["sql_errors"] = cur.fetchall()
            assert report["precheck"] == [200, 200]
            assert statuses == [200] * WORKERS and not backup.calls
            assert primary.calls == [PROBE] * WORKERS + [POOL] * WORKERS
        finally:
            for parent, child in pipes:
                parent.close()
                child.close()


def exercise(report, primary, backup, db, owner, reader, a, token, process, spawn, connect):
    primary.target = a.base_url.port
    _, b = spawn()
    backup.target = b.base_url.port
    thread, user, ref = setup(db, owner, reader)
    auth = {"X-Analytics-Key": token}
    params = {"thread_id": thread}
    body = dict(**params, expectedVersion=1, capacity=12, submissionId="recover")
    request(b, "GET", READY, headers=auth)

    def sessions():
        with db.cursor() as cur:
            cur.execute("SELECT PROCESSLIST_USER, COUNT(*) FROM performance_schema.threads "
                        "WHERE PROCESSLIST_USER IN ('trend_reader','goal_writer') GROUP BY 1")
            counts = dict(cur.fetchall())
            assert counts == {"trend_reader": 2, "goal_writer": 2}, counts
            return counts

    def history():
        with db.cursor() as cur:
            return rows(cur, [thread])

    def restore():
        with db.cursor() as cur:
            cur.execute("GRANT INSERT (capacity) ON analytics_demo.review_goal_revisions "
                        "TO 'goal_writer'@'127.0.0.1'")

    def trend():
        result = reader.get(READS["trend"], params=params)
        assert "X-Analytics-Trends" not in result.headers
        if result.status_code == 200:
            assert result.json() == ref["trend"] and "no-store" in result.headers["cache-control"]
        return result.status_code

    report["initial"] = sessions()
    primary.calls.clear()
    backup.calls.clear()
    with db.cursor() as cur:
        cur.execute("REVOKE INSERT (capacity) ON analytics_demo.review_goal_revisions "
                    "FROM 'goal_writer'@'127.0.0.1'")
        try:
            checks = [request(node, "GET", READY, 503, headers=auth) for node in (a, b)]
            saves = [request(reader, "POST", GOAL, 503, json=body).status_code for _ in range(4)]
            trends = [trend() for _ in range(3)]
            request(owner, "GET", READS["trend"], 404, params=params)
            blocked = [request(reader, "GET", path, 503, params=params).status_code
                       for path in (GOAL + "/history", READS["plan"], READS["outlook"])]
            report["fallback"] = dict(saves=saves, trends=trends, blocked=blocked, other_user=404,
                                      signals=[r.headers.get("X-Analytics-Trends") for r in checks],
                                      a=primary.calls.copy(), b=backup.calls.copy(), rows=history())
            assert history() == [[1, 10, "saved"]]
            assert primary.calls.count(SAVE) == 2 and backup.calls == [PROBE]
            primary.calls.clear()
            backup.calls.clear()
            cur.execute("REVOKE SELECT (domain) ON analytics_demo.learner_attempts "
                        "FROM 'trend_reader'@'127.0.0.1'")
            try:
                sleep(2.1)
                assert trend() == 503
                assert primary.calls == backup.calls == [PROBE]
                report["read_denied"] = dict(status=503, forwarded=0)
            finally:
                cur.execute("GRANT SELECT (domain) ON analytics_demo.learner_attempts "
                            "TO 'trend_reader'@'127.0.0.1'")
            cur.execute("SELECT COLUMN_NAME FROM information_schema.COLUMN_PRIVILEGES "
                        "WHERE GRANTEE LIKE '%trend_reader%' AND TABLE_SCHEMA='analytics_demo' "
                        "AND TABLE_NAME='learner_attempts' AND PRIVILEGE_TYPE='SELECT' ORDER BY 1")
            report["columns"] = [item[0] for item in cur.fetchall()]

            def verify_reader():
                with connect("trend_reader") as fresh, fresh.cursor() as check:
                    check.execute("SELECT thread_id,domain,correct,attribution_status,profile_applied,answered_at "
                                  "FROM learner_attempts LIMIT 0")

            try:
                verify_reader()
            except pymysql.OperationalError as exc:
                if exc.args[0] != 1143 or "domain" not in report["columns"]:
                    raise
                # Only in this disposable instance, after checking the restored column grant.
                report["reader_reload"] = 1143
                cur.execute("FLUSH PRIVILEGES")
                verify_reader()
            report["reader_verified"] = True
            simultaneous(report, db, primary, backup, token, thread, user, restore, (a, b))
        finally:
            restore()

    assert trend() == 200
    for _ in range(2):
        assert request(reader, "POST", GOAL, json=body).json() == dict(version=2, capacity=12)
    request(reader, "POST", GOAL, 409, json=dict(body, submissionId="other"))
    report["final"] = dict(rows=history(), connections=sessions(), replay=200, stale=409)
    assert history() == [[1, 10, "saved"], [2, 12, "recover"]]
    assert trends == [200] * 3, report["fallback"]
    assert report["fallback"]["a"] == [SAVE, SAVE, PROBE] + [TREND] * 3
    assert report["workers_restored"]["trend_selects"] == 1, report["workers_restored"]
    print("PASS trend-only fallback, read denial, replay and three workers sharing one JVM probe")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    files = [Path(__file__), MODULE / "target/learning-analytics-1.0.0.jar",
             ROOT / "storage/analytics_failover.py", ROOT / "storage/trends_http.py", ROOT / "config.py",
             ROOT / "tests/mysql_analytics_e2e.py", ROOT / "tests/mysql_rolling_upgrade.py",
             ROOT / "tests/mysql_goal_resilience.py"]
    report = {"passed": False, "sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in files}}
    with args.output.open("x", encoding="utf8") as out:
        try:
            with (TemporaryDirectory(prefix="cisp-trend-") as tmp,
                  instance(Path(tmp)) as (db, env, port, version),
                  traffic_switch() as primary, traffic_switch() as backup):
                report["mysql"] = version
                run(Path(tmp), db, env, port, check=partial(exercise, report, primary, backup),
                    review=True, with_goals=True, rollout_port=primary.server_port,
                    standby_port=backup.server_port, trend_fallback=True)
            report["passed"] = True
        finally:
            json.dump(report, out, indent=2)
            out.write("\n")
