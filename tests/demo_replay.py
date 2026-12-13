"""Synthetic HTTP receipt benchmark. Run from the repository root, using a NEW work directory."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import time

import httpx

from tests.linux_runtime_smoke import copy_application, request, stop, wait_ready


def batch(client, payload, size):
    def call(_):
        start = time.perf_counter()
        response = request(client, "POST", "/quiz/answer", json=payload)
        return (time.perf_counter() - start) * 1000, response.json()

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(call, range(size)))
    elapsed = time.perf_counter() - start
    times = sorted(round(t, 3) for t, _ in results)
    return [receipt for _, receipt in results], {
        "ms": times, "p50": times[math.ceil(size * .50) - 1],
        "p95": times[math.ceil(size * .95) - 1], "rps": round(size / elapsed, 2)}


def login(client):
    credentials = {"username": "demo" + secrets.token_hex(6), "password": secrets.token_urlsafe(24)}
    request(client, "POST", "/api/auth/register", 201, json=credentials)
    token = request(client, "POST", "/api/auth/login", json=credentials).json()["csrf_token"]
    client.headers["X-CSRF-Token"] = token
    return request(client, "POST", "/api/threads", 201).json()["id"]


def main(work):
    root = Path(__file__).resolve().parents[1]
    if work.is_relative_to(root / "data"):
        raise ValueError("Use a separate working directory")
    work.mkdir(parents=True)
    app = work / "app"
    copy_application(root, app)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP") if k in os.environ}
    env.update(PYTHONUTF8="1", PYTHON_DOTENV_DISABLED="1", MYSQL_PASSWORD="", DATABASE_URL="",
               REDIS_URL="redis://127.0.0.1:1", LLM_BASE_URL="http://127.0.0.1:1/v1",
               ENABLE_DENSE_RETRIEVAL="false", ENABLE_RERANKING="false", CISP_PUBLIC_ORIGIN=origin)
    subprocess.run([sys.executable, "-B", "scripts/prepare_demo.py", "--output-dir", str(work / "demo")],
                   cwd=app, env=env, check=True, stdout=subprocess.DEVNULL)
    shutil.copytree(work / "demo", app / "data")
    database = app / "data/cisp_qa.db"
    env["CISP_DB_PATH"] = str(database)
    options = dict(base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=30)
    report, receipts = {}, []
    with httpx.Client(**options) as owner, httpx.Client(**options) as other, (work / "runtime.log").open("wb") as log:
        for phase in ("initial", "restart"):
            proc = subprocess.Popen([sys.executable, "-B", "-m", "uvicorn", "server:app",
                                     "--host", "127.0.0.1", "--port", str(port)],
                                    cwd=app, env=env, stdout=log, stderr=log)
            try:
                wait_ready(owner, proc)
                if phase == "initial":
                    payload = dict(thread_id=login(owner), question_id="demo-q-01-1",
                                   choice="A", submission_id="synthetic-replay")
                    login(other)
                for label, size in (("first", 4), ("warm", 40)):
                    rows, report[f"{phase}_{label}"] = batch(owner, payload, size)
                    receipts.extend(rows)
                request(other, "POST", "/quiz/answer", 404, json=payload)
            finally:
                stop(proc)
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as conn:
        attempts = conn.execute("SELECT count(*) FROM learner_attempts").fetchone()[0]
    if attempts != 1 or any(row != receipts[0] for row in receipts):
        raise RuntimeError("Replay did not preserve one attempt and one receipt")
    report.update(attempts=attempts, matching=len(receipts), denied=2)
    (work / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    main(parser.parse_args().work.resolve())
