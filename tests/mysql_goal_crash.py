"""Crash a disposable mysqld during an uncommitted goal write. Never use a configured DB."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import httpx

from tests.linux_runtime_smoke import request
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_smoke import MODULE, ROOT, recovery_instance
from tests.mysql_goal_resilience import GOAL, JAVA, READS, WAITERS, call, rows, setup, wait_for


def probe(client, method, path, **kwargs):
    try:
        stats, response = call(client, method, path, **kwargs)
    except httpx.TransportError as exc:
        return {"error": type(exc).__name__}
    stats["no_store"] = "no-store" in response.headers.get("cache-control", "")
    stats["redacted"] = all(word not in response.text.lower() for word in (
        "sql", "jdbc", "traceback", "exception", "127.0.0.1", "password", "goal_writer",
    ))
    return stats


def exercise(report, outage, db, owner, reader, internal, origin, token, java):
    thread, user, ref = setup(db, owner, reader)
    params = {"thread_id": thread}
    headers = {"X-Analytics-Key": token, "X-Owner-Id": user}
    private = dict(params={"thread": thread}, headers=headers)
    before = dict(expectedVersion=0, capacity=10, submissionId="saved")
    next_goal = dict(expectedVersion=1, capacity=15, submissionId="inflight")
    original = dict(next_goal, **params)

    def status():
        return request(internal, "GET", JAVA + "/pool", headers=headers).json()

    def has_waiter():
        with db.cursor() as cur:
            cur.execute(WAITERS)
            return len(cur.fetchall()) == 1

    with db.cursor() as cur:
        cur.execute("SELECT @@innodb_flush_log_at_trx_commit")
        assert cur.fetchone() == (1,)
        report["before"] = rows(cur, [thread])
    with ThreadPoolExecutor(max_workers=12) as pool:
        db.begin()
        with db.cursor() as cur:
            cur.execute("SELECT id FROM qa_goal_gate WHERE id=1 FOR UPDATE")
            assert cur.fetchone() == (1,)
        pending = pool.submit(probe, reader, "POST", GOAL, json=original)
        wait_for(has_waiter)
        report["inflight"] = status()
        assert has_waiter()
        with outage():
            report["interrupted"] = pending.result(timeout=10)
            report["live"] = request(reader, "GET", "/api/health").status_code
            report["ready"] = request(reader, "GET", "/api/ready", 503).status_code
            probes = {kind: pool.submit(probe, reader, "GET", path, params=params)
                      for kind, path in {**READS, "history": GOAL + "/history"}.items()}
            probes["save"] = pool.submit(probe, reader, "POST", GOAL, json=original)
            probes["java_save"] = pool.submit(probe, internal, "POST", JAVA, json=next_goal, **private)
            probes["java_history"] = pool.submit(probe, internal, "GET", JAVA + "/history", **private)
            probes["java_trend"] = pool.submit(
                probe, internal, "GET", "/internal/trends",
                params={"thread": thread, "days": 7}, headers=headers)
            report["offline"] = {k: f.result() for k, f in probes.items()}
            print("During outage", {k: v.get("status") for k, v in report["offline"].items()})
            report["offline_pool"] = status()
            restart = perf_counter_ns()

    def elapsed():
        return round((perf_counter_ns() - restart) / 1e6, 3)

    report["mysql_ms"] = elapsed()
    with db.cursor() as cur:
        report["restored"] = rows(cur, [thread])
    assert report["restored"] == report["before"] == [[1, 10, "saved"]]
    report["read_probes"] = []

    def online():
        ready = reader.get("/api/ready")
        checks = {"ready": ready.status_code}
        report["read_probes"].append(checks)
        if ready.status_code != 200:
            return False
        for name in ("trend", "outlook"):
            response = reader.get(READS[name], params=params)
            checks[name] = response.status_code
            if response.status_code == 503:
                return False
            assert response.status_code == 200
            if name == "outlook" and response.json()["goal"] is None:
                return False
            assert response.json() == ref[name]
        return True

    wait_for(online, timeout=20)
    report["readable_ms"] = elapsed()
    assert report["readable_ms"] <= 20000
    assert java.poll() is None
    history = request(reader, "GET", GOAL + "/history", params=params).json()
    assert [r["version"] for r in history["items"]] == [1]
    for payload in (before, next_goal, before, next_goal):
        receipt = request(reader, "POST", GOAL, json=dict(payload, **params)).json()
        assert receipt == {"version": payload["expectedVersion"] + 1, "capacity": payload["capacity"]}
    request(reader, "POST", GOAL, 409, json=dict(original, capacity=99))
    request(owner, "POST", GOAL, 404, json=original)
    with db.cursor() as cur:
        report["final"] = rows(cur, [thread])
    assert report["final"] == [[1, 10, "saved"], [2, 15, "inflight"]]
    report["after"] = status()
    print("After restart", report["restored"], report["final"], report["readable_ms"])
    assert report["inflight"]["active"] == 1
    assert report["after"]["active"] == report["after"]["queued"] == 0
    assert report["interrupted"]["status"] == 503
    for key, item in report["offline"].items():
        assert item.get("status") == 503 and item["redacted"] and item["no_store"], (key, item)
    print("PASS crash recovery, uncommitted rollback, prior receipt, pool reconnection and replay")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sources = [Path(__file__), MODULE / "target/learning-analytics-1.0.0.jar",
               ROOT / "server.py", ROOT / "tests/mysql_analytics_smoke.py",
               ROOT / "tests/mysql_goal_resilience.py"]
    report = {"sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in sources}}
    with args.output.open("x", encoding="utf8") as out:
        try:
            with TemporaryDirectory(prefix="cisp-mysql-recovery-") as tmp:
                with recovery_instance(Path(tmp)) as (db, env, port, version, outage):
                    report["mysql"] = version
                    run(Path(tmp), db, env, port, check=partial(exercise, report, outage),
                        review=True, with_goals=True)
        finally:
            json.dump(report, out, indent=2)
            out.write("\n")
