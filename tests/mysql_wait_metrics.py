"""Test-only ASGI/SQLAlchemy instrumentation. Installed in a disposable app copy."""

from collections import Counter
from contextvars import ContextVar
from time import perf_counter_ns

import anyio
from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine

current = ContextVar("wait_metrics", default=None)
legacy = ContextVar("legacy", default=False)


def legacy_schema_status(db):
    # Frozen equivalent of 067ed4c. Installed only in the temporary probe process.
    engine = db.get_engine()
    revisions = []
    if "alembic_version" in inspect(engine).get_table_names():
        with engine.connect() as conn:
            revisions = sorted(
                r[0] for r in conn.execute(text("select version_num from alembic_version"))
            )
    return dict(
        database_backend=db.backend(),
        expected_revision=db.SCHEMA_HEAD,
        current_revisions=revisions,
        migration_current=revisions == [db.SCHEMA_HEAD],
    )


class Timings:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] not in {"/quiz/answer", "/api/stats/trend"}:
            return await self.app(scope, receive, send)
        metrics = Counter()
        token = current.set(metrics)
        choice = legacy.set((b"x-probe-schema", b"legacy") in scope["headers"])
        start = perf_counter_ns()

        async def timed_send(message):
            if message["type"] == "http.response.start":
                metrics["server"] = perf_counter_ns() - start
                for key, value in metrics.items():
                    message["headers"].append((f"x-probe-{key}".encode(), str(value).encode()))
            await send(message)

        try:
            await self.app(scope, receive, timed_send)
        finally:
            current.reset(token)
            legacy.reset(choice)


def install(app):
    from storage import db

    candidate = db.schema_status
    db.schema_status = lambda: legacy_schema_status(db) if legacy.get() else candidate()
    original = anyio.to_thread.run_sync

    async def timed_run(fn, *args, **kwargs):
        metrics = current.get()
        if metrics is None:
            return await original(fn, *args, **kwargs)
        start = perf_counter_ns()
        limiter = anyio.to_thread.current_default_thread_limiter()
        if limiter.borrowed_tokens >= limiter.total_tokens:
            metrics["saturated"] += 1

        def invoke():
            entered = perf_counter_ns()
            metrics["dispatch"] += entered - start
            metrics["jobs"] += 1
            try:
                return fn(*args)
            finally:
                name = getattr(getattr(fn, "func", fn), "__name__", "")
                key = {
                    "_readiness_payload": "ready",
                    "require_user": "auth",
                    "require_csrf": "csrf",
                    "quiz_answer": "answer",
                }.get(name)
                if key:
                    metrics[key] += perf_counter_ns() - entered

        return await original(invoke, **kwargs)

    anyio.to_thread.run_sync = timed_run
    app.add_middleware(Timings)

    @event.listens_for(Engine, "before_cursor_execute")
    def before(conn, cursor, statement, params, context, many):
        if current.get() is not None:
            context.probe_started = perf_counter_ns()

    @event.listens_for(Engine, "after_cursor_execute")
    def after(conn, cursor, statement, params, context, many):
        metrics = current.get()
        if metrics is None:
            return
        elapsed = perf_counter_ns() - context.probe_started
        metrics["sql"] += elapsed
        metrics["queries"] += 1
        sql = statement.upper()
        if "FOR UPDATE" in sql:
            metrics["locking"] += elapsed
            metrics["locks"] += 1
        if sql.startswith("SHOW FULL TABLES") or "INFORMATION_SCHEMA.TABLES" in sql:
            metrics["catalog"] += elapsed
            metrics["listed" if sql.startswith("SHOW FULL TABLES") else "targeted"] += 1
