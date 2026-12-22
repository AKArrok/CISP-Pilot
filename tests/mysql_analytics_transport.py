"""Paired loopback HTTP measurements with one isolated Spring and MySQL instance."""

import argparse
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import httpx

from tests.demo_replay import login
from tests.linux_runtime_smoke import request
from tests.mysql_analytics_e2e import run
from tests.mysql_analytics_mix import post_data
from tests.mysql_analytics_smoke import instance


def measure(out, db, client, other, internal, origin, token, java):
    thread = login(client)
    request(client, "POST", "/quiz/answer", json=post_data(thread, 1))
    owner = request(client, "GET", "/api/auth/me").json()["user"]["id"]
    url = str(internal.base_url.join("/internal/trends"))
    headers = {"X-Owner-Id": owner, "X-Analytics-Key": token}
    params = {"thread": thread, "days": 7}

    def new_client():
        return httpx.Client(
            timeout=httpx.Timeout(3.5, connect=0.5),
            trust_env=False,
            follow_redirects=False,
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=4),
        )

    def sample(shared):
        events = []

        def trace(event, info):
            if event == "connection.connect_tcp.started":
                events.append(event)

        start = time.perf_counter_ns()
        req = httpx.Request("GET", url, params=params, headers=headers, extensions={"trace": trace})
        if shared is None:
            with new_client() as fresh:
                response = fresh.send(req)
        else:
            response = shared.send(req)
        elapsed = time.perf_counter_ns() - start
        response.raise_for_status()
        return dict(ns=elapsed, tcp=len(events)), response.json()

    rows = []
    with new_client() as pool:
        _, reference = sample(None)
        assert sample(pool)[1] == reference
        assert sum(day["attempts"] for day in reference["daily"]) == 1
        for i in range(40):
            pair = {}
            for mode in ("fresh", "pool") if i % 2 == 0 else ("pool", "fresh"):
                pair[mode], value = sample(pool if mode == "pool" else None)
                assert value == reference
            rows.append(pair)
            out.write(json.dumps(pair) + "\n")
            out.flush()

    def stats(mode):
        times = sorted(row[mode]["ns"] for row in rows)
        return dict(
            tcp=sum(row[mode]["tcp"] for row in rows),
            p50=times[math.ceil(0.5 * len(rows)) - 1] / 1e6,
            p95=times[math.ceil(0.95 * len(rows)) - 1] / 1e6,
        )

    fresh, pooled = stats("fresh"), stats("pool")
    wins = sum(row["fresh"]["ns"] > row["pool"]["ns"] for row in rows)
    print(fresh, pooled, wins)
    assert pooled["tcp"] < fresh["tcp"] and pooled["p95"] < fresh["p95"] and wins > 20


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with (
        TemporaryDirectory(prefix="cisp-http-") as tmp,
        args.output.open("x", encoding="utf8") as out,
    ):
        with instance(Path(tmp)) as (db, env, number, version):
            run(Path(tmp), db, env, number, check=lambda *args: measure(out, *args))
