"""Opt-in isolated MySQL 8 experiment. Never attach to an existing instance."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
import re
from statistics import median
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import pymysql

ROOT = Path(__file__).resolve().parents[1]


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def instance(work):
    with recovery_instance(work) as (db, env, number, version, _outage):
        yield db, env, number, version


@contextmanager
def recovery_instance(work):
    """The outage hook can only stop the subprocess launched in this fresh directory."""
    executable = shutil.which("mysqld")
    if not executable:
        raise RuntimeError("MySQL 8 server binary required")
    data = work / "mysql"
    data.mkdir()
    common = [executable, "--no-defaults", f"--datadir={data}", "--secure-file-priv=NULL"]
    pid_file = work / "mysql.pid"
    common.append(f"--pid-file={pid_file}")
    if os.name == "nt":
        # Keep the Popen handle on the database, not Windows' separate monitor.
        common.extend(["--console", "--no-monitor"])
    else:
        common.append(f"--socket={work}/test.sock")
    number = port()
    secret = secrets.token_hex(24)
    with (work / "mysql.log").open("xb") as log:
        subprocess.run([*common, "--initialize-insecure"], stdout=log, stderr=log, check=True)
        init = work / "bootstrap.sql"
        init.write_text(
            f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{secret}';\n", encoding="ascii"
        )
        command = [*common, "--bind-address=127.0.0.1", "--mysqlx=OFF",
                   "--skip-log-bin", f"--port={number}"]
        db = None

        def identify():
            with db.cursor() as cur:
                cur.execute("SELECT @@datadir, @@port, VERSION(), @@server_uuid")
                path, bound_port, version, uuid = cur.fetchone()
            if (Path(path).resolve() != data.resolve() or bound_port != number
                    or not version.startswith("8.") or server.poll() is not None):
                raise RuntimeError("Unexpected database")
            return version, uuid

        def connect():
            nonlocal db
            for _ in range(120):
                if server.poll() is not None:
                    raise RuntimeError("Isolated MySQL startup failed")
                if db is None:
                    if not (data / "ca.pem").exists():
                        time.sleep(.25)
                        continue
                    db = pymysql.connect(
                        host="127.0.0.1", port=number, user="root", password=secret, autocommit=True,
                        ssl_ca=str(data / "ca.pem"), ssl_verify_cert=True, ssl_verify_identity=False,
                        connect_timeout=1, defer_connect=True,
                    )
                try:
                    db.connect()
                    return identify()
                except pymysql.OperationalError:
                    if db.open:
                        db.close()
                    time.sleep(0.25)
            raise RuntimeError("Isolated MySQL did not become ready")

        @contextmanager
        def outage():
            nonlocal server
            if identify() != identity or int(pid_file.read_text("ascii").strip()) != server.pid:
                raise RuntimeError("Cannot verify disposable database")
            server.kill()
            server.wait(timeout=10)
            db.close()
            try:
                yield
            finally:
                # Keep the same port, data, TLS material and users. Never rerun bootstrap.sql.
                server = subprocess.Popen(command, stdout=log, stderr=log)
                if connect() != identity:
                    raise RuntimeError("Database identity changed after restart")
                with db.cursor() as cur:
                    cur.execute("USE analytics_demo")

        server = subprocess.Popen([*command, f"--init-file={init}"], stdout=log, stderr=log)
        try:
            identity = connect()
            with db.cursor() as cur:
                cur.execute(
                    "CREATE DATABASE analytics_demo CHARACTER SET utf8mb4 COLLATE utf8mb4_bin"
                )
                cur.execute("USE analytics_demo")
            url = f"mysql+pymysql://root:{secret}@127.0.0.1:{number}/analytics_demo?charset=utf8mb4&ssl_ca={data.as_posix()}/ca.pem&ssl_check_hostname=false"
            env = dict(
                os.environ,
                DATABASE_URL=url,
                PYTHON_DOTENV_DISABLED="1",
                CISP_DB_PATH=str(work / "unused.db"),
            )
            yield db, env, number, identity[0], outage
        finally:
            if db is not None and db.open:
                try:
                    identify()
                    with db.cursor() as cur:
                        cur.execute("SHUTDOWN")
                except (pymysql.Error, RuntimeError):
                    pass
                db.close()
            try:
                server.wait(timeout=8)
            except subprocess.TimeoutExpired:
                server.terminate()
                server.wait(timeout=10)


def migrate(env, revision):
    subprocess.run(
        [sys.executable, "-B", "-m", "alembic", "upgrade", revision], cwd=ROOT, env=env, check=True
    )


MODULE = ROOT / "learning-analytics"
DDL = MODULE / "mysql/001_attempt_window.sql"
SQL = MODULE / "src/main/resources/trend.sql"
INSERT = """INSERT INTO learner_attempts
(thread_id,question_id,question_source,domain,choice,correct,answered_at,attribution_status,profile_applied)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)"""


def insert_rows(cur, rows):
    cur.executemany(
        INSERT,
        [
            (tid, "synthetic", "demo", domain, "A", ok, ts, status, applied)
            for tid, domain, ok, ts, status, applied in rows
        ],
    )


ZONE = timezone(timedelta(hours=8))


def measure(cur, days, end):
    statement = re.sub(r":(\w+)", r"%(\1)s", SQL.read_text("utf8"))
    params = dict(start=end - days * 86400, end=end, thread="long", owner="owner")
    cur.execute("EXPLAIN ANALYZE " + statement, params)
    plan = cur.fetchone()[0]
    cur.execute(statement, params)
    expected = sorted(cur.fetchall())
    samples = []
    for _ in range(30):
        start = time.perf_counter_ns()
        cur.execute(statement, params)
        rows = cur.fetchall()
        samples.append(time.perf_counter_ns() - start)
        assert sorted(rows) == expected
    return dict(
        plan=plan.splitlines(),
        samples_ns=samples,
        p50_ms=median(samples) / 1e6,
        p95_ms=sorted(samples)[math.ceil(len(samples) * 0.95) - 1] / 1e6,
        count=sum(r[2] for r in expected),
        digest=sha256(str(expected).encode()).hexdigest(),
    )


def write_probe(db, cur, end):
    rows = [("write-probe", "A", i % 2, end - i, "confirmed", 1) for i in range(1000)]
    samples = []
    for _ in range(6):
        db.begin()
        try:
            start = time.perf_counter_ns()
            insert_rows(cur, rows)
            samples.append(time.perf_counter_ns() - start)
        finally:
            db.rollback()
    return samples[1:]


def precision(cur, end):
    insert_rows(cur, [("precision", "A", 1, x, "confirmed", 1) for x in (end - 1, end)])
    cur.execute(
        "SELECT COUNT(DISTINCT answered_at), SUM(answered_at < %s) FROM learner_attempts WHERE thread_id='precision'",
        (end,),
    )
    result = list(map(int, cur.fetchone()))
    cur.execute("DELETE FROM learner_attempts WHERE thread_id='precision'")
    return result


def benchmark(db):
    end = int(datetime(2026, 12, 23, tzinfo=ZONE).timestamp())
    results = {
        "query_sha256": sha256(SQL.read_bytes()).hexdigest(),
        "ddl_sha256": sha256(DDL.read_bytes()).hexdigest(),
    }
    with db.cursor() as cur:
        alter, index, _ = DDL.read_text("utf8").split(";")
        # Fresh Alembic installs create current ORM metadata. Recreate the previous type.
        cur.execute("ALTER TABLE learner_attempts MODIFY COLUMN answered_at FLOAT NOT NULL")
        results["float"] = precision(cur, end)
        assert results["float"][0] == 1
        cur.execute(alter)
        results["double"] = precision(cur, end)
        assert results["double"] == [2, 1]
        cur.execute("INSERT INTO users VALUES ('owner','fixture','unused',NOW())")
        cur.execute("INSERT INTO threads VALUES ('long','owner',NOW())")
        rows = [
            (
                "long" if i < 30000 else f"other-{i // 1000}",
                f"domain-{i % 10}",
                i % 3 != 0,
                end - 1 - (i % 365) * 86400,
                "probable" if i % 13 == 0 else "confirmed",
                int(i % 17 != 0),
            )
            for i in range(60000)
        ]
        insert_rows(cur, rows)
        for strategy in ("before", "after"):
            if strategy == "after":
                cur.execute(index)
            cur.execute("ANALYZE TABLE learner_attempts")
            cur.fetchall()
            runs = {str(n): measure(cur, n, end) for n in (7, 30)}
            runs["insert_1000_ns"] = write_probe(db, cur, end)
            results[strategy] = runs
        for n in (7, 30):
            assert results["before"][str(n)]["digest"] == results["after"][str(n)]["digest"]
            assert results["after"][str(n)]["count"] == sum(
                i % 365 < n and i % 13 != 0 and i % 17 != 0 for i in range(30000)
            )
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    with TemporaryDirectory(prefix="cisp-mysql-") as tmp:
        with instance(Path(tmp)) as (db, env, number, version):
            migrate(env, "d5e6f7a8b9c0")
            results = dict(mysql=version, **benchmark(db))
            with args.output.open("x", encoding="utf8") as out:
                json.dump(results, out, indent=2)
                out.write("\n")


if __name__ == "__main__":
    main()
