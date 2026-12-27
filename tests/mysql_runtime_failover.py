"""Exercise post-admission database failures on two JVMs and a disposable MySQL."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx

from storage.analytics_failover import Failover
from tests.linux_runtime_smoke import request
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_smoke import MODULE, ROOT, recovery_instance
from tests.mysql_goal_resilience import GOAL, JAVA, READS, WAITERS, rows, setup, wait_for
from tests.mysql_rolling_upgrade import READY, traffic_switch

PROBE = ("GET", READY)
SAVE = ("POST", JAVA)
TREND = ("GET", "/internal/trends")


def exercise(report, primary, backup, outage, db, owner, reader, a, token, process, spawn, connect):
    primary.target = a.base_url.port
    password = secrets.token_hex(24)
    with db.cursor() as cur:
        cur.execute("ALTER USER 'goal_writer'@'127.0.0.1' WITH MAX_USER_CONNECTIONS 1")
        cur.execute("CREATE USER 'peer_writer'@'127.0.0.1' IDENTIFIED BY %s WITH MAX_USER_CONNECTIONS 1",
                    (password,))
        cur.execute("GRANT SELECT (id,owner_user_id) ON analytics_demo.threads "
                    "TO 'peer_writer'@'127.0.0.1'")
        cur.execute("GRANT SELECT (thread_id,version,submission_id,capacity,created_at), "
                    "INSERT (thread_id,version,submission_id,capacity) "
                    "ON analytics_demo.review_goal_revisions TO 'peer_writer'@'127.0.0.1'")
    _, b = spawn(writer=("peer_writer", password))
    backup.target = b.base_url.port
    auth = {"X-Analytics-Key": token}
    thread, user, ref = setup(db, owner, reader)
    params = {"thread_id": thread}
    headers = {**auth, "X-Owner-Id": user}
    request(b, "GET", READY, headers=auth)

    def sessions():
        with db.cursor() as cur:
            cur.execute("SELECT PROCESSLIST_USER,COUNT(*) FROM performance_schema.threads "
                        "WHERE PROCESSLIST_USER IN ('trend_reader','goal_writer','peer_writer') GROUP BY 1")
            counts = dict(cur.fetchall())
            assert counts == {"trend_reader": 2, "goal_writer": 1, "peer_writer": 1}, counts
            return counts

    def history():
        with db.cursor() as cur:
            return sorted(rows(cur, [thread]))

    def trend():
        assert request(reader, "GET", READS["trend"], params=params).json() == ref["trend"]

    def change(account, grant):
        assert account in ("goal_writer", "peer_writer")
        action, direction = ("GRANT", "TO") if grant else ("REVOKE", "FROM")
        with db.cursor() as cur:
            cur.execute(f"{action} INSERT (capacity) ON analytics_demo.review_goal_revisions "
                        f"{direction} '{account}'@'127.0.0.1'")

    def reset():
        primary.calls.clear()
        backup.calls.clear()

    def save(body):
        result = reader.post(GOAL, json=dict(body, **params))
        assert "X-Analytics-Dependency" not in result.headers
        if result.status_code == 503:
            assert result.headers["Retry-After"] == "1" and "no-store" in result.headers["Cache-Control"]
        if result.status_code == 200:
            assert result.json() == dict(version=body["expectedVersion"] + 1, capacity=body["capacity"])
        return result.status_code

    report["initial"] = sessions()
    assert primary.calls[0] == PROBE and not backup.calls
    reset()
    with db.cursor() as cur, ThreadPoolExecutor(max_workers=1) as pool:
        def blocked():
            cur.execute(WAITERS)
            return len(cur.fetchall()) == 1

        db.begin()
        try:
            cur.execute("SELECT id FROM qa_goal_gate WHERE id=1 FOR UPDATE")
            pending = pool.submit(a.post, JAVA, headers=headers, params={"thread": thread},
                                  json=dict(expectedVersion=1, capacity=11, submissionId="held"))
            wait_for(blocked)
            busy = [reader.get(GOAL + "/history", params=params).status_code for _ in range(2)]
        finally:
            db.rollback()
        assert pending.result().status_code == 200
    request(reader, "GET", GOAL + "/history", params=params)
    report["busy"] = dict(status=busy, a=primary.calls.copy(), b=backup.calls.copy())
    assert busy == [503, 503] and primary.calls == [("GET", JAVA + "/history")] * 3 and not backup.calls
    before = [[1, 10, "saved"], [2, 11, "held"]]
    assert history() == before

    reset()
    body = dict(expectedVersion=2, capacity=12, submissionId="single")
    change("goal_writer", False)
    try:
        assert request(a, "GET", READY, 503, headers=auth).status_code == 503
        request(b, "GET", READY, headers=auth)
        first = save(body)
        trend()
        second = save(body)
        assert history() == before
        third = save(body)
        report["single"] = dict(status=[first, second, third], a=primary.calls.copy(),
                                b=backup.calls.copy(), rows=history(), connections=sessions())
        assert [first, second, third] == [503, 503, 200], report["single"]
        assert primary.calls == [SAVE, TREND, SAVE, PROBE] and backup.calls == [PROBE, SAVE]
    finally:
        change("goal_writer", True)
    before.append([3, 12, "single"])
    assert history() == before
    reset()
    sleep(2.1)
    assert save(body) == 200 and primary.calls == [PROBE, SAVE] and not backup.calls
    assert save(dict(body, submissionId="stale")) == 409 and history() == before
    report["failback"] = dict(replay=200, stale=409, rows=history())

    reset()
    body = dict(expectedVersion=3, capacity=13, submissionId="shared")
    change("goal_writer", False)
    change("peer_writer", False)
    try:
        statuses = [save(body) for _ in range(8)]
        report["shared"] = dict(status=statuses, a=primary.calls.copy(), b=backup.calls.copy(),
                                connections=sessions(), rows=history())
        assert statuses == [503] * 8 and history() == before
        assert primary.calls == [SAVE, SAVE, PROBE] and backup.calls == [PROBE]
    finally:
        change("goal_writer", True)
        change("peer_writer", True)
    sleep(2.1)
    assert save(body) == save(body) == 200
    before.append([4, 13, "shared"])
    assert history() == before

    # The public session store itself uses MySQL. Isolate routing during a real process outage.
    with httpx.Client(trust_env=False) as client:
        route = Failover(client, primary.server_port, backup.server_port, token, True)

        def read():
            req = httpx.Request("GET", f"http://127.0.0.1:{primary.server_port}/internal/trends",
                                headers=headers, params={"thread": thread, "days": 7})
            try:
                response = route.send(req)
            except httpx.TransportError:
                return "unavailable"
            if response.status_code == 200:
                assert response.json() == ref["trend"]
            return response.status_code

        assert read() == 200
        reset()
        with outage():
            results = [read() for _ in range(6)]
            report["outage"] = dict(status=results, a=primary.calls.copy(), b=backup.calls.copy())
            assert results == [503, 503] + ["unavailable"] * 4
            assert primary.calls == [TREND, TREND, PROBE] and backup.calls == [PROBE]

        started = monotonic()
        attempts = report["recovery"] = []

        def recovered():
            routed = read()
            checks = [node.get(READY, headers=auth).status_code for node in (a, b)]
            elapsed = round((monotonic() - started) * 1000)
            attempts.append(dict(ms=elapsed, routed=routed, ready=checks))
            assert all(code in (200, 503) for code in checks)
            if routed == 200 and checks == [200, 200]:
                return True
            sleep(2)
            return False

        wait_for(recovered, timeout=20)
        assert attempts[-1]["ms"] <= 20000
    trend()
    receipt = request(b, "POST", JAVA, headers=headers, params={"thread": thread}, json=body)
    assert receipt.json() == dict(version=4, capacity=13)
    assert save(body) == 200 and history() == before
    report["restored"] = dict(rows=history(), connections=sessions(), trend=200, replay=200,
                              peer_receipt=receipt.json())
    print("PASS post-admission pool pressure, isolated grant loss, shared denial and MySQL restart")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    files = [Path(__file__), MODULE / "target/learning-analytics-1.0.0.jar",
             ROOT / "storage/analytics_failover.py", ROOT / "tests/mysql_analytics_e2e.py",
             ROOT / "tests/mysql_rolling_upgrade.py", ROOT / "tests/mysql_goal_resilience.py"]
    report = {"passed": False, "sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in files}}
    with args.output.open("x", encoding="utf8") as out:
        try:
            with (TemporaryDirectory(prefix="cisp-runtime-") as tmp,
                  recovery_instance(Path(tmp)) as (db, env, port, version, outage),
                  traffic_switch() as primary, traffic_switch() as backup):
                report["mysql"] = version
                run(Path(tmp), db, env, port, check=partial(exercise, report, primary, backup, outage),
                    review=True, with_goals=True, rollout_port=primary.server_port,
                    standby_port=backup.server_port)
            report["passed"] = True
        finally:
            json.dump(report, out, indent=2)
            out.write("\n")
