"""Optional read-only Spring analytics. Never forward cookies or accept an owner from the browser."""

from contextlib import nullcontext
from datetime import date, timedelta
from threading import BoundedSemaphore
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
import httpx
from pydantic import BaseModel, Field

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


def review_enabled():
    return config.ANALYTICS_REVIEW_ENABLED and config.ENABLE_FSRS_REVIEW and enabled()


def _fetch(request: Request, response: Response, user: dict, endpoint: str, **params) -> bytes:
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
            f"http://127.0.0.1:{config.ANALYTICS_PORT}/internal/{endpoint}",
            params=params,
            headers={"X-Owner-Id": user["id"], "X-Analytics-Key": config.ANALYTICS_TOKEN},
        )
        result = client.send(outbound)
        result.raise_for_status()
        return result.content
    except httpx.HTTPError:
        raise HTTPException(503, "学习服务暂时不可用") from None
    finally:
        _slots.release()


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
    try:
        body = _fetch(request, response, user, "trends", thread=thread_id, days=days)
        data = Trend.model_validate_json(body)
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
    except ValueError:
        raise HTTPException(503, "学习趋势暂时不可用") from None


Count = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]
Week = Annotated[list[Count], Field(min_length=7, max_length=7)]


class ReviewProjection(BaseModel):
    capacity: Count
    remaining: Week


class ReviewOutlook(BaseModel):
    start: date
    dueNow: Count
    arrivals: Week
    minimumDaily: Count
    limitingDay: date | None
    projections: list[ReviewProjection] = Field(min_length=3, max_length=4)

    def check_totals(self):
        capacities = {5, 10, 20, self.minimumDaily} - {0}
        if [p.capacity for p in self.projections] != sorted(capacities):
            raise ValueError("Invalid capacities")
        for p in self.projections:
            pending = self.dueNow
            for new, left in zip(self.arrivals, p.remaining, strict=True):
                pending = max(0, pending + new - p.capacity)
                if left != pending:
                    raise ValueError("Invalid daily balance")
            if (pending == 0) != (p.capacity >= self.minimumDaily):
                raise ValueError("Invalid clearance")
        if self.minimumDaily == 0:
            if self.limitingDay is not None or self.dueNow or any(self.arrivals):
                raise ValueError("Invalid empty week")
            return
        # Verify the witness for minimality: one less per day cannot clear this suffix.
        offset = (self.limitingDay - self.start).days if self.limitingDay else -1
        if not 0 <= offset < 7:
            raise ValueError("Invalid limiting day")
        needed = sum(self.arrivals[offset:]) + (self.dueNow if offset == 0 else 0)
        if needed <= (7 - offset) * (self.minimumDaily - 1):
            raise ValueError("Unsupported minimum")


@router.get("/api/review/outlook")
def review_outlook(
    request: Request,
    response: Response,
    thread_id: str = Query(min_length=1, max_length=64),
    user: dict = USER_DEPENDENCY,
) -> ReviewOutlook:
    require_thread(thread_id, user)
    if not review_enabled():
        raise HTTPException(503, "到期复习未启用")
    try:
        body = _fetch(request, response, user, "review/outlook", thread=thread_id)
        outlook = ReviewOutlook.model_validate_json(body)
        outlook.check_totals()
        return outlook
    except ValueError:
        raise HTTPException(503, "复习量预估暂时不可用") from None


class ReviewItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    due: float = Field(allow_inf_nan=False)
    domain: str = Field(min_length=1, max_length=32)
    overdueMinutes: int = Field(ge=0)
    lapses: int = Field(ge=0)


class ReviewPlan(BaseModel):
    items: list[ReviewItem] = Field(max_length=5)


class ReviewQuestion(ReviewItem):
    source: str
    stem: str
    options: dict[str, str]


@router.get("/api/review/plan")
def review_plan(
    request: Request,
    response: Response,
    thread_id: str = Query(min_length=1, max_length=64),
    order: Literal["balanced", "oldest", "mixed"] = "balanced",
    user: dict = USER_DEPENDENCY,
) -> list[ReviewQuestion]:
    require_thread(thread_id, user)
    if not review_enabled():
        raise HTTPException(503, "到期复习未启用")
    from quiz.selector import QuestionBank, _eligible

    body = _fetch(request, response, user, "review", thread=thread_id, order=order.upper())
    try:
        items = ReviewPlan.model_validate_json(body).items
        if len({item.id for item in items}) != len(items):
            raise ValueError("Duplicate review")
        result = []
        for item in items:
            question = QuestionBank.get().get_by_id(item.id)
            if question and _eligible([question]):
                result.append(
                    ReviewQuestion(
                        **item.model_dump(),
                        source=question["source"],
                        stem=question["stem"],
                        options=question["options"],
                    )
                )
        return result
    except ValueError:
        raise HTTPException(503, "到期复习暂时不可用") from None
