"""Isolate InnoDB lock waits from worker dispatch delays. No production instrumentation."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import math
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Barrier
import time
from unittest.mock import patch

import httpx

from tests import mysql_analytics_e2e as harness
from tests.demo_replay import login
from tests.linux_runtime_smoke import copy_application, request
from tests.mysql_analytics_mix import count, persisted
from tests.mysql_analytics_smoke import instance


def instrument(source, app):
    copy_application(source, app)
    shutil.copyfile(source / "tests/mysql_wait_metrics.py", app / "wait_metrics.py")
    with (app / "server.py").open("a", encoding="utf8") as server:
        server.write("\nfrom wait_metrics import install\ninstall(app)\n")


def counters(db):
    with db.cursor() as cur:
        cur.execute(
            "SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_row_lock_waits','Innodb_row_lock_time')"
        )
        status = {k.lower(): int(v) for k, v in cur.fetchall()}
    return status["innodb_row_lock_waits"], status["innodb_row_lock_time"]


def sample(client, thread, lane, i, gate):
    gate.wait(timeout=10)
    start = time.perf_counter_ns()
    if lane < 4:
        response = client.post(
            "/quiz/answer",
            json=dict(
                thread_id=thread,
                question_id=f"demo-q-{(i - 1) % 10 + 1:02}-1",
                choice="A",
                submission_id=f"attempt-{i}",
            ),
        )
    else:
        response = client.get("/api/stats/trend", params=dict(thread_id=thread, days=7))
    record = dict(total=time.perf_counter_ns() - start, status=response.status_code)
    record.update(
        {
            k.removeprefix("x-probe-"): int(v)
            for k, v in response.headers.items()
            if k.startswith("x-probe-")
        }
    )
    return record, response


def positive_control(db, pool, client, thread):
    before = counters(db)
    with db.cursor() as cur:
        db.begin()
        try:
            cur.execute("SELECT id FROM threads WHERE id=%s FOR UPDATE", (thread,))
            assert cur.fetchone()
            pending = pool.submit(sample, client, thread, 0, 1, Barrier(1))
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not pending.done():
                if counters(db)[0] > before[0]:
                    time.sleep(0.12)
                    break
                time.sleep(0.01)
        finally:
            db.rollback()
    record, _ = pending.result()
    waits, ms = counters(db)
    return dict(
        case="control",
        waits=waits - before[0],
        wait_ms=ms - before[1],
        writes=[record],
        valid=record["status"] == 200
        and record.get("locking", 0) > 100_000_000
        and waits > before[0]
        and ms - before[1] >= 100,
    )


def batch(db, pool, clients, threads, mode, i):
    size = 6 if mode.endswith("mixed") else 4
    before = counters(db)
    gate = Barrier(size)
    calls = []
    for lane in range(size):
        who = lane % len(threads)
        calls.append(pool.submit(sample, clients[who], threads[who], lane, i, gate))
    results = [call.result() for call in calls]
    waits, ms = counters(db)
    saved = [persisted(db, t) for t in threads]
    records = [r for r, _ in results]
    valid = all(r["status"] == 200 and r.get("jobs") and r.get("queries") for r in records)
    valid = valid and all({"auth", "csrf", "ready", "answer"} <= r.keys() for r in records[:4])
    visible = [count(resp) for _, resp in results[4:] if resp.status_code == 200]
    if len(threads) == 1 and valid:
        valid = all(resp.json() == results[0][1].json() for _, resp in results[:4])
    valid = valid and all(s == [i] * 5 for s in saved) and all(n in (i - 1, i) for n in visible)
    return dict(
        case=mode,
        batch=i,
        waits=waits - before[0],
        wait_ms=ms - before[1],
        writes=records[:4],
        reads=records[4:],
        visible=visible,
        valid=valid,
    )


def report(rows):
    for mode in sorted({row["case"] for row in rows}):
        group = [r for r in rows if r["case"] == mode]

        def pct(field, p, group=group):
            times = sorted(w.get(field, 0) for r in group for w in r["writes"])
            return round(times[math.ceil(len(times) * p) - 1] / 1e6, 3)

        print(
            mode,
            "waits/ms",
            sum(r["waits"] for r in group),
            sum(r["wait_ms"] for r in group),
            "saturated",
            sum(w.get("saturated", 0) for r in group for w in r["writes"]),
        )
        print(
            {
                k: [pct(k, p) for p in (0.5, 0.95)]
                for k in (
                    "total",
                    "dispatch",
                    "ready",
                    "catalog",
                    "sql",
                    "locking",
                    "auth",
                    "answer",
                )
            }
        )


def profile(out, db, owner, other, internal, origin, token, java, *, paired=False):
    rows = []

    def emit(row):
        out.write(json.dumps(row, separators=(",", ":")) + "\n")
        out.flush()
        if not row["valid"]:
            raise AssertionError("Inspect last row of probe output")

    modes = ["users-only", "users-mixed", "replay-only", "replay-mixed"]
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=6) as pool:
        clients = [owner, other] + [
            stack.enter_context(
                httpx.Client(
                    base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=20
                )
            )
            for _ in range(2)
        ]
        warm = [login(c) for c in clients]

        def new(c):
            return request(c, "POST", "/api/threads", 201).json()["id"]

        emit(positive_control(db, pool, owner, new(owner)))
        threads = {
            m: [new(c) for c in (clients if m.startswith("users") else [owner])] for m in modes
        }
        for mode in modes:
            group = warm if mode.startswith("users") else [new(owner)]
            emit(
                dict(
                    batch(db, pool, clients, group, mode, 1 if mode != "users-mixed" else 2),
                    case="warm-" + mode,
                )
            )
        if paired:
            modes = ["legacy-mixed", "targeted-mixed"]
            threads = {m: [new(c) for c in clients] for m in modes}
        for i in range(1, 41 if paired else 25):
            for mode in modes:
                if paired:
                    for client in clients:
                        client.headers["X-Probe-Schema"] = mode.split("-")[0]
                row = batch(db, pool, clients, threads[mode], mode, i)
                if paired:
                    tag = "listed" if mode == "legacy-mixed" else "targeted"
                    row["valid"] &= all(w.get(tag) == 1 for w in row["writes"])
                emit(row)
                rows.append(row)
            modes = modes[1:] + modes[:1]
    report(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--paired", action="store_true")
    args = parser.parse_args()
    with (
        TemporaryDirectory(prefix="cisp-waits-") as tmp,
        args.output.open("x", encoding="utf8") as out,
    ):
        with (
            instance(Path(tmp)) as (db, env, number, version),
            patch.object(harness, "copy_application", instrument),
        ):
            print("MySQL", version)
            harness.run(
                Path(tmp),
                db,
                env,
                number,
                check=lambda *values: profile(out, *values, paired=args.paired),
            )
