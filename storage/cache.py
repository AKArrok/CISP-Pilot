"""Redis 缓存层 — 仿 Dify 的 redis_client 单例包装。

- 连接不可达时自动降级为进程内 dict 缓存（功能可用、无跨进程共享）
- 提供 JSON 读写（带 TTL）与固定窗口限流
"""
from __future__ import annotations

import json
import logging
import threading
import time

import config

logger = logging.getLogger(__name__)

_client = None
_live = False  # True = 真 Redis；False = 内存降级
_mem_store: dict[str, tuple[float | None, bytes]] = {}
_MEM_MAX_ENTRIES = 50_000
_lock = threading.Lock()
_counter_lock = threading.Lock()
_mem_lock = threading.Lock()


def _init():
    global _client, _live
    with _lock:
        if _client is not None:
            return _client
        try:
            import redis as redis_lib
            client = redis_lib.Redis.from_url(
                config.REDIS_URL, socket_connect_timeout=2, socket_timeout=2,
                decode_responses=False,
            )
            client.ping()
            _client, _live = client, True
            logger.info("缓存层: Redis (%s)", config.REDIS_URL)
        except Exception:
            _client, _live = _MemClient(), False
            logger.warning("Redis 不可达，缓存降级为进程内存（功能不受影响，仅无跨进程共享）")
    return _client


class _MemClient:
    """进程内降级实现，接口对齐 redis-py 的子集，带最大容量淘汰避免 OOM。"""

    def __init__(self, max_entries: int = _MEM_MAX_ENTRIES):
        self._data = _mem_store
        self._sweep_at = 0.0
        self._max_entries = max(1, max_entries)

    def _evict_if_full(self, key: str) -> None:
        if key not in self._data and len(self._data) >= self._max_entries:
            oldest = next(iter(self._data))
            del self._data[oldest]

    def _lookup(self, key: str, now: float):
        item = self._data.get(key)
        if item and item[0] is not None and item[0] <= now:
            del self._data[key]
            return None
        return item

    def _sweep(self, now: float) -> None:
        # Reads always enforce their key's deadline. Reclaim untouched keys on writes.
        if now >= self._sweep_at:
            for key in [k for k, (exp, _) in self._data.items() if exp is not None and exp <= now]:
                del self._data[key]
            self._sweep_at = now + 30

    def set(self, key: str, value: bytes, ex: int | None = None) -> None:
        with _mem_lock:
            now = time.time()
            self._sweep(now)
            self._evict_if_full(key)
            # Re-insert to refresh insertion-order recency in plain dict.
            self._data.pop(key, None)
            self._data[key] = (now + ex if ex is not None else None, value)

    def get(self, key: str) -> bytes | None:
        with _mem_lock:
            item = self._lookup(key, time.time())
            if item is None:
                return None
            self._data.pop(key, None)
            self._data[key] = item
            return item[1]

    def delete(self, *keys: str) -> None:
        with _mem_lock:
            for k in keys:
                self._data.pop(k, None)

    def incr(self, key: str) -> int:
        with _mem_lock:
            now = time.time()
            self._sweep(now)
            self._evict_if_full(key)
            exp, val = self._lookup(key, now) or (None, b"0")
            n = int(val) + 1
            self._data.pop(key, None)
            self._data[key] = (exp, str(n).encode())
            return n

    def expire(self, key: str, seconds: int) -> None:
        with _mem_lock:
            now = time.time()
            item = self._lookup(key, now)
            if item:
                self._data[key] = (now + seconds, item[1])

    def ping(self) -> bool:
        return True


# ── 对外接口 ────────────────────────────────────────────────────────────

def get_json(key: str):
    """读 JSON 值，缺失/过期/损坏返回 None。"""
    raw = _init().get(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def set_json(key: str, value, ttl: int | None = None) -> None:
    _init().set(key, json.dumps(value, ensure_ascii=False).encode(), ex=ttl)


def delete_keys(*keys: str) -> None:
    if keys:
        _init().delete(*keys)


def is_live() -> bool:
    _init()
    return _live


def rate_limit(key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
    """固定窗口限流：返回 (是否放行, 窗口内已计数)。"""
    client = _init()
    if isinstance(client, _MemClient):
        with _counter_lock:
            n = client.incr(key)
            if n == 1:
                client.expire(key, window_seconds)
    else:
        # One Redis operation keeps increment and initial expiry atomic across workers.
        n = int(client.eval(
            "local n = redis.call('INCR', KEYS[1]); "
            "if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end; return n",
            1, key, window_seconds,
        ))
    return n <= limit, n
