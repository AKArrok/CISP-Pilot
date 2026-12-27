"""Three Spring instances sharing two capped accounts on one disposable MySQL."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pymysql

from tests.linux_runtime_smoke import request, stop
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_smoke import MODULE, instance
from tests.mysql_goal_resilience import JAVA, WAITERS, rows, setup, wait_for

READY = "/internal/rollout/ready"
DRAIN = "/internal/rollout/drain"


@contextmanager
def traffic_switch(address=0):
    """A test-only stable address. Forward each request exactly once to the selected local port."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if not self.path.startswith("/internal/") or not self.server.target:
                self.send_error(503)
                return
            port = self.server.target
            self.server.calls.append((self.command, self.path.split("?")[0]))
            headers = {k: self.headers[k] for k in ("X-Analytics-Key", "X-Owner-Id", "Content-Type")
                       if k in self.headers}
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            upstream = HTTPConnection("127.0.0.1", port, timeout=4)
            try:
                upstream.request(self.command, self.path, body=body, headers=headers)
                result = upstream.getresponse()
                payload = result.read()
                if self.command == "POST" and self.server.lose_receipt:
                    self.server.lost_status = result.status
                    self.close_connection = True
                    return
                self.send_response(result.status)
                for name in ("X-Analytics-Goals", "X-Analytics-Draining", "X-Analytics-Dependency",
                             "X-Analytics-Trends"):
                    if name in result.headers:
                        self.send_header(name, result.headers[name])
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload)
            finally:
                upstream.close()

        do_POST = do_GET

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", address), Handler) as switch:
        switch.target = None
        switch.calls = []
        switch.lose_receipt = False
        worker = Thread(target=switch.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        try:
            yield switch
        finally:
            switch.shutdown()
            worker.join()


def exercise(report, previous, switch, db, owner, reader, a, token, process_a, spawn, connect_account):
    switch.target = a.base_url.port
    thread, user, ref = setup(db, owner, reader)
    auth = {"X-Analytics-Key": token}
    private = dict(headers={**auth, "X-Owner-Id": user}, params={"thread": thread})
    body = dict(expectedVersion=1, capacity=12, submissionId="handoff")

    def sessions():
        with db.cursor() as cur:
            cur.execute("SELECT PROCESSLIST_USER,COUNT(*) FROM performance_schema.threads "
                        "WHERE PROCESSLIST_USER IN ('goal_writer','trend_reader') GROUP BY 1")
            counts = dict(cur.fetchall())
            return [counts.get(k, 0) for k in ("trend_reader", "goal_writer")]

    def trend(client):
        result = request(client, "GET", "/internal/trends", headers=private["headers"],
                         params={"thread": thread, "days": 7})
        assert result.json() == ref["trend"]

    def history(client, version):
        page = request(client, "GET", JAVA + "/history", **private).json()
        assert [item["version"] for item in page["items"]] == list(range(version, 0, -1))

    def waiting():
        with db.cursor() as cur:
            cur.execute(WAITERS)
            return len(cur.fetchall()) == 1

    proc_b, b = spawn(previous)
    history(b, 1)
    report["steady"] = sessions()
    assert report["steady"] == [2, 2]
    with connect_account("goal_writer"):
        proc_c, c = spawn()
        trend(c)
        for node in (a, b):
            trend(node)
            history(node, 1)
        report["blocked"] = dict(
            sessions=sessions(), readiness=c.get(READY, headers=auth).status_code,
            save=c.post(JAVA, json=body, **private).status_code,
        )
        print("Overlapping with occupied writer slot", report["blocked"])
        assert report["blocked"] == dict(sessions=[3, 3], readiness=503, save=503)
    request(c, "GET", READY, 403)
    request(c, "POST", DRAIN, 403, headers={"X-Analytics-Key": "invalid"})

    def ready(client):
        result = client.get(READY, headers=auth)
        assert result.status_code in (200, 503)
        return result.status_code == 200 and result.json()["ready"]

    wait_for(lambda: ready(c), timeout=10)
    assert ready(a)
    for node in (a, b, c):
        trend(node)
        history(node, 1)
    report["overlap"] = sessions()
    assert report["overlap"] == [3, 3]
    for role in ("goal_writer", "trend_reader"):
        try:
            with connect_account(role):
                raise AssertionError("MySQL accepted an excess connection")
        except pymysql.Error as exc:
            assert exc.args[0] in (1203, 1226), exc.args[0]
            report[role] = exc.args[0]

    # Keep a transaction in flight on the retiring node. New traffic goes to B and C.
    with ThreadPoolExecutor(max_workers=2) as executor:
        db.begin()
        try:
            with db.cursor() as cur:
                cur.execute("SELECT id FROM qa_goal_gate WHERE id=1 FOR UPDATE")
                assert cur.fetchone() == (1,)
            pending = executor.submit(reader.post, "/api/review/goal",
                                      json=dict(body, thread_id=thread))
            wait_for(waiting)
            switch.target = c.base_url.port
            draining = request(a, "POST", DRAIN, headers=auth).json()
            report["draining"] = draining
            assert draining == {"ready": False, "draining": True, "inFlight": 1}
            assert request(a, "GET", READY, 503, headers=auth).json() == draining
            rejection = request(a, "POST", JAVA, 503, json=body, **private)
            assert rejection.headers["Retry-After"] == "1"
            assert rejection.headers["X-Analytics-Draining"] == "true"
            for node in (b, c):
                trend(node)
                history(node, 1)
            public = request(reader, "GET", "/api/stats/trend", params={"thread_id": thread})
            assert public.json() == ref["trend"]
            report["public_trend_during_drain"] = public.status_code
            assert waiting()
        finally:
            db.rollback()
        receipt = pending.result()
        assert receipt.status_code == 200 and receipt.json() == dict(version=2, capacity=12)
    report["drained"] = request(a, "POST", DRAIN, headers=auth).json()
    assert report["drained"] == dict(draining, inFlight=0)
    stop(process_a)
    wait_for(lambda: sessions() == [2, 2], timeout=8)
    report["retired"] = sessions()
    for node in (c, b):
        assert request(node, "POST", JAVA, json=body, **private).json() == receipt.json()
        request(node, "POST", JAVA, 409, json=dict(body, submissionId="stale"), **private)
        history(node, 2)
        trend(node)
    last = dict(expectedVersion=2, capacity=14, submissionId="after")
    saved = request(reader, "POST", "/api/review/goal", json=dict(last, thread_id=thread))
    assert saved.json() == dict(version=3, capacity=14)
    report["public_save_after_retirement"] = saved.status_code
    history(b, 3)
    with db.cursor() as cur:
        report["versions"] = sorted(rows(cur, [thread]))
    assert report["versions"] == [[1, 10, "saved"], [2, 12, "handoff"], [3, 14, "after"]]
    assert proc_b.poll() is None and proc_c.poll() is None
    print("PASS rolling handoff, admission, drain, replay and both MySQL caps")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--previous-jar", type=Path)
    args = parser.parse_args()
    jar = MODULE / "target/learning-analytics-1.0.0.jar"
    previous = (args.previous_jar or jar).resolve()
    report = {key: sha256(p.read_bytes()).hexdigest() for key, p in (
        ("current_jar", jar), ("peer_jar", previous), ("script", Path(__file__)))}
    with args.output.open("x", encoding="utf8") as out:
        try:
            with TemporaryDirectory(prefix="cisp-rollout-") as tmp:
                with instance(Path(tmp)) as (db, env, port, version), traffic_switch() as switch:
                    report["mysql"] = version
                    run(Path(tmp), db, env, port, check=partial(exercise, report, previous, switch),
                        review=True, with_goals=True, rollout_port=switch.server_port)
        finally:
            json.dump(report, out, indent=2)
            out.write("\n")
