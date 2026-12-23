"""Exercise the real Spring transaction and two-connection pool on disposable data."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from threading import Barrier
from time import monotonic, sleep

from tests.linux_runtime_smoke import request


def verify_contention(db, owner, other, internal, token, users):
    threads = [request(c, "POST", "/api/threads", 201).json()["id"] for c in (owner, other)]
    report = {"bursts": []}

    def post(body, index=0):
        return internal.post(
            "/internal/review/goal", json=body, params={"thread": threads[index]},
            headers={"X-Owner-Id": users[index], "X-Analytics-Key": token},
        )

    def change(version, key):
        return dict(expectedVersion=version, capacity=10 + key, submissionId=f"op-{version}-{key}")

    def stored(index):
        with db.cursor() as cur:
            cur.execute("SELECT version, capacity, submission_id FROM review_goal_revisions "
                        "WHERE thread_id=%s ORDER BY version", (threads[index],))
            return [(v, n, key.decode("ascii")) for v, n, key in cur.fetchall()]

    expected = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        for version in range(8):
            same = version % 2 == 0
            bodies = [change(version, 0 if same else i) for i in range(12)]
            gate = Barrier(len(bodies))

            def submit(body, barrier=gate):
                barrier.wait(timeout=10)
                return post(body)

            responses = list(pool.map(submit, bodies))
            codes = [r.status_code for r in responses]
            report["bursts"].append(dict(same=same, responses=codes))
            assert sorted(codes) == ([200] * 12 if same else [200] + [409] * 11), codes
            winner = bodies[codes.index(200)]
            receipt = dict(version=version + 1, capacity=winner["capacity"])
            for body, response in zip(bodies, responses, strict=True):
                replay = post(body)
                assert replay.status_code == response.status_code
                if response.is_success:
                    assert replay.json() == response.json() == receipt
            expected.append((version + 1, winner["capacity"], winner["submissionId"]))
            assert stored(0) == expected
        print("PASS 96 concurrent saves plus 96 replays, eight committed versions")

        # Pin a single thread, leaving another owner's row uncontended.
        blocked, free = change(8, 0), change(0, 1)
        db.begin()
        try:
            with db.cursor() as cur:
                cur.execute("SELECT id FROM threads WHERE id=%s FOR UPDATE", (threads[0],))
                assert cur.fetchone() == (threads[0],)
                started = monotonic()
                tasks = [pool.submit(post, blocked) for _ in range(2)]
                waits = 0
                while not all(t.done() for t in tasks) and monotonic() - started < 1.5:
                    cur.execute("SELECT COUNT(DISTINCT REQUESTING_ENGINE_TRANSACTION_ID) "
                                "FROM performance_schema.data_lock_waits")
                    waits = max(waits, cur.fetchone()[0])
                    if waits >= 2:
                        break
                    sleep(0.01)
                t0 = monotonic()
                independent = post(free, 1)
                elapsed = monotonic() - t0
                codes = [t.result().status_code for t in tasks]
                report["locked"] = dict(
                    observed_waiters=waits, blocked=codes, other=independent.status_code,
                    other_ms=round(elapsed * 1000, 3),
                    total_ms=round((monotonic() - started) * 1000, 3),
                )
                print("During exclusive lock", report["locked"])
        finally:
            db.rollback()

    assert stored(0) == expected
    for _ in range(2):
        assert post(blocked).json() == dict(version=9, capacity=10)
    assert stored(0) == [*expected, (9, 10, blocked["submissionId"])]
    report["after_release"] = dict(revisions=len(stored(0)), other_revisions=len(stored(1)))
    if target := os.getenv("QA_CONTENTION"):
        with Path(target).open("x", encoding="utf8") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
    assert codes == [503, 503], codes
    assert independent.status_code == 200, report["locked"]
    assert independent.json() == dict(version=1, capacity=11)
    assert stored(1) == [(1, 11, free["submissionId"])]
    print("PASS independent owner saved during row lock, same-key recovery after release")


def verify_restart(db, clients, token, context):
    owner_id, thread, original = context
    headers = {"X-Owner-Id": owner_id, "X-Analytics-Key": token}
    params = dict(thread=thread)

    def post(i, body):
        return clients[i].post("/internal/review/goal", headers=headers, params=params, json=body)

    def replay(i, body, status, receipt):
        response = post(i, body)
        assert response.status_code == status
        if status == 200:
            assert response.json() == receipt

    first = dict(version=1, capacity=original["capacity"])
    for i in range(2):
        replay(i, original, 200, first)
        replay(i, dict(original, capacity=23), 409, None)

    expected = [(1, original["capacity"], original["submissionId"])]
    races = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for version in range(1, 9):
            a = dict(expectedVersion=version, capacity=version, submissionId=f"a-{version}")
            b = a if version % 2 else dict(a, capacity=19, submissionId=f"b-{version}")
            gate = Barrier(2)

            def submit(i, body, barrier=gate):
                barrier.wait(timeout=10)
                return post(i, body)

            futures = [pool.submit(submit, i, body) for i, body in enumerate((a, b))]
            replies = [f.result() for f in futures]
            codes = [r.status_code for r in replies]
            assert sorted(codes) == ([200, 200] if a == b else [200, 409]), codes
            winner = (a, b)[codes.index(200)]
            receipt = dict(version=version + 1, capacity=winner["capacity"])
            for i, body in enumerate((a, b)):
                if codes[i] == 200:
                    assert replies[i].json() == receipt
                replay(1 - i, body, codes[i], receipt)
            expected.append((version + 1, winner["capacity"], winner["submissionId"]))
            races.append(codes)

    with db.cursor() as cur:
        cur.execute("SELECT version, capacity, submission_id FROM review_goal_revisions "
                    "WHERE thread_id=%s ORDER BY version", (thread,))
        assert [(v, n, key.decode("ascii")) for v, n, key in cur.fetchall()] == expected
    pages = []
    for i, client in enumerate(clients):
        replay(i, original, 200, first)
        pages.append(request(client, "GET", "/internal/review/goal/history",
                             headers=headers, params=params).json())
    assert pages[0] == pages[1] and pages[0]["nextBefore"] == 5
    assert [(r["version"], r["capacity"]) for r in pages[0]["items"]] == [
        (v, n) for v, n, _ in reversed(expected[-5:])
    ]
    print("PASS two fresh JVMs replayed old receipt and cross-checked nine durable revisions")
    if target := os.getenv("QA_RESTART"):
        with Path(target).open("x", encoding="utf8") as out:
            json.dump(dict(instances=2, races=races, revisions=expected), out, indent=2)
            out.write("\n")
