"""Exercise two independent Spring processes under one disposable MySQL account limit."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.demo_replay import login
from tests.linux_runtime_smoke import request
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_smoke import MODULE, instance
from tests.mysql_goal_resilience import JAVA, WAITERS, call, wait_for


def exercise(report, db, owner, other, clients, origin, token, java):
    threads = [login(owner), login(other)]
    # Two extra threads on A force the unbudgeted pool to reach its maximum.
    warm = [request(owner, "POST", "/api/threads", 201).json()["id"] for _ in range(2)]
    with db.cursor() as cur:
        def user(thread):
            cur.execute("SELECT owner_user_id FROM threads WHERE id=%s", (thread,))
            return cur.fetchone()[0]

        users = [user(t) for t in threads]
        cur.execute("CREATE TABLE qa_goal_gate (id INT PRIMARY KEY) ENGINE=InnoDB")
        cur.execute("INSERT INTO qa_goal_gate VALUES (1)")
        cur.execute("""CREATE TRIGGER hold_hot AFTER INSERT ON review_goal_revisions
            FOR EACH ROW BEGIN
              DECLARE held INT;
              IF NEW.submission_id LIKE 'hot-%' THEN
                SELECT id INTO held FROM qa_goal_gate WHERE id=1 FOR SHARE;
              END IF;
            END""")
        cur.execute("SELECT max_user_connections FROM mysql.user "
                    "WHERE user='goal_writer' AND host='127.0.0.1'")
        report["account_limit"] = cur.fetchone()[0]
        assert report["account_limit"] == 2

    def post(node, account, thread, version, key):
        return call(clients[node], "POST", JAVA, params={"thread": thread},
                    headers={"X-Owner-Id": users[account], "X-Analytics-Key": token},
                    json=dict(expectedVersion=version, capacity=10 + account, submissionId=key))

    def state():
        return [request(client, "GET", JAVA + "/pool",
                        headers={"X-Analytics-Key": token}).json() for client in clients]

    def sessions():
        with db.cursor() as cur:
            cur.execute("SELECT PROCESSLIST_USER,COUNT(*) FROM performance_schema.threads "
                        "WHERE PROCESSLIST_USER IN ('goal_writer','trend_reader') GROUP BY 1")
            return dict(cur.fetchall())

    def waiting():
        with db.cursor() as cur:
            cur.execute(WAITERS)
            return len(cur.fetchall())

    def lock():
        db.begin()
        with db.cursor() as cur:
            cur.execute("SELECT id FROM qa_goal_gate WHERE id=1 FOR UPDATE")
            assert cur.fetchone() == (1,)

    with ThreadPoolExecutor(max_workers=4) as pool:
        limit = state()[0]["limit"]
        lock()
        try:
            priming = [pool.submit(post, 0, 0, t, 0, "hot-warm") for t in warm]
            wait_for(lambda: waiting() == limit)
        finally:
            db.rollback()
        assert [f.result()[0]["status"] for f in priming] == [200, 200]
        report["primed"] = state()
        report["sessions"] = sessions()
        cold, reply = post(1, 1, threads[1], 0, "peer")
        report["peer"] = cold
        trend, _ = call(clients[1], "GET", "/internal/trends",
                        headers={"X-Owner-Id": users[1], "X-Analytics-Key": token},
                        params={"thread": threads[1], "days": 7})
        report["trend"] = trend
        print("After priming A", report["sessions"], "B save", cold, "B trend", trend)
        assert cold["status"] == trend["status"] == 200
        assert reply.json() == dict(version=1, capacity=11)
        assert [s["limit"] for s in state()] == [1, 1]

        expected = [[], ["peer"]]
        for index in range(24):
            hot = index % 2
            peer = 1 - hot
            keys = [f"hot-{index}" if i == hot else f"ordinary-{index}" for i in range(2)]
            args = [(i, threads[i], len(expected[i]), keys[i]) for i in range(2)]
            sample = {"hot": hot}
            report["rounds"].append(sample)
            lock()
            try:
                first = pool.submit(post, hot, *args[hot])
                wait_for(lambda: waiting() == 1)
                overflow = pool.submit(post, hot, *args[hot])
                info, receipt = post(peer, *args[peer])
                sample["ordinary"] = info
                sample["excess"] = overflow.result()[0]
                sample["sessions"] = sessions()
                assert info["status"] == 200 and waiting() == 1
                assert sample["excess"]["status"] == 503
                assert sample["sessions"]["goal_writer"] == 2
                assert sample["sessions"]["trend_reader"] <= 4
            finally:
                db.rollback()
            sample["held"], original = first.result()
            assert sample["held"]["status"] == 200
            for i, response in ((hot, original), (peer, receipt)):
                expected[i].append(keys[i])
                assert response.json() == dict(version=len(expected[i]), capacity=10 + i)
                replay, result = post(1 - i, *args[i])
                assert replay["status"] == 200 and result.json() == response.json()
                conflict, _ = post(1 - i, *args[i][:-1], f"stale-{index}")
                assert conflict["status"] == 409
            assert all(s["active"] == s["queued"] == s["waitingForConnection"] == 0
                       for s in state())

    with db.cursor() as cur:
        for i, thread in enumerate(threads):
            cur.execute("SELECT version,capacity,submission_id FROM review_goal_revisions "
                        "WHERE thread_id=%s ORDER BY version", (thread,))
            assert [(v, n, key.decode("ascii")) for v, n, key in cur.fetchall()] == [
                (v, 10 + i, key) for v, key in enumerate(expected[i], 1)
            ]
    report["final"] = state()
    assert [s["rejectedWrites"] for s in report["final"]] == [12, 12]
    print("PASS 24 alternating hot rounds, 48 cross-replays, 48 conflicts and two shared slots")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sources = [Path(__file__), MODULE / "target/learning-analytics-1.0.0.jar"]
    report = {"rounds": [], "sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in sources}}
    with args.output.open("x", encoding="utf8") as out:
        try:
            with TemporaryDirectory(prefix="cisp-replicas-") as tmp:
                with instance(Path(tmp)) as (db, env, number, version):
                    report["mysql"] = version
                    run(Path(tmp), db, env, number, check=partial(exercise, report),
                        review=True, with_goals=True, shared_limit=True)
        finally:
            json.dump(report, out, indent=2)
            out.write("\n")
