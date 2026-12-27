"""Opt-in end-to-end test. Only synthetic fixtures and disposable loopback services."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
from threading import Barrier
from tempfile import TemporaryDirectory
import time

import httpx
import pymysql

from tests.linux_runtime_smoke import copy_application, request, stop, wait_ready
from tests.mysql_goal_contention import verify_contention, verify_restart
from tests.mysql_review_goals import provision, verify_goals
from tests.mysql_analytics_smoke import (
    DDL,
    MODULE,
    ROOT,
    ZONE,
    insert_rows,
    instance,
    migrate,
    port,
)


def reader(db, work, number, password, review=False, goals=False, *, rollout=False):
    with db.cursor() as cur:
        for statement in DDL.read_text("utf8").split(";"):
            if statement.strip():
                cur.execute(statement)
        if review:
            for statement in (MODULE / "mysql/002_due_window.sql").read_text("utf8").split(";"):
                if statement.strip():
                    cur.execute(statement)
            cur.execute((MODULE / "mysql/003_review_eligibility.sql").read_text("utf8"))
            cur.execute((MODULE / "mysql/004_review_pending.sql").read_text("utf8"))
        cap = " WITH MAX_USER_CONNECTIONS 3" if rollout else ""
        cur.execute("CREATE USER 'trend_reader'@'127.0.0.1' IDENTIFIED BY %s" + cap, (password,))
        extra_grants = (
            [
                ("review_candidates", "thread_id,question_id,domain,due,lapses"),
                ("review_pending_questions", "thread_id,question_id"),
            ]
            if review
            else []
        )
        for table, columns in [
            *extra_grants,
            ("threads", "id,owner_user_id"),
            (
                "learner_attempts",
                "thread_id,domain,correct,attribution_status,profile_applied,answered_at",
            ),
        ]:
            cur.execute(
                f"GRANT SELECT ({columns}) ON analytics_demo.{table} TO 'trend_reader'@'127.0.0.1'"
            )
    with (
        pymysql.connect(
            host="127.0.0.1",
            port=number,
            user="trend_reader",
            password=password,
            database="analytics_demo",
            ssl_ca=str(work / "mysql/ca.pem"),
            ssl_verify_cert=True,
            ssl_verify_identity=False,
        ) as conn,
        conn.cursor() as cur,
    ):
        for statement in [
            "SELECT choice FROM learner_attempts LIMIT 0",
            "SELECT answer FROM questions LIMIT 0",
            "SELECT stem FROM questions LIMIT 0",
            "SELECT due FROM learner_review_cards LIMIT 0",
            "SELECT evidence_json FROM calibration_hypotheses LIMIT 0",
            "SELECT reason FROM question_attribution_corrections LIMIT 0",
            *(["SELECT capacity FROM review_goal_revisions LIMIT 0"] if goals else []),
            "UPDATE learner_attempts SET correct=0 WHERE 1=0",
        ]:
            try:
                cur.execute(statement)
            except pymysql.Error as exc:
                assert exc.args[0] in (1142, 1143)
            else:
                raise AssertionError("excessive reader permissions")


def seed(db, thread):
    end = datetime.now(ZONE).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    midnight = int(end.timestamp())
    domains = ["网络安全", "信息安全管理", "软件安全开发", "业务连续性"]
    rows = [
        (
            thread,
            domains[(i + j) % 4],
            (i + 2 * j) % 5 != 0,
            midnight - 86400 * i - 1 - j,
            "confirmed",
            1,
        )
        for i in range(30)
        if i % 9 != 4
        for j in range(3 + (7 * i + 4) % 13)
    ]
    rows.extend(
        (thread, "边界样本", 1, midnight - offset, "confirmed", 1)
        for offset in (0, 604800, 604801, 2592000, 2592001)
    )
    rows.extend(
        (thread, d, 1, midnight - 1, status, applied)
        for d, status, applied in [
            ("待定", "probable", 1),
            ("排除", "confirmed", 0),
            (None, "confirmed", 1),
        ]
    )
    with db.cursor() as cur:
        insert_rows(cur, rows)
    return end.date()


def verify(db, thread, end, days, data):
    start = end - timedelta(days=days)
    totals, correct, subjects, hits = Counter(), Counter(), Counter(), Counter()
    with db.cursor() as cur:
        cur.execute(
            "SELECT domain,correct,answered_at,attribution_status,profile_applied FROM learner_attempts WHERE thread_id=%s",
            (thread,),
        )
        for name, ok, ts, status, applied in cur:
            day = datetime.fromtimestamp(ts, ZONE).date()
            if name is not None and status == "confirmed" and applied and start <= day < end:
                totals[day] += 1
                correct[day] += ok
                subjects[name] += 1
                hits[name] += ok
    assert data["daily"] == [
        dict(date=d.isoformat(), attempts=totals[d], correct=correct[d])
        for d in (start + timedelta(days=i) for i in range(days))
    ]
    assert data["domains"] == [
        dict(name=n, attempts=subjects[n], correct=hits[n])
        for n in sorted(subjects, key=lambda n: (hits[n] - subjects[n], n))
    ]
    print("days", days, "attempts", sum(totals.values()), "correct", sum(correct.values()))


def check_migration_gate(db, owner, payload):
    """Only on the disposable schema. Restore before the normal answer/replay checks."""

    def blocked():
        request(owner, "GET", "/api/ready", 503)
        request(owner, "POST", "/quiz/answer", 503, json=payload)

    with db.cursor() as cur:
        cur.execute("SELECT version_num FROM alembic_version")
        (head,) = cur.fetchone()
        cur.execute("RENAME TABLE alembic_version TO saved_test_version")
        try:
            blocked()
        finally:
            cur.execute("RENAME TABLE saved_test_version TO alembic_version")
        request(owner, "GET", "/api/ready")
        cur.execute("UPDATE alembic_version SET version_num='stale-test'")
        try:
            blocked()
        finally:
            cur.execute("UPDATE alembic_version SET version_num=%s", (head,))
        request(owner, "GET", "/api/ready")
        cur.execute("SELECT COUNT(*) FROM answer_submissions")
        assert cur.fetchone()[0] == 0
    print("PASS missing and stale MySQL version block writes, restoration reopens")


def prepare_review(db, owner, other, internal, token, users):
    thread = request(owner, "POST", "/api/threads", 201).json()["id"]
    params = dict(thread_id=thread)
    endpoint = "/api/review/plan"
    assert request(owner, "GET", "/api/stats", params=params).json()["review_enabled"]
    assert request(owner, "GET", endpoint, params=params).json() == []
    request(other, "GET", endpoint, 404, params=params)
    request(
        internal,
        "GET",
        "/internal/review",
        403,
        params=dict(thread=thread),
        headers={"X-Owner-Id": users[0]},
    )
    request(
        internal,
        "GET",
        "/internal/review",
        404,
        params=dict(thread=thread),
        headers={"X-Analytics-Key": token, "X-Owner-Id": users[1]},
    )
    suffixes = ["01-1", "01-2", "02-1", "02-2", "03-1", "04-1", "05-1", "06-1", "07-1"]
    qids = ["demo-q-" + s for s in suffixes]
    # Create real FSRS cards, then control only the due dates and two exclusion flags.
    now = int(time.time())
    with db.cursor() as cur:
        for index, (qid, days) in enumerate(zip(qids, [9, 8, 7, 6, 3, 1, -1, 11, 12], strict=True)):
            request(
                owner,
                "POST",
                "/quiz/answer",
                json=dict(**params, question_id=qid, choice="B", submission_id=f"seed-{index}"),
            )
            cur.execute(
                "UPDATE learner_review_cards SET due=%s WHERE thread_id=%s AND question_id=%s",
                (now - days * 86400, thread, qid),
            )
            assert cur.rowcount == 1
        cur.execute("UPDATE questions SET needs_review=1 WHERE id=%s", (qids[7],))
        cur.execute("UPDATE questions SET dup_of=%s WHERE id=%s", (qids[0], qids[8]))
    plan = request(owner, "GET", endpoint, params=params)
    assert "no-store" in plan.headers["cache-control"]
    cards = plan.json()
    assert [c["id"] for c in cards] == [qids[i] for i in (0, 2, 4, 5, 1)]
    assert len({c["domain"] for c in cards}) == 4 and cards[0]["lapses"] == 1
    assert all(
        set(c) == {"id", "domain", "overdueMinutes", "lapses", "due", "source", "stem", "options"}
        for c in cards
    )
    assert request(owner, "GET", endpoint, params=params).json()[0]["id"] == qids[0]
    fifo = request(owner, "GET", endpoint, params=dict(**params, order="oldest")).json()
    assert [item["id"] for item in fifo] == qids[:5]
    request(owner, "GET", endpoint, 422, params=dict(**params, order="invalid"))
    request(
        internal,
        "GET",
        "/internal/review",
        400,
        params=dict(thread=thread, order="INVALID"),
        headers={"X-Analytics-Key": token, "X-Owner-Id": users[0]},
    )
    return thread


def stale_review(db, owner, thread, item):
    key = (thread, item["id"])
    with db.cursor() as cur:
        cur.execute("SELECT due FROM learner_review_cards WHERE thread_id=%s AND question_id=%s", key)
        due = cur.fetchone()[0]
        assert due == item["due"]
    barrier = Barrier(2)

    def submit(index):
        payload = dict(thread_id=thread, question_id=item["id"], choice="A",
                       submission_id=f"stale-{index}", expected_due=due)
        barrier.wait(timeout=10)
        return payload, owner.post("/quiz/answer", json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = list(pool.map(submit, range(2)))
    statuses = sorted(response.status_code for _, response in attempts)
    with db.cursor() as cur:
        cur.execute("SELECT reps FROM learner_review_cards WHERE thread_id=%s AND question_id=%s", key)
        reps = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM answer_submissions WHERE thread_id=%s "
                    "AND submission_id IN ('stale-0','stale-1')", (thread,))
        receipts = cur.fetchone()[0]
    print("Concurrent review", statuses, "reps", reps, "receipts", receipts)
    assert (statuses, reps, receipts) == ([200, 409], 2, 1)
    winner, original = next(pair for pair in attempts if pair[1].status_code == 200)
    assert request(owner, "POST", "/quiz/answer", json=winner).json() == original.json()
    loser = next(pair[0] for pair in attempts if pair[1].status_code == 409)
    with db.cursor() as cur:
        # A newly due card must not revive the old snapshot.
        cur.execute("UPDATE learner_review_cards SET due=%s WHERE thread_id=%s AND question_id=%s",
                    (due + .125, *key))
    request(owner, "POST", "/quiz/answer", 409, json=loser)
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM learner_attempts WHERE thread_id=%s AND question_id=%s", key)
        assert cur.fetchone()[0] == 2  # one seed and one winner
    fresh = request(owner, "GET", "/api/review/plan", params={"thread_id": thread}).json()[0]
    assert fresh["due"] == due + .125
    request(owner, "POST", "/quiz/answer", json={**loser, "expected_due": fresh["due"]})
    print("PASS durable retry, stale re-due rejection and refreshed fractional snapshot")


def attribution_change(db, owner, thread, other_thread):
    key = (thread, "demo-q-02-2")
    endpoint = "/api/review/plan"

    def plan():
        return request(owner, "GET", endpoint, params={"thread_id": thread}).json()

    def counts():
        with db.cursor() as cur:
            values = []
            for table in ("learner_attempts", "answer_submissions", "learner_review_cards"):
                field = "reps" if table == "learner_review_cards" else "COUNT(*)"
                cur.execute(f"SELECT {field} FROM {table} WHERE thread_id=%s AND question_id=%s", key)
                values.append(cur.fetchone()[0])
            return values

    with db.cursor() as cur:
        cur.execute("UPDATE learner_review_cards SET due=%s WHERE thread_id=%s AND question_id=%s",
                    (int(time.time()) - 3600 + .125, *key))
    card = plan()[0]
    assert card["id"] == key[1]
    payload = dict(thread_id=thread, question_id=card["id"], choice="A", expected_due=card["due"])
    with db.cursor() as cur:
        cur.execute("UPDATE question_attributions SET attribution_status='probable' "
                    "WHERE question_id=%s AND attribution_status='confirmed'", (key[1],))
        assert cur.rowcount == 1
    before = counts()
    statuses = []
    for i, choice in enumerate("AABB"):
        body = {**payload, "choice": choice, "submission_id": f"drift-{i}"}
        res = owner.post("/quiz/answer", json=body)
        statuses.append(res.status_code)
        if res.status_code == 422:
            print("Unexpected drift response", res.json().get("detail"))
    after, remaining = counts(), plan()
    print("Attribution drift", statuses, before, after, "queued", len(remaining))
    assert statuses == [409] * 4 and before == after and not remaining

    with db.cursor() as cur:
        # Only a correction from this thread can overrule an unconfirmed snapshot.
        correction = """INSERT INTO question_attribution_corrections
            (thread_id,question_id,corrected_point_id,corrected_domain,previous_status,reason,
             replayed_attempts,retracted_calibrations,created_at)
            VALUES (%s,%s,'fixture-point',%s,'probable','',0,0,1)"""
        cur.execute(correction, (other_thread, key[1], card["domain"]))
        assert not plan()
        cur.execute(correction, (*key, card["domain"]))
        assert plan()[0]["id"] == key[1]

        # A calibration can be added after the plan was already shown.
        cur.executemany(
            """INSERT INTO calibration_hypotheses
            (thread_id,knowledge_point_id,trigger_question_id,trigger_correct,status,evidence_json,
             calibration_reason,presentation_count,created_at,updated_at)
            VALUES (%s,%s,'trigger',0,'pending',%s,'',1,%s,%s)""",
            [(thread, f"test-{i}", json.dumps([{"question_id": key[1] if i == 100 else "other",
                                               "correct": None}]), i, i) for i in range(101)],
        )
        assert not plan()
        pending = owner.post("/quiz/answer", json=dict(**payload, submission_id="pending"))
        print("Calibration 101", pending.status_code, counts())
        assert pending.status_code == 409 and counts() == before
        cur.execute("UPDATE calibration_hypotheses SET status='resolved' WHERE thread_id=%s",
                    (thread,))
        assert plan()[0]["id"] == key[1]
        cur.execute("UPDATE question_attributions SET attribution_status='confirmed' "
                    "WHERE question_id=%s", (key[1],))
    accepted = dict(**payload, submission_id="after-calibration")
    receipt = request(owner, "POST", "/quiz/answer", json=accepted).json()
    assert request(owner, "POST", "/quiz/answer", json=accepted).json() == receipt
    assert counts() == [n + 1 for n in before]
    print("PASS correction scope, calibration release and durable retry")


def check_outlook(db, owner, other, internal, token, users):
    thread = request(owner, "POST", "/api/threads", 201).json()["id"]
    path = "/api/review/outlook"
    params = dict(thread_id=thread)
    request(other, "GET", path, 404, params=params, headers={"X-Owner-Id": users[0]})
    for key, user, status in [("invalid", users[0], 403), (token, users[1], 404)]:
        request(internal, "GET", "/internal/review/outlook", status, params={"thread": thread},
                headers={"X-Analytics-Key": key, "X-Owner-Id": user})
    empty = request(owner, "GET", path, params=params).json()
    assert not empty["dueNow"] and not any(empty["arrivals"]) and not empty["minimumDaily"]
    assert empty["limitingDay"] is None
    start = datetime.now(ZONE).replace(hour=0, minute=0, second=0, microsecond=0)
    midnight = start.timestamp()
    day = 86400
    times = [midnight - 1] * 12 + [midnight + day - .125]
    for i, count in enumerate([4, 1, 9, 2, 0, 13], 1):
        times.extend([midnight + day * i] * count)
    times.extend([midnight + day * 7 - .125, midnight + day * 7])
    with db.cursor() as cur:
        cur.execute("SELECT id,domain FROM questions WHERE needs_review=0 AND dup_of IS NULL "
                    "ORDER BY id LIMIT %s", (len(times),))
        keys = cur.fetchall()
        cur.executemany(
            """INSERT INTO learner_review_cards
            (thread_id,question_id,domain,due,lapses,state,stability,difficulty,reps)
            VALUES (%s,%s,%s,%s,1,2,1,5,6)""",
            [(thread, key, domain, due) for (key, domain), due in zip(keys, times, strict=True)],
        )
    res = request(owner, "GET", path, params=params)
    assert "no-store" in res.headers["cache-control"]
    data = res.json()
    assert data["start"] == start.date().isoformat()
    assert data["dueNow"] == 12 and data["arrivals"] == [1, 4, 1, 9, 2, 0, 14]
    assert data["minimumDaily"] == 14 and data["limitingDay"] == (start.date() + timedelta(days=6)).isoformat()
    assert [p["capacity"] for p in data["projections"]] == [5, 10, 14, 20]
    assert data["projections"][0]["remaining"] == [8, 7, 3, 7, 4, 0, 9]
    if target := os.getenv("QA_OUTLOOK_DIR"):
        with (Path(target) / "outlook.json").open("x", encoding="utf8") as out:
            json.dump(data, out, indent=2)
            out.write("\n")
    print("PASS seven-day ownership, midnight cutoffs, empty, capacity and daily balances")
    return thread


def exercise(db, owner, other, internal, origin, token, java):
    creds = dict(username="demo-" + secrets.token_hex(6), password=secrets.token_urlsafe(24))
    users = []
    for client, account in [
        (owner, creds),
        (other, {**creds, "username": "second-" + secrets.token_hex(6)}),
    ]:
        request(client, "POST", "/api/auth/register", 201, json=account)
        login = request(client, "POST", "/api/auth/login", json=account).json()
        client.headers["X-CSRF-Token"] = login["csrf_token"]
        users.append(login["user"]["id"])
    thread, second = [request(owner, "POST", "/api/threads", 201).json()["id"] for _ in range(2)]
    path = "/api/stats/trend"
    params = dict(thread_id=thread)
    assert request(owner, "GET", "/api/stats", params=params).json()["trend_enabled"]
    request(other, "GET", path, 404, params=params, headers={"X-Owner-Id": users[0]})
    request(
        internal,
        "GET",
        "/internal/trends",
        404,
        params=dict(thread=thread, days=7),
        headers={"X-Owner-Id": users[1], "X-Analytics-Key": token},
    )
    request(owner, "GET", path, 422, params=dict(**params, days=31))
    empty = request(owner, "GET", path, params=params).json()
    assert (
        not empty["domains"]
        and len(empty["daily"]) == 7
        and not any(d["attempts"] for d in empty["daily"])
    )
    payload = dict(
        **params, question_id="demo-q-01-1", choice="A", submission_id="analytics-smoke-1"
    )
    check_migration_gate(db, owner, payload)
    receipt = request(owner, "POST", "/quiz/answer", json=payload).json()
    assert request(owner, "POST", "/quiz/answer", json=payload).json() == receipt
    assert (
        sum(d["attempts"] for d in request(owner, "GET", path, params=params).json()["daily"]) == 1
    )
    end = seed(db, thread)
    aggregates = {}
    for days in [7, 30]:
        res = request(owner, "GET", path, params=dict(**params, days=days))
        assert "no-store" in res.headers["cache-control"]
        verify(db, thread, end, days, res.json())
        aggregates[str(days)] = res.json()
    review = prepare_review(db, owner, other, internal, token, users)
    outlook = check_outlook(db, owner, other, internal, token, users)
    request(owner, "GET", "/api/ready")
    assert request(owner, "GET", "/api/review/outlook", params={"thread_id": review}).json()["dueNow"] == 6
    subprocess.run(
        ["node", "tests/browser_mysql_analytics.cjs"],
        cwd=ROOT,
        check=True,
        timeout=90,
        input=json.dumps(
            dict(**creds, origin=origin, thread=thread, second=second, review=review, outlook=outlook)
        ).encode(),
    )
    with db.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*),SUM(reps) FROM learner_review_cards WHERE thread_id=%s", (review,)
        )
        assert cur.fetchone() == (9, 14)
    remaining = request(owner, "GET", "/api/review/plan", params={"thread_id": review}).json()
    assert [item["id"] for item in remaining] == ["demo-q-02-2"]
    stale_review(db, owner, review, remaining[0])
    attribution_change(db, owner, review, second)
    verify_goals(db, owner, other, internal, token, users)
    verify_contention(db, owner, other, internal, token, users)
    print(
        "PASS plan ownership, exclusions, coverage, hidden answers, five FSRS updates and next batch"
    )
    # Discard the first receipt and deliberately stop its JVM before retry.
    fresh = request(owner, "POST", "/api/threads", 201).json()["id"]
    original = dict(expectedVersion=0, capacity=12, submissionId="restart-1")
    request(owner, "POST", "/api/review/goal", json=dict(original, thread_id=fresh))
    stop(java)
    request(owner, "GET", "/api/review/outlook", 503, params={"thread_id": review})
    request(owner, "GET", "/api/review/plan", 503, params={"thread_id": review})
    request(owner, "GET", path, 503, params=params)
    request(owner, "GET", "/api/stats", params=params)
    request(owner, "POST", "/quiz/answer", json={**payload, "submission_id": "analytics-smoke-2"})
    if output := os.getenv("QA_TREND_AGGREGATES"):
        with Path(output).open("x", encoding="utf8") as out:
            json.dump(aggregates, out, ensure_ascii=False, indent=2)
            out.write("\n")
    print("PASS reader, authorization, replay, boundaries, browser, outage and subsequent answer")
    return users[0], fresh, original


def run(work, db, settings, number, check=exercise, *, review=False, with_goals=False,
        shared_limit=False, rollout_port=None, standby_port=None, trend_fallback=False):
    rollout = rollout_port is not None
    if standby_port:
        assert rollout and standby_port != rollout_port
    python = [sys.executable, "-B"]
    java_port, web_port = port(), port()
    origin = f"http://127.0.0.1:{web_port}"
    app = work / "app"
    copy_application(ROOT, app)
    env = {
        k: os.environ[k]
        for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "JAVA_HOME", "LANG")
        if k in os.environ
    }
    env.update(
        PYTHONUTF8="1",
        PYTHON_DOTENV_DISABLED="1",
        MYSQL_PASSWORD="",
        REDIS_URL="redis://127.0.0.1:1",
        LLM_BASE_URL="http://127.0.0.1:1/v1",
        ENABLE_DENSE_RETRIEVAL="false",
        ENABLE_RERANKING="false",
        ENABLE_QUERY_REWRITE="false",
        CISP_PUBLIC_ORIGIN=origin,
    )
    subprocess.run(
        [*python, "scripts/prepare_demo.py", "--output-dir", str(work / "demo"),
         "--variants-per-topic", "5" if check is exercise else "2"],
        cwd=app,
        env=env,
        check=True,
    )
    shutil.copytree(work / "demo", app / "data")
    app_env = dict(
        env, DATABASE_URL=settings["DATABASE_URL"], CISP_DB_PATH=settings["CISP_DB_PATH"]
    )
    migrate(app_env, "d5e6f7a8b9c0")
    subprocess.run([*python, "scripts/import_to_db.py"], cwd=app, env=app_env, check=True)
    password = secrets.token_hex(24)
    goals = review and (check is exercise or with_goals)
    goal_password = secrets.token_hex(24)
    if goals:
        provision(db, work, number, goal_password,
                  connection_limit=3 if rollout else 2 if shared_limit else None)
    reader(db, work, number, password, review, goals, rollout=rollout)
    shared = dict(
        ANALYTICS_PORT=str(java_port),
        ANALYTICS_TOKEN=secrets.token_hex(24),
        ANALYTICS_REVIEW_ENABLED="true" if review else "false",
        ANALYTICS_GOALS_ENABLED="true" if goals else "false",
    )
    java_env = dict(
        env,
        **shared,
        ANALYTICS_DB_USER="trend_reader",
        ANALYTICS_DB_PASSWORD=password,
        ANALYTICS_GOAL_USER="goal_writer" if goals else "",
        ANALYTICS_GOAL_PASSWORD=goal_password if goals else "",
        ANALYTICS_JDBC_URL=f"jdbc:mysql://127.0.0.1:{number}/analytics_demo?sslMode=REQUIRED&connectionTimeZone=UTC",
    )
    if rollout:
        assert goals and not shared_limit and check is not exercise
        java_env.update(ANALYTICS_PEAK_INSTANCES="3", ANALYTICS_READ_CONNECTION_BUDGET="3",
                        ANALYTICS_GOAL_CONNECTION_BUDGET="3", ANALYTICS_ROLLOUT_ENABLED="true")
    if shared_limit:
        assert goals and check is not exercise
        java_env.update(ANALYTICS_PEAK_INSTANCES="2", ANALYTICS_READ_CONNECTION_BUDGET="4",
                        ANALYTICS_GOAL_CONNECTION_BUDGET="2")

    with ExitStack() as stack:

        def report_java_failure():
            if sys.exc_info()[0] is not None:
                log = (work / "java.log").read_text(encoding="utf8", errors="replace")
                classes = re.findall(r"\b(?:[a-zA-Z]+\.)+([A-Za-z]+(?:Exception|Error))\b", log)
                print("Java exception classes:", sorted(set(classes)))

        def launch(command, config, name):
            log = stack.enter_context((work / name).open("ab"))
            proc = subprocess.Popen(command, env=config, cwd=app, stdout=log, stderr=log)
            stack.callback(stop, proc)
            return proc

        def launch_java(number, jar=None, writer=None):
            settings = dict(java_env, ANALYTICS_PORT=str(number))
            if writer:
                settings.update(ANALYTICS_GOAL_USER=writer[0], ANALYTICS_GOAL_PASSWORD=writer[1])
            return launch(
                [
                    str(Path(env["JAVA_HOME"]) / "bin/java"),
                    "-jar",
                    str(jar or MODULE / "target/learning-analytics-1.0.0.jar"),
                ],
                settings,
                "java.log",
            )

        java = launch_java(java_port)
        stack.callback(report_java_failure)
        web = launch(
            [
                *python,
                "-m",
                "uvicorn",
                "server:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(web_port),
            ],
            {**app_env, **shared, "ANALYTICS_PORT": str(rollout_port or java_port),
             "ANALYTICS_TREND_FALLBACK": str(trend_fallback).lower(),
             "ANALYTICS_STANDBY_PORT": str(standby_port or "")},
            "web.log",
        )
        owner, other = [
            stack.enter_context(
                httpx.Client(
                    base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=20
                )
            )
            for _ in range(2)
        ]
        def connect_java(number, process):
            internal = stack.enter_context(
                httpx.Client(base_url=f"http://127.0.0.1:{number}", trust_env=False)
            )
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError("Java exited")
                try:
                    request(
                        internal,
                        "GET",
                        "/internal/trends",
                        403,
                        params=dict(thread="fake", days=7),
                        headers={"X-Owner-Id": "fake"},
                    )
                    break
                except httpx.TransportError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Spring startup timeout")
            return internal

        wait_ready(owner, web)
        internal = connect_java(java_port, java)
        token = shared["ANALYTICS_TOKEN"]
        if rollout:
            def spawn(jar=None, *, writer=None):
                address = port()
                proc = launch_java(address, jar, writer)
                return proc, connect_java(address, proc)

            def connect_account(role):
                credentials = {"goal_writer": goal_password, "trend_reader": password}
                return pymysql.connect(
                    host="127.0.0.1", port=number, user=role, password=credentials[role],
                    database="analytics_demo", ssl_ca=str(work / "mysql/ca.pem"),
                    ssl_verify_cert=True, ssl_verify_identity=False, connect_timeout=2,
                )

            return check(db, owner, other, internal, token, java, spawn, connect_account)
        if shared_limit:
            peer_port = port()
            peer = connect_java(peer_port, launch_java(peer_port))
            return check(db, owner, other, [internal, peer], origin, token, java)
        context = check(db, owner, other, internal, origin, token, java)
        if goals and check is exercise:
            # The original service has exited. New instances share only the database.
            one = launch_java(java_port)
            second_port = port()
            while second_port == java_port:
                second_port = port()
            two = launch_java(second_port)
            clients = [connect_java(java_port, one), connect_java(second_port, two)]
            verify_restart(db, clients, token, context)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="cisp-trend-") as tmp:
        with instance(Path(tmp)) as (db, env, number, version):
            print("isolated MySQL", version)
            run(Path(tmp), db, env, number, review=True)
