"""Optional, per-worker routing between two trusted loopback analytics listeners."""

from dataclasses import dataclass
from threading import Condition
from time import monotonic

import httpx

COOLDOWN_SECONDS = 2
FAILURE_WINDOW_SECONDS = 30


@dataclass(frozen=True)
class _Admission:
    port: int
    trends_only: bool = False


class Failover:
    """A new admission object prevents late failures from retiring a recovered peer."""

    def __init__(self, client, primary, standby, token, require_goals, *, trend_fallback=False):
        self.client = client
        self.token = token
        self.require_goals = require_goals
        self.trend_fallback = trend_fallback and require_goals
        self._retry_at = {primary: 0.0, standby: 0.0}
        self._active = None
        self._failures = {}
        self._checking = False
        self._condition = Condition()

    def _probe(self, port):
        probe = httpx.Request(
            "GET", f"http://127.0.0.1:{port}/internal/rollout/ready",
            headers={"X-Analytics-Key": self.token},
            # Leave time to return a 503 after the one-second JDBC checkout timeout.
            extensions={"timeout": httpx.Timeout(1.25, connect=0.5).as_dict()},
        )
        try:
            result = self.client.send(probe)
            if self.require_goals and result.headers.get("X-Analytics-Goals") != "true":
                return None
            status = result.json()
            if not isinstance(status, dict) or status.get("draining") is not False:
                return None
            if result.status_code == 200 and status.get("ready") is True:
                return _Admission(port)
            if (self.trend_fallback and result.status_code == 503 and status.get("ready") is False
                    and result.headers.get("X-Analytics-Trends") == "true"):
                return _Admission(port, trends_only=True)
        except (httpx.HTTPError, ValueError):
            return None
        return None

    def _choose(self, excluded):
        with self._condition:
            if self._checking:
                # During recovery everyone else can still use the current standby.
                if self._active is None:
                    self._condition.wait_for(lambda: not self._checking, timeout=3)
                return self._active
            now = monotonic()
            candidates = [p for p, retry in self._retry_at.items() if p != excluded and now >= retry]
            if not candidates:
                return self._active
            if self._active and self._active.trends_only:
                # A partial admission lasts only until the next full readiness check.
                self._active = None
            if self._active:
                if self._active.port == candidates[0]:
                    return self._active
                # Only probe the preferred listener. Keep serving on the admitted standby.
                candidates = candidates[:1]
            self._checking = True

        # The I/O must not hold the routing lock or a blocked primary stalls both paths.
        failed = []
        selected = None
        try:
            for port in candidates:
                candidate = self._probe(port)
                if candidate and not candidate.trends_only:
                    selected = candidate
                    break
                selected = selected or candidate
                failed.append(port)
        finally:
            with self._condition:
                # A partial primary must never replace an already healthy standby.
                if selected and (not selected.trends_only or self._active is None):
                    self._active = selected
                    self._failures.clear()
                # A slow second probe must not consume the first listener's cooldown.
                retry_at = monotonic() + COOLDOWN_SECONDS
                for port in failed:
                    self._retry_at[port] = retry_at
                self._checking = False
                self._condition.notify_all()
                active = self._active
        return active

    def _observe(self, admission, request, response):
        # Only fixed internal operations, never user IDs, query strings or request bodies.
        operation = (request.method, request.url.path)
        with self._condition:
            if self._active is not admission:
                return
            previous = self._failures.pop(operation, None)
            if response.status_code != 503 or response.headers.get("X-Analytics-Dependency") != "mysql":
                return
            now = monotonic()
            if previous is None or now - previous > FAILURE_WINDOW_SECONDS:
                self._failures[operation] = now
                return
            # Revalidate on the next call. Never replay this operation or infer peer health.
            self._active = None

    def send(self, request):
        excluded = None
        for _ in range(2):
            admission = self._choose(excluded)
            if admission is None or admission.port == excluded:
                break
            if admission.trends_only:
                path = request.url.raw_path.partition(b"?")[0]
                if request.method != "GET" or path != b"/internal/trends":
                    break
            excluded = admission.port
            outbound = httpx.Request(
                request.method, request.url.copy_with(port=admission.port),
                headers=[(k, v) for k, v in request.headers.items() if k != "host"],
                content=request.content,
            )
            try:
                response = self.client.send(outbound)
                draining = (response.status_code == 503
                            and response.headers.get("X-Analytics-Draining") == "true")
                if not draining and response.status_code not in (502, 504):
                    self._observe(admission, request, response)
                    return response
                safe = request.method == "GET"
            except httpx.PoolTimeout:
                raise
            except httpx.TransportError as exc:
                # Only a failed TCP connect proves no write was sent.
                safe = request.method == "GET" or isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout))
            with self._condition:
                if self._active is admission:
                    self._active = None
                    self._retry_at[admission.port] = monotonic() + COOLDOWN_SECONDS
            if not safe:
                break
        raise httpx.TransportError("Analytics unavailable", request=request)
