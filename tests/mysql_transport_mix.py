"""Compare the previous httpx.get and pooled send in one disposable app process."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests import mysql_analytics_e2e as harness
from tests.demo_replay import login
from tests.linux_runtime_smoke import copy_application, request
from tests.mysql_analytics_mix import batch
from tests.mysql_analytics_smoke import instance


def experiment_copy(source, app):
    copy_application(source, app)
    # The selector exists only in this temporary synthetic copy. Never expose it in server.py.
    path = app / "storage/trends_http.py"
    original = path.read_text("utf8")
    target = "result = client.send(outbound)"
    if original.count(target) != 1:
        raise RuntimeError("Recheck experiment against current source")
    path.write_text(
        original.replace(
            target,
            """if request.headers.get("X-Trial") == "fresh":
            result = httpx.get(
                f"http://127.0.0.1:{config.ANALYTICS_PORT}/internal/trends",
                params={"thread": thread_id, "days": days},
                headers={"X-Owner-Id": user["id"], "X-Analytics-Key": config.ANALYTICS_TOKEN},
                timeout=httpx.Timeout(3.5, connect=0.5),
                trust_env=False, follow_redirects=False,
            )
        else:
            result = client.send(outbound)""",
        ),
        encoding="utf8",
    )


def compare(out, db, client, *_):
    warm = login(client)
    modes = ["fresh", "pool"]
    threads = {m: request(client, "POST", "/api/threads", 201).json()["id"] for m in modes}
    with ThreadPoolExecutor(max_workers=6) as workers:
        for i, mode in enumerate(modes, 1):
            client.headers["X-Trial"] = mode
            assert batch(workers, db, client, warm, i, True, True)["valid"]
        for i in range(1, 49):
            for mode in modes if i % 2 else modes[::-1]:
                client.headers["X-Trial"] = mode
                row = batch(workers, db, client, threads[mode], i, True, True)
                out.write(json.dumps(dict(row, mode=mode), separators=(",", ":")) + "\n")
                out.flush()
                if not row["valid"]:
                    raise AssertionError("Failed concurrent batch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with (
        TemporaryDirectory(prefix="cisp-pair-") as tmp,
        args.output.open("x", encoding="utf8") as out,
    ):
        with (
            instance(Path(tmp)) as (db, env, number, _),
            patch.object(harness, "copy_application", experiment_copy),
        ):
            harness.run(Path(tmp), db, env, number, check=lambda *args: compare(out, *args))
