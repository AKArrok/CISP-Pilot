"""Repeat the same three browser reads with zero, one and two slow goal transactions."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory
from threading import Barrier

from tests.linux_runtime_smoke import request
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_smoke import MODULE, ROOT, instance
from tests.mysql_goal_resilience import GOAL, JAVA, READS, WAITERS, call, setup, wait_for

SEED = 20261224


def measure(report, db, owner, reader, internal, origin, token, java):
    thread, _, ref = setup(db, owner, reader)
    targets = [request(owner, "POST", "/api/threads", 201).json()["id"] for _ in range(2)]
    versions = [0, 0]
    history = [[], []]
    order = [0, 1, 2] * 20
    Random(SEED).shuffle(order)

    def snapshot():
        return request(internal, "GET", JAVA + "/pool", headers={"X-Analytics-Key": token}).json()

    def read_together(gate, path):
        gate.wait(timeout=5)
        return call(reader, "GET", path, params={"thread_id": thread})

    def waiting():
        cur.execute(WAITERS)
        return len(cur.fetchall())

    def batch(pool, held, sample):
        db.begin()
        try:
            cur.execute("SELECT id FROM qa_goal_gate WHERE id=1 FOR UPDATE")
            assert cur.fetchone() == (1,)
            tasks = []
            for i in range(held):
                revision = versions[i] + 1
                body = dict(thread_id=targets[i], capacity=10 + i, expectedVersion=versions[i],
                            submissionId=f"v-{revision}")
                tasks.append(pool.submit(call, owner, "POST", GOAL, json=body))
            wait_for(lambda: waiting() == held)
            start = snapshot()
            assert start["active"] == held and start["limit"] == 2
            gate = Barrier(len(READS))
            calls = {k: pool.submit(read_together, gate, p) for k, p in READS.items()}
            sample["reads"] = {}
            for name, future in calls.items():
                info, response = future.result()
                sample["reads"][name] = info
                assert info["status"] == 200
                body = response.json()
                if name == "plan":
                    assert [q["id"] for q in body] == [q["id"] for q in ref[name]]
                elif name == "outlook" and held == 2:
                    assert body == dict(ref[name], goal=None)
                else:
                    assert body == ref[name]
            sample["still_waiting"] = waiting()
            assert sample["still_waiting"] == held
        finally:
            db.rollback()
        sample["saves"] = []
        for i, future in enumerate(tasks):
            info, response = future.result()
            sample["saves"].append(info)
            versions[i] += 1
            assert info["status"] == 200
            assert response.json() == {"version": versions[i], "capacity": 10 + i}
            history[i].append((versions[i], 10 + i, f"v-{versions[i]}"))
        end = snapshot()
        sample["active_after"] = end["active"]
        assert end["active"] == end["waitingForConnection"] == end["queued"] == 0
        assert 1 <= end["idle"] <= 2
        assert end["rejectedReads"] - start["rejectedReads"] == int(held == 2)
        assert end["rejectedWrites"] == start["rejectedWrites"]

    with db.cursor() as cur, ThreadPoolExecutor(max_workers=5) as pool:
        for held in (0, 1, 2):
            batch(pool, held, {})
        report["start"] = snapshot()
        for held in order:
            sample = {"held": held}
            report["samples"].append(sample)
            batch(pool, held, sample)
        for thread_id, expected in zip(targets, history, strict=True):
            cur.execute("SELECT version,capacity,submission_id FROM review_goal_revisions "
                        "WHERE thread_id=%s ORDER BY version", (thread_id,))
            assert [(v, n, key.decode("ascii")) for v, n, key in cur.fetchall()] == expected
        report["end"] = snapshot()
        report["versions_including_warmup"] = versions
        assert versions == [42, 21]

    assert java.poll() is None
    for held in (0, 1, 2):
        group = [s for s in report["samples"] if s["held"] == held]
        summary = {}
        for kind in READS:
            times = sorted(s["reads"][kind]["ms"] for s in group)
            assert len(times) == 20
            summary[kind] = {"p50_ms": round(median(times), 3), "p95_ms": times[18]}
        report["summary"][held] = summary
        print(held, summary)
    print("PASS 60 batches, 180 reads, 60 writes, no leaked checkout or duplicate revision")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sources = [Path(__file__), MODULE / "target/learning-analytics-1.0.0.jar",
               ROOT / "storage/trends_http.py", ROOT / "tests/mysql_goal_resilience.py"]
    report = {"seed": SEED, "samples": [], "summary": {},
              "sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in sources}}
    with args.output.open("x", encoding="utf8") as out:
        try:
            with TemporaryDirectory(prefix="cisp-occupancy-") as tmp:
                with instance(Path(tmp)) as (db, env, port, version):
                    report["mysql"] = version
                    run(Path(tmp), db, env, port, check=partial(measure, report),
                        review=True, with_goals=True)
        finally:
            json.dump(report, out, indent=2)
            out.write("\n")
