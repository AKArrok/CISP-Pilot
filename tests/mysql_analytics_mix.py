"""Isolated concurrent receipt replay with and without a Spring reader. No retries."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import time

import httpx

from tests.demo_replay import login
from tests.linux_runtime_smoke import request, stop
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_smoke import instance


def persisted(db, thread):
    with db.cursor() as cur:
        cur.execute(
            """SELECT
          (SELECT COUNT(*) FROM answer_submissions WHERE thread_id=%s),
          (SELECT COUNT(*) FROM learner_attempts WHERE thread_id=%s AND profile_applied=1),
          (SELECT COUNT(*) FROM learner_attempts WHERE thread_id=%s),
          (SELECT COALESCE(SUM(attempts),0) FROM learner_knowledge_states WHERE thread_id=%s),
          (SELECT COALESCE(SUM(reps),0) FROM learner_review_cards WHERE thread_id=%s)""",
            (thread,) * 5,
        )
        return list(map(int, cur.fetchone()))


def post_data(thread, i):
    return dict(thread_id=thread, submission_id=f"batch-{i}", question_id="demo-q-01-1", choice="A")


def count(response):
    return sum(row["attempts"] for row in response.json()["daily"])


def batch(pool, db, client, thread, i, with_reads, up):
    gate = Barrier(6 if with_reads else 4, timeout=10)

    def call(kind):
        gate.wait()
        start = time.perf_counter_ns()
        try:
            if kind == "read":
                response = client.get("/api/stats/trend", params={"thread_id": thread, "days": 7})
            else:
                response = client.post("/quiz/answer", json=post_data(thread, i))
            return response.status_code, time.perf_counter_ns() - start, response
        except httpx.TransportError:
            return 0, time.perf_counter_ns() - start, None

    results = list(pool.map(call, ["write"] * 4 + ["read"] * (2 if with_reads else 0)))
    writes = results[:4]
    reads = results[4:]
    identical = all(status == 200 and r.json() == writes[0][2].json() for status, _, r in writes)
    totals = [count(r) for status, _, r in reads if status == 200]
    saved = persisted(db, thread)
    valid = (
        identical
        and saved == [i] * 5
        and all(s == (200 if up else 503) for s, _, _ in reads)
        and all(t in (i - 1, i) for t in totals)
    )
    return dict(
        phase="running" if up else "stopped",
        reads=with_reads,
        batch=i,
        write_status=[s for s, _, _ in writes],
        write_ns=[n for _, n, _ in writes],
        read_status=[s for s, _, _ in reads],
        read_ns=[n for _, n, _ in reads],
        visible=totals,
        identical=identical,
        persisted=saved,
        valid=valid,
    )


def rollback_probe(db, client):
    """Fault after receipt insert, only in the new throwaway instance and after timing."""
    thread = request(client, "POST", "/api/threads", 201).json()["id"]
    payload = post_data(thread, 0)
    with db.cursor() as cur:
        cur.execute("CREATE TABLE receipt_test_fault (enabled BOOLEAN NOT NULL)")
        cur.execute("INSERT INTO receipt_test_fault VALUES (1)")
        cur.execute("""CREATE TRIGGER fail_test_receipt AFTER INSERT ON answer_submissions
          FOR EACH ROW BEGIN
            IF NEW.submission_id='batch-0' AND (SELECT enabled FROM receipt_test_fault)=1 THEN
              SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='synthetic rollback test';
            END IF;
          END""")

        def signal_count():
            cur.execute("""SELECT SUM_ERROR_RAISED
                           FROM performance_schema.events_errors_summary_global_by_error
                           WHERE ERROR_NUMBER = 1644""")
            return int(cur.fetchone()[0])

        before = signal_count()
        failure = client.post("/quiz/answer", json=payload)
        raised = signal_count() - before
        redacted = failure.headers.get("cache-control") == "no-store" and failure.json() == {
            "status": "unavailable",
            "message": "Service unavailable",
        }
        rolled_back = persisted(db, thread)
        cur.execute("UPDATE receipt_test_fault SET enabled=0")
    first, replay = [client.post("/quiz/answer", json=payload) for _ in range(2)]
    saved = persisted(db, thread)
    statuses = [r.status_code for r in (failure, first, replay)]
    identical = first.status_code == replay.status_code == 200 and first.json() == replay.json()
    return dict(
        phase="rollback",
        status=statuses,
        rolled_back=rolled_back,
        persisted=saved,
        identical=identical,
        redacted=redacted,
        mysql_signal_count=raised,
        valid=statuses == [503, 200, 200]
        and redacted
        and raised > 0
        and rolled_back == [0] * 5
        and saved == [1] * 5
        and identical,
    )


def summarize(rows):
    for phase in ("running", "stopped"):
        for reads in (False, True):
            group = [r for r in rows if r["phase"] == phase and r["reads"] == reads]
            for key in ("write_ns", "read_ns"):
                times = sorted(n for r in group for n in r[key])
                if times:
                    print(
                        phase,
                        reads,
                        key,
                        len(times),
                        *[
                            round(times[math.ceil(q * len(times)) - 1] / 1e6, 2)
                            for q in (0.5, 0.95)
                        ],
                    )


def measure(out, db, client, other, internal, origin, token, java):
    warm = login(client)
    rows = []

    def emit(row):
        out.write(json.dumps(row, separators=(",", ":")) + "\n")
        out.flush()
        if not row["valid"]:
            raise AssertionError("See failed batch in output")

    with ThreadPoolExecutor(max_workers=6) as pool:
        warmup = batch(pool, db, client, warm, 1, True, True)
        emit(dict(warmup, phase="warmup"))
        for up in (True, False):
            if not up:
                stop(java)
            threads = {
                mode: request(client, "POST", "/api/threads", 201).json()["id"]
                for mode in (False, True)
            }
            for i in range(1, 25):
                for mode in (False, True) if i % 2 else (True, False):
                    row = batch(pool, db, client, threads[mode], i, mode, up)
                    emit(row)
                    rows.append(row)
            for mode, thread in threads.items():
                conflict = client.post(
                    "/quiz/answer", json={**post_data(thread, 24), "choice": "B"}
                )
                saved = persisted(db, thread)
                final = client.get("/api/stats/trend", params={"thread_id": thread, "days": 7})
                visible = count(final) if final.status_code == 200 else None
                emit(
                    dict(
                        phase="check",
                        running=up,
                        reads=mode,
                        conflict=conflict.status_code,
                        persisted=saved,
                        trend=final.status_code,
                        visible=visible,
                        valid=conflict.status_code == 409
                        and saved == [24] * 5
                        and (visible == 24 if up else final.status_code == 503),
                    )
                )
    emit(rollback_probe(db, client))
    summarize(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with (
        TemporaryDirectory(prefix="cisp-mix-") as tmp,
        args.output.open("x", encoding="utf8") as out,
    ):
        with instance(Path(tmp)) as (db, env, number, version):
            print("MySQL", version)
            run(Path(tmp), db, env, number, check=lambda *args: measure(out, *args))
