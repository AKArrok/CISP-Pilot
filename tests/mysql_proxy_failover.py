"""Drop an actual listener and a committed reply between FastAPI and disposable JVMs."""

import argparse
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

from tests.linux_runtime_smoke import request
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_smoke import MODULE, ROOT, instance
from tests.mysql_goal_resilience import GOAL, JAVA, READS, rows, setup, wait_for
from tests.mysql_rolling_upgrade import DRAIN, READY, traffic_switch


def exercise(report, baseline, primary, backup, db, owner, reader, a, token, process, spawn, connect):
    primary.target = a.base_url.port
    _, b = spawn()
    backup.target = b.base_url.port
    auth = {"X-Analytics-Key": token}
    thread, user, ref = setup(db, owner, reader)
    params = {"thread_id": thread}

    def trend(status=200):
        response = request(reader, "GET", READS["trend"], status, params=params)
        if status == 200:
            assert response.json() == ref["trend"]
        else:
            assert response.headers["Retry-After"] == "1"
            assert response.headers["Cache-Control"] == "no-store"
        return response.status_code

    def history():
        with db.cursor() as cur:
            return sorted(rows(cur, [thread]))

    def sessions(count):
        with db.cursor() as cur:
            cur.execute("SELECT PROCESSLIST_USER,COUNT(*) FROM performance_schema.threads "
                        "WHERE PROCESSLIST_USER IN ('goal_writer','trend_reader') GROUP BY 1")
            actual = dict(cur.fetchall())
            assert actual == {"trend_reader": count, "goal_writer": count}, actual
            return actual

    request(b, "GET", READY, headers=auth)
    report["initial"] = sessions(2)
    address = primary.server_port
    primary.shutdown()
    primary.server_close()
    report["primary_offline"] = trend(503 if baseline else 200)
    response = request(b, "GET", "/internal/trends", headers={**auth, "X-Owner-Id": user},
                       params={"thread": thread, "days": 7})
    assert response.json() == ref["trend"]
    report["standby_direct"] = response.status_code
    if baseline:
        assert not backup.calls
        print("BASELINE offline proxy 503, healthy JVM 200")
        return

    assert backup.calls[:2] == [("GET", READY), ("GET", "/internal/trends")]
    v2 = dict(**params, submissionId="standby", expectedVersion=1, capacity=12)
    assert request(reader, "POST", GOAL, json=v2).json() == dict(version=2, capacity=12)
    before = len(backup.calls)
    request(owner, "GET", READS["trend"], 404, params=params)
    assert len(backup.calls) == before
    report["backup_save"] = history()
    assert report["backup_save"] == [[1, 10, "saved"], [2, 12, "standby"]]

    with traffic_switch(address) as restored:
        restored.target = a.base_url.port

        def recovered():
            sleep(0.1)
            trend()
            return ("GET", "/internal/trends") in restored.calls

        wait_for(recovered, timeout=8)
        assert restored.calls[:2] == [("GET", READY), ("GET", "/internal/trends")]
        restored.lose_receipt = True
        v3 = dict(**params, submissionId="lost", expectedVersion=2, capacity=14)
        sent = backup.calls.count(("POST", JAVA))
        lost = request(reader, "POST", GOAL, 503, json=v3)
        assert lost.headers["Retry-After"] == "1"
        assert restored.lost_status == 200 and restored.calls.count(("POST", JAVA)) == 1
        assert backup.calls.count(("POST", JAVA)) == sent
        expected = report["backup_save"] + [[3, 14, "lost"]]
        assert history() == expected
        replay = request(reader, "POST", GOAL, json=v3)
        assert replay.json() == dict(version=3, capacity=14)
        assert backup.calls.count(("POST", JAVA)) == sent + 1
        request(reader, "POST", GOAL, 409, json=dict(v3, submissionId="different"))
        report["lost_reply"] = dict(upstream=restored.lost_status, public=lost.status_code,
                                    auto_replays=0, replay=replay.json(), stale=409)
        restored.lose_receipt = False
        request(a, "POST", DRAIN, headers=auth)
        restored.calls.clear()

        def rejected():
            sleep(0.1)
            trend()
            return bool(restored.calls)

        wait_for(rejected, timeout=8)
        assert restored.calls == [("GET", READY)]
        report["drained_primary"] = "probe only"
        request(b, "POST", DRAIN, headers=auth)
        report["both_drained"] = trend(503)
        _, c = spawn()
        request(c, "GET", READY, headers=auth)
        report["overlap"] = sessions(3)
        # A SELECT-only probe cannot detect the loss of one INSERT column grant.
        with db.cursor() as cur:
            cur.execute("REVOKE INSERT (capacity) ON analytics_demo.review_goal_revisions "
                        "FROM 'goal_writer'@'127.0.0.1'")
            try:
                denied = c.get(READY, headers=auth)
                save = c.post(JAVA, params={"thread": thread}, headers={**auth, "X-Owner-Id": user},
                              json=dict(submissionId="denied", expectedVersion=3, capacity=16))
                report["missing_insert_grant"] = dict(ready=denied.status_code, save=save.status_code)
                assert history() == expected
                assert denied.status_code == save.status_code == 503, report["missing_insert_grant"]
                restored.target = c.base_url.port
                restored.calls.clear()

                def blocked():
                    sleep(0.1)
                    trend(503)
                    return bool(restored.calls)

                wait_for(blocked, timeout=8)
                assert restored.calls == [("GET", READY)]
                report["missing_insert_grant"].update(public=503, forwarded_business=0)
            finally:
                cur.execute("GRANT INSERT (capacity) ON analytics_demo.review_goal_revisions "
                            "TO 'goal_writer'@'127.0.0.1'")
        restored.calls.clear()

        def back():
            sleep(0.1)
            response = reader.get(READS["trend"], params=params)
            if response.status_code == 503:
                return False
            assert response.status_code == 200 and response.json() == ref["trend"]
            return True

        wait_for(back, timeout=8)
        assert restored.calls[-2:] == [("GET", READY), ("GET", "/internal/trends")]
        v4 = dict(**params, submissionId="returned", expectedVersion=3, capacity=16)
        assert request(reader, "POST", GOAL, json=v4).json() == dict(version=4, capacity=16)
        report["final"] = history()
        assert report["final"] == expected + [[4, 16, "returned"]]
        print("PASS proxy outage, lost receipt, explicit replay, drain and automatic recovery")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    files = [Path(__file__), MODULE / "target/learning-analytics-1.0.0.jar",
             ROOT / "config.py", ROOT / "storage/trends_http.py", ROOT / "storage/analytics_failover.py",
             ROOT / "tests/mysql_analytics_e2e.py", ROOT / "tests/mysql_rolling_upgrade.py"]
    report = {"baseline": args.baseline, "sha256": {
        p.name: sha256(p.read_bytes()).hexdigest() for p in files if p.exists()}}
    with args.output.open("x", encoding="utf8") as out:
        try:
            with (TemporaryDirectory(prefix="cisp-proxy-") as tmp,
                  instance(Path(tmp)) as (db, env, port, version),
                  traffic_switch() as primary, traffic_switch() as backup):
                report["mysql"] = version
                run(Path(tmp), db, env, port, check=partial(exercise, report, args.baseline, primary, backup),
                    review=True, with_goals=True, rollout_port=primary.server_port,
                    standby_port=backup.server_port)
            report["passed"] = True
        finally:
            json.dump(report, out, indent=2)
            out.write("\n")
