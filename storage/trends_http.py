"""Optional Spring analytics and goals. Never forward cookies or accept an owner from the browser."""

from contextlib import contextmanager, nullcontext
from datetime import date, timedelta
from itertools import pairwise
from threading import BoundedSemaphore
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
import httpx
from pydantic import BaseModel, Field

import config
from storage import db
from storage.analytics_failover import Failover
from storage.http_auth import USER_DEPENDENCY, WRITE_DEPENDENCY, require_thread

router = APIRouter()
MAX_GOAL_CAPACITY = 10_000
# Optional reports should not tie up every synchronous FastAPI worker during an outage.
# Multi-worker deployments should size ANALYTICS_MAX_IN_FLIGHT / ANALYTICS_GOAL_MAX_IN_FLIGHT
# per worker so total in-flight requests across workers align with the Spring JDBC pools.
_slots = BoundedSemaphore(config.ANALYTICS_MAX_IN_FLIGHT)
# Saves and history share the goal pool. Keep capacity for independent reads.
_goal_slots = BoundedSemaphore(config.ANALYTICS_GOAL_MAX_IN_FLIGHT)
_read_waiters = BoundedSemaphore(2)


def _unavailable():
    return HTTPException(503, "学习服务暂时繁忙，请稍后重试", headers={
        "Retry-After": "1", "Cache-Control": "no-store",
    })


@contextmanager
def _reserve(slots, *, allow_read_wait=False):
    if not slots.acquire(blocking=False):
        if not allow_read_wait:
            raise _unavailable()
        # A single page requests trend, plan and outlook together. Bound both
        # the number of waiting FastAPI workers and how long they can wait.
        with _reserve(_read_waiters):
            if not slots.acquire(timeout=0.25):
                raise _unavailable()
    try:
        yield
    finally:
        slots.release()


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


@contextmanager
def client_scope():
    if not config.ANALYTICS_PORT:
        yield None
        return
    with httpx.Client(
        timeout=httpx.Timeout(3.5, connect=0.5),
        trust_env=False,
        follow_redirects=False,
        limits=httpx.Limits(max_connections=config.ANALYTICS_MAX_IN_FLIGHT,
                            max_keepalive_connections=config.ANALYTICS_MAX_IN_FLIGHT),
    ) as client:
        if config.ANALYTICS_STANDBY_PORT:
            yield Failover(client, config.ANALYTICS_PORT, config.ANALYTICS_STANDBY_PORT,
                           config.ANALYTICS_TOKEN, config.ANALYTICS_GOALS_ENABLED,
                           trend_fallback=config.ANALYTICS_TREND_FALLBACK)
        else:
            yield client


def enabled() -> bool:
    return (
        config.ANALYTICS_PORT is not None
        and 0 < config.ANALYTICS_PORT < 65536
        and len(config.ANALYTICS_TOKEN.strip()) >= 32
        and db.backend() == "mysql"
    )


def review_enabled():
    return config.ANALYTICS_REVIEW_ENABLED and config.ENABLE_FSRS_REVIEW and enabled()


def _fetch(request: Request, response: Response, user: dict, endpoint: str, *, change=None, **params) -> bytes:
    response.headers["Cache-Control"] = "no-store"
    client = getattr(request.state, "trend_client", None)
    if not enabled() or client is None:
        raise HTTPException(503, "学习趋势未启用")
    goal = endpoint in {"review/goal", "review/goal/history"}
    with (_reserve(_goal_slots) if goal else nullcontext()), _reserve(_slots, allow_read_wait=not goal):
        # Send a standalone request. Client.build_request would merge its cookie jar.
        outbound = httpx.Request(
            "GET" if change is None else "POST",
            f"http://127.0.0.1:{config.ANALYTICS_PORT}/internal/{endpoint}",
            params=params,
            json=change,
            headers={"X-Owner-Id": user["id"], "X-Analytics-Key": config.ANALYTICS_TOKEN},
        )
        try:
            result = client.send(outbound)
            if change is not None and result.status_code == 409:
                raise HTTPException(409, "目标版本或提交号冲突，请刷新后确认。")
            if result.status_code == 404:
                raise HTTPException(404, "学习记录或目标未找到")
            if result.status_code == 400:
                raise HTTPException(400, "学习分析请求参数无效")
            result.raise_for_status()
            return result.content
        except httpx.HTTPError:
            raise _unavailable() from None


@router.get("/api/stats/trend")
def trend(
    request: Request,
    response: Response,
    thread_id: str = Query(min_length=1, max_length=64),
    days: int = 7,
    user: dict = USER_DEPENDENCY,
) -> Trend:
    response.headers["Cache-Control"] = "no-store"
    require_thread(thread_id, user)
    if days not in (7, 30):
        raise HTTPException(422, "仅支持最近 7 天或 30 天")
    if not enabled():
        raise HTTPException(503, "学习趋势未启用")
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


class ReviewGoal(BaseModel):
    version: int = Field(strict=True, ge=0, le=2**31 - 1)
    capacity: int = Field(strict=True, ge=0, le=MAX_GOAL_CAPACITY)


class GoalRevision(ReviewGoal):
    version: int = Field(strict=True, ge=1, le=2**31 - 1)
    changedAt: int = Field(strict=True, ge=0, le=2**32 - 1)


class GoalHistory(BaseModel):
    items: list[GoalRevision] = Field(max_length=5)
    nextBefore: int | None


@router.get("/api/review/goal/history")
def goal_history(
    request: Request,
    response: Response,
    thread_id: str = Query(min_length=1, max_length=36),
    before: int | None = Query(default=None, ge=1, lt=2**31),
    user: dict = USER_DEPENDENCY,
) -> GoalHistory:
    response.headers["Cache-Control"] = "no-store"
    require_thread(thread_id, user)
    if not review_enabled() or not config.ANALYTICS_GOALS_ENABLED:
        raise HTTPException(503, "每日目标未启用")
    params = {"thread": thread_id}
    if before is not None:
        params["before"] = before
    body = _fetch(request, response, user, "review/goal/history", **params)
    try:
        page = GoalHistory.model_validate_json(body)
        versions = [row.version for row in page.items]
        if versions and (
            versions[0] >= (before or 2**31)
            or any(a - b != 1 for a, b in pairwise(versions))
        ):
            raise ValueError("Invalid history order")
        cursor = versions[-1] if versions and versions[-1] > 1 else None
        if cursor != page.nextBefore or (cursor and len(versions) != 5):
            raise ValueError("Invalid cursor")
        return page
    except ValueError:
        raise HTTPException(503, "目标历史暂时不可用") from None


class GoalChange(BaseModel):
    thread_id: str = Field(min_length=1, max_length=36)
    expectedVersion: int = Field(strict=True, ge=0, lt=2**31 - 1)
    capacity: int = Field(strict=True, ge=0, le=MAX_GOAL_CAPACITY)
    submissionId: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")


@router.post("/api/review/goal")
def save_review_goal(
    update: GoalChange, request: Request, response: Response, user: dict = WRITE_DEPENDENCY,
) -> ReviewGoal:
    response.headers["Cache-Control"] = "no-store"
    require_thread(update.thread_id, user)
    if not review_enabled() or not config.ANALYTICS_GOALS_ENABLED:
        raise HTTPException(503, "每日目标未启用")
    body = _fetch(request, response, user, "review/goal", thread=update.thread_id,
                  change=update.model_dump(exclude={"thread_id"}))
    try:
        saved = ReviewGoal.model_validate_json(body)
        if saved.version != update.expectedVersion + 1 or saved.capacity != update.capacity:
            raise ValueError("Mismatched receipt")
        return saved
    except ValueError:
        raise HTTPException(503, "无法确认每日目标，请使用原请求重试。") from None


class ReviewOutlook(BaseModel):
    start: date
    dueNow: Count
    arrivals: Week
    minimumDaily: Count
    limitingDay: date | None
    projections: list[ReviewProjection] = Field(min_length=3, max_length=5)
    goal: ReviewGoal | None = None

    def check_totals(self):
        capacities = {5, 10, 20, self.minimumDaily} - {0}
        if self.goal and self.goal.capacity:
            if not self.goal.version:
                raise ValueError("Unversioned goal")
            capacities.add(self.goal.capacity)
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
    response.headers["Cache-Control"] = "no-store"
    require_thread(thread_id, user)
    if not review_enabled():
        raise HTTPException(503, "到期复习未启用")
    try:
        body = _fetch(request, response, user, "review/outlook", thread=thread_id)
        outlook = ReviewOutlook.model_validate_json(body)
        outlook.check_totals()
        if not config.ANALYTICS_GOALS_ENABLED:
            outlook.goal = None
            outlook.projections = [
                p for p in outlook.projections if p.capacity in (5, 10, 20, outlook.minimumDaily)
            ]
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
    response.headers["Cache-Control"] = "no-store"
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
