"""Probe goal pool saturation on a disposable MySQL instance with real HTTP traffic."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter_ns, sleep, time

from tests.demo_replay import login
from tests.linux_runtime_smoke import request
from tests.mysql_analytics_e2e import run, seed
from tests.mysql_analytics_smoke import MODULE, instance

GOAL = "/api/review/goal"
JAVA = "/internal/review/goal"
READS = {"trend": "/api/stats/trend", "plan": "/api/review/plan", "outlook": "/api/review/outlook"}

# Only match the synthetic writer waiting on the fixture row in this disposable instance.
WAITERS = """
SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.data_lock_waits w
JOIN performance_schema.threads t ON t.THREAD_ID=w.REQUESTING_THREAD_ID
JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID
WHERE t.PROCESSLIST_USER='goal_writer' AND l.OBJECT_SCHEMA=DATABASE()
  AND l.OBJECT_NAME='qa_goal_gate' AND l.LOCK_STATUS='WAITING'
"""


def wait_for(predicate, timeout=2):
    end = monotonic() + timeout
    while monotonic() < end:
        if predicate():
            return
        sleep(.01)
    raise AssertionError("Expected pressure state not observed")


def call(client, method, path, **kwargs):
    start = perf_counter_ns()
    response = client.request(method, path, **kwargs)
    stats = dict(status=response.status_code, ms=round((perf_counter_ns() - start) / 1e6, 3))
    if "retry-after" in response.headers:
        stats["retry_after"] = response.headers["retry-after"]
    return stats, response


def setup(db, owner, reader):
    login(owner)
    thread = login(reader)
    seed(db, thread)
    with db.cursor() as cur:
        cur.execute("SELECT owner_user_id FROM threads WHERE id=%s", (thread,))
        user = cur.fetchone()[0]
        cur.execute("""INSERT INTO learner_review_cards
            (thread_id,question_id,domain,due,lapses,state,stability,difficulty,reps)
            SELECT %s,id,domain,%s,1,2,1,5,6 FROM questions
            WHERE needs_review=0 AND dup_of IS NULL ORDER BY id LIMIT 5""", (thread, int(time()) - 90))
        cur.execute("CREATE TABLE qa_goal_gate (id INT PRIMARY KEY) ENGINE=InnoDB")
        cur.execute("INSERT INTO qa_goal_gate VALUES (1)")
        cur.execute("""CREATE TRIGGER qa_hold_goal AFTER INSERT ON review_goal_revisions
            FOR EACH ROW BEGIN
              DECLARE held INT;
              SELECT id INTO held FROM qa_goal_gate WHERE id=1 FOR SHARE;
            END""")
    saved = dict(thread_id=thread, expectedVersion=0, capacity=10, submissionId="saved")
    request(reader, "POST", GOAL, json=saved)
    ref = {k: request(reader, "GET", path, params={"thread_id": thread}).json()
           for k, path in READS.items()}
    assert ref["plan"] and ref["trend"]["domains"] and ref["outlook"]["goal"]["version"] == 1
    return thread, user, ref


def compare(kind, response, ref):
    if response.status_code != 200:
        return False
    body = response.json()
    if kind == "plan":
        return [q["id"] for q in body] == [q["id"] for q in ref[kind]]
    if kind == "outlook":
        return body == dict(ref[kind], goal=None)
    return body == ref[kind]


def rows(cur, threads):
    cur.execute("SELECT version,capacity,submission_id FROM review_goal_revisions "
                "WHERE thread_id IN %s ORDER BY capacity", (threads,))
    return [[v, n, key.decode("ascii")] for v, n, key in cur.fetchall()]


def exercise(report, db, owner, reader, internal, origin, token, java):
    thread, user, ref = setup(db, owner, reader)
    params = {"thread_id": thread}
    auth = {"X-Analytics-Key": token, "X-Owner-Id": user}
    private = dict(params={"thread": thread}, headers=auth)
    request(owner, "GET", GOAL + "/history", 404, params=params)

    request(internal, "GET", JAVA + "/pool", 403)
    request(internal, "GET", JAVA + "/pool", 403, headers={"X-Analytics-Key": "invalid"})
    request(reader, "GET", GOAL + "/pool", 404)

    def sample():
        response = internal.get(JAVA + "/pool", headers=auth)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        data = response.json()
        assert set(data) == {"limit", "active", "idle", "waitingForConnection", "queued",
                             "rejectedReads", "rejectedWrites"}
        assert all(type(value) is int and value >= 0 for value in data.values())
        return data

    def waiters():
        cur.execute(WAITERS)
        return [row[0] for row in cur.fetchall()]

    with db.cursor() as cur, ThreadPoolExecutor(max_workers=20) as pool:
        for mode in ("release", "timeout", "disconnect"):
            result = report[mode] = {}
            threads = [request(owner, "POST", "/api/threads", 201).json()["id"] for _ in range(2)]
            bodies = [dict(thread_id=t, expectedVersion=0, capacity=i + 5, submissionId=f"hold-{i}")
                      for i, t in enumerate(threads)]
            result["before"] = sample()
            db.begin()
            try:
                cur.execute("SELECT id FROM qa_goal_gate WHERE id=1 FOR UPDATE")
                assert cur.fetchone() == (1,)
                pending = [pool.submit(call, owner, "POST", GOAL, json=b) for b in bodies]
                wait_for(lambda: len(waiters()) == 2)
                result["waiters"] = len(waiters())
                result["during"] = sample()
                assert rows(cur, threads) == []
                if mode == "release":
                    extra = [dict(expectedVersion=1, capacity=15, submissionId=f"extra-{i}")
                             for i in range(10)]
                    overflow = [pool.submit(call, reader, "POST", GOAL, json=dict(b, **params))
                                for b in extra]
                    # At most two further requests fit through the old four-slot proxy.
                    wait_for(lambda batch=overflow: sum(f.done() for f in batch) >= 8)
                    probes = {k: pool.submit(call, reader, "GET", path, params=params)
                              for k, path in READS.items()}
                    probes["history"] = pool.submit(call, reader, "GET", GOAL + "/history",
                                                    params=params)
                    probes["java_history"] = pool.submit(call, internal, "GET", JAVA + "/history",
                                                         **private)
                    probes["java_save"] = pool.submit(call, internal, "POST", JAVA,
                                                      json=extra[0], **private)
                    probes["java_outlook"] = pool.submit(call, internal, "GET",
                                                         "/internal/review/outlook", **private)
                    for name, future in probes.items():
                        info, response = future.result()
                        if name in READS:
                            info["matched"] = compare(name, response, ref)
                        if name == "java_outlook":
                            info["degraded"] = response.is_success and response.json()["goal"] is None
                        result[name] = info
                    result["overflow"] = [f.result()[0] for f in overflow]
                    result["still_waiting"] = len(waiters())
                elif mode == "disconnect":
                    ids = waiters()
                    assert len(ids) == 2
                    for connection in ids:
                        cur.execute("KILL CONNECTION %s", (connection,))
                if mode != "release":
                    for f in pending:
                        f.result(timeout=8)
                    result["initial"] = [f.result()[0] for f in pending]
                    result["waiters_at_reply"] = len(waiters())
                    # Capture lingering server work even if a socket timed out first.
                    try:
                        wait_for(lambda: not waiters(), timeout=6)
                    finally:
                        result["waiters_at_deadline"] = len(waiters())
            finally:
                db.rollback()
            result["initial"] = [f.result()[0] for f in pending]
            result["committed"] = rows(cur, threads)
            print(mode, result["initial"], result.get("trend"), result.get("java_save"))
            for body in bodies:
                expected = dict(version=1, capacity=body["capacity"])
                for _ in range(2):
                    assert request(owner, "POST", GOAL, json=body).json() == expected
                request(owner, "POST", GOAL, 409, json=dict(body, capacity=99))
                request(reader, "POST", GOAL, 404, json=body)
            result["recovered"] = rows(cur, threads)
            result["after"] = sample()
            assert request(reader, "GET", READS["outlook"], params=params).json() == ref["outlook"]
            assert request(reader, "GET", GOAL + "/history", params=params).json()["items"][0]["version"] == 1
            assert java.poll() is None


def verify_results(report):
    expected = [[1, 5, "hold-0"], [1, 6, "hold-1"]]
    for mode in ("release", "timeout", "disconnect"):
        case = report[mode]
        assert case["waiters"] == 2
        assert case["during"]["active"] == case["during"]["limit"] == 2
        assert case["during"]["waitingForConnection"] == 0
        assert case["after"]["active"] == case["after"]["queued"] == 0
        assert case["after"]["waitingForConnection"] == 0
        assert 1 <= case["after"]["idle"] <= 2
        assert case["committed"] == (expected if mode == "release" else [])
        assert case["recovered"] == expected
        if mode != "release":
            assert case["waiters_at_reply"] == case["waiters_at_deadline"] == 0
            assert all(r.get("retry_after") == "1" for r in case["initial"])
        assert [x["status"] for x in case["initial"]] == [200 if mode == "release" else 503] * 2
    pressure = report["release"]
    assert pressure["still_waiting"] == 2
    assert all(pressure[k]["matched"] for k in READS)
    assert pressure["java_outlook"]["degraded"]
    refused = pressure["overflow"] + [pressure[k] for k in ("history", "java_history", "java_save")]
    assert all(x["status"] == 503 and x.get("retry_after") == "1" for x in refused)
    assert pressure["after"]["rejectedReads"] - pressure["before"]["rejectedReads"] == 3
    assert pressure["after"]["rejectedWrites"] - pressure["before"]["rejectedWrites"] == 1
    print("PASS slow inserts, pool pressure, timeout, disconnected writers and durable recovery")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sources = [Path(__file__), MODULE / "target/learning-analytics-1.0.0.jar",
               MODULE.parent / "storage/trends_http.py"]
    report = {"sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in sources}}
    with args.output.open("x", encoding="utf8") as out:
        try:
            with TemporaryDirectory(prefix="cisp-goal-test-") as tmp:
                with instance(Path(tmp)) as (db, env, number, version):
                    report["mysql"] = version
                    run(Path(tmp), db, env, number, check=partial(exercise, report),
                        review=True, with_goals=True)
            verify_results(report)
        finally:
            json.dump(report, out, indent=2)
            out.write("\n")
