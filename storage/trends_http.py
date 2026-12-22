"""Optional read-only Spring analytics. Never forward cookies or accept an owner from the browser."""

from contextlib import nullcontext
from datetime import date, timedelta
from threading import BoundedSemaphore

from fastapi import APIRouter, HTTPException, Query, Request, Response
import httpx
from pydantic import BaseModel, Field, ValidationError

import config
from storage import db
from storage.http_auth import USER_DEPENDENCY, require_thread

router = APIRouter()
# Optional reports should not tie up every synchronous FastAPI worker during an outage.
_slots = BoundedSemaphore(4)


class Day(BaseModel):
    date: date
    attempts: int = Field(ge=0)
    correct: int = Field(ge=0)


class Subject(BaseModel):
    name: str = Field(max_length=32)
    attempts: int = Field(ge=1)
    correct: int = Field(ge=0)


class Trend(BaseModel):
    daily: list[Day] = Field(max_length=30)
    domains: list[Subject]


def client_scope():
    if not config.ANALYTICS_PORT:
        return nullcontext(None)
    return httpx.Client(
        timeout=httpx.Timeout(3.5, connect=0.5),
        trust_env=False,
        follow_redirects=False,
        limits=httpx.Limits(max_connections=4, max_keepalive_connections=4),
    )


def enabled() -> bool:
    return (
        config.ANALYTICS_PORT is not None
        and 0 < config.ANALYTICS_PORT < 65536
        and len(config.ANALYTICS_TOKEN.strip()) >= 32
        and db.backend() == "mysql"
    )


@router.get("/api/stats/trend")
def trend(
    request: Request,
    response: Response,
    thread_id: str = Query(min_length=1, max_length=64),
    days: int = 7,
    user: dict = USER_DEPENDENCY,
) -> Trend:
    require_thread(thread_id, user)
    if days not in (7, 30):
        raise HTTPException(422, "仅支持最近 7 天或 30 天")
    client = getattr(request.state, "trend_client", None)
    if not enabled() or client is None:
        raise HTTPException(503, "学习趋势未启用")
    response.headers["Cache-Control"] = "no-store"
    if not _slots.acquire(blocking=False):
        raise HTTPException(503, "学习趋势繁忙，请稍后重试")
    try:
        # Send a standalone request. Client.build_request would merge its cookie jar.
        outbound = httpx.Request(
            "GET",
            f"http://127.0.0.1:{config.ANALYTICS_PORT}/internal/trends",
            params={"thread": thread_id, "days": days},
            headers={"X-Owner-Id": user["id"], "X-Analytics-Key": config.ANALYTICS_TOKEN},
        )
        result = client.send(outbound)
        result.raise_for_status()
        data = Trend.model_validate_json(result.content)
        if (
            len(data.daily) != days
            or any(
                row.date - data.daily[0].date != timedelta(days=i)
                for i, row in enumerate(data.daily)
            )
            or len({d.name for d in data.domains}) != len(data.domains)
            or any(x.correct > x.attempts for x in [*data.daily, *data.domains])
            or sum(d.attempts for d in data.daily) != sum(d.attempts for d in data.domains)
            or sum(d.correct for d in data.daily) != sum(d.correct for d in data.domains)
        ):
            raise ValueError("Incomplete trend")
        return data
    except (httpx.HTTPError, ValidationError, ValueError):
        raise HTTPException(503, "学习趋势暂时不可用") from None
    finally:
        _slots.release()
