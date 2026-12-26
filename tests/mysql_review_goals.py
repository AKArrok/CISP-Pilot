"""Goal storage acceptance for the disposable instance in mysql_analytics_e2e."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from threading import Barrier

import pymysql

from tests.linux_runtime_smoke import request
from tests.mysql_analytics_smoke import MODULE


def provision(db, work, port, password, *, connection_limit=None):
    with db.cursor() as cur:
        cur.execute((MODULE / "mysql/005_review_goals.sql").read_text("utf8"))
        cap = f" WITH MAX_USER_CONNECTIONS {int(connection_limit)}" if connection_limit else ""
        cur.execute("CREATE USER 'goal_writer'@'127.0.0.1' IDENTIFIED BY %s" + cap, (password,))
        cur.execute("GRANT SELECT (id,owner_user_id) ON analytics_demo.threads "
                    "TO 'goal_writer'@'127.0.0.1'")
        cur.execute("GRANT SELECT (thread_id,version,submission_id,capacity,created_at), "
                    "INSERT (thread_id,version,submission_id,capacity) "
                    "ON analytics_demo.review_goal_revisions TO 'goal_writer'@'127.0.0.1'")
    with (
        pymysql.connect(host="127.0.0.1", port=port, user="goal_writer", password=password,
                        database="analytics_demo", ssl_ca=str(work / "mysql/ca.pem"),
                        ssl_verify_cert=True, ssl_verify_identity=False) as conn,
        conn.cursor() as cur,
    ):
        for stmt in [
            "SELECT answer FROM questions LIMIT 0",
            "SELECT due FROM learner_review_cards LIMIT 0",
            "UPDATE learner_attempts SET correct=1 WHERE 1=0",
            "UPDATE review_goal_revisions SET capacity=0 WHERE 1=0",
            "DELETE FROM review_goal_revisions WHERE 1=0",
        ]:
            try:
                cur.execute(stmt)
            except pymysql.Error as exc:
                assert exc.args[0] in (1142, 1143)
            else:
                raise AssertionError("writer is overprivileged")


def verify_goals(db, owner, other, internal, token, users):
    thread = request(owner, "POST", "/api/threads", 201).json()["id"]
    endpoint = "/api/review/goal"
    params = {"thread_id": thread}

    def payload(version, capacity, key):
        return dict(expectedVersion=version, capacity=capacity, submissionId=key)

    def submit(body, status=200):
        return request(owner, "POST", endpoint, status, json={**params, **body})

    def outlook():
        return request(owner, "GET", "/api/review/outlook", params=params).json()

    def race(first, second):
        gate = Barrier(2)

        def post(body):
            gate.wait(timeout=10)
            return owner.post(endpoint, json={**params, **body})

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(post, (first, second)))

    initial = payload(0, 8, "initial")
    history = endpoint + "/history"
    assert request(owner, "GET", history, params=params).json() == {"items": [], "nextBefore": None}
    request(other, "GET", history, 404, params=params)
    request(owner, "GET", history, 422, params=dict(**params, before=0))
    request(internal, "GET", "/internal/review/goal/history", 404, params={"thread": thread},
            headers={"X-Owner-Id": users[1], "X-Analytics-Key": token})
    assert outlook()["goal"] == {"version": 0, "capacity": 0}
    request(other, "POST", endpoint, 404, json={**params, **initial})
    request(owner, "POST", endpoint, 403, headers={"X-CSRF-Token": ""}, json={**params, **initial})
    for key, user, status in [("wrong", users[0], 403), (token, users[1], 404)]:
        request(internal, "POST", "/internal/review/goal", status,
                params={"thread": thread}, json=initial,
                headers={"X-Owner-Id": user, "X-Analytics-Key": key})
    submit(payload(0, -1, "invalid"), 422)
    submit(payload(3, 10, "future"), 409)
    expected = []
    counts = {"same_key_pairs": 0, "different_key_pairs": 0, "conflicts": 0}
    for version in range(24):
        same = version % 2 == 0
        first = payload(version, version + 8, f"op-{version}")
        second = first if same else payload(version, version + 17, f"alt-{version}")
        pair = race(first, second)
        statuses = sorted(res.status_code for res in pair)
        if same:
            assert statuses == [200, 200] and pair[0].json() == pair[1].json(), statuses
            counts["same_key_pairs"] += 1
        else:
            assert statuses == [200, 409], statuses
            counts["different_key_pairs"] += 1
            counts["conflicts"] += 1
        winner = first if pair[0].status_code == 200 else second
        receipt = dict(version=version + 1, capacity=winner["capacity"])
        assert submit(winner).json() == receipt
        assert outlook()["goal"] == receipt
        expected.append((version + 1, winner["submissionId"], winner["capacity"]))
    submit(payload(0, 9, "op-0"), 409)
    submit(payload(1, 8, "op-0"), 409)
    assert submit(payload(0, 8, "op-0")).json() == {"version": 1, "capacity": 8}
    assert outlook()["goal"]["version"] == 24
    page = request(owner, "GET", history, params=params)
    assert page.headers["cache-control"] == "no-store"
    first = page.json()
    assert first["nextBefore"] == 20
    revisions = first["items"]

    # An error raised after insertion must not leave a phantom receipt or a version gap.
    with db.cursor() as cur:
        cur.execute("""CREATE TRIGGER fail_goal AFTER INSERT ON review_goal_revisions
                    FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='synthetic failure'""")
        retry = payload(24, 0, "reset-goal")
        submit(retry, 503)
        assert outlook()["goal"]["version"] == 24
        cur.execute("DROP TRIGGER fail_goal")
        assert submit(retry).json() == {"version": 25, "capacity": 0}
        expected.append((25, "reset-goal", 0))
        cur.execute("SELECT version,submission_id,capacity FROM review_goal_revisions "
                    "WHERE thread_id=%s ORDER BY version", (thread,))
        rows = [(version, key.decode("ascii"), capacity) for version, key, capacity in cur.fetchall()]
        assert rows == expected
        # Simulate a missing goal table. The existing read-only planner must stay usable.
        cur.execute("RENAME TABLE review_goal_revisions TO held_goal_revisions")
        try:
            assert outlook()["goal"] is None
            submit(payload(25, 7, "outage"), 503)
        finally:
            cur.execute("RENAME TABLE held_goal_revisions TO review_goal_revisions")
        assert outlook()["goal"] == {"version": 25, "capacity": 0}
    cursor = first["nextBefore"]
    while cursor is not None:
        page = request(owner, "GET", history, params=dict(**params, before=cursor)).json()
        revisions.extend(page["items"])
        assert page["nextBefore"] is None or page["nextBefore"] < cursor
        cursor = page["nextBefore"]
    assert all(set(r) == {"version", "capacity", "changedAt"} for r in revisions)
    assert [(r["version"], r["capacity"]) for r in revisions] == [
        (version, capacity) for version, _, capacity in reversed(expected[:-1])
    ]
    assert request(owner, "GET", history, params=params).json()["items"][0]["version"] == 25
    print("PASS five history pages retained 24 revisions across an append")
    print("PASS goal permissions, revision races, history replay, rollback and outage", counts)
    if target := os.getenv("QA_GOAL_DIR"):
        with (Path(target) / "revisions.json").open("x", encoding="utf8") as out:
            json.dump(dict(**counts, revisions=rows), out, indent=2)
            out.write("\n")
