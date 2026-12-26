"""The Redis fallback must retain a counter's original fixed-window expiry."""
from concurrent.futures import ThreadPoolExecutor

from storage import cache


def test_concurrent_counters_and_expiring_writes(monkeypatch):
    client = cache._MemClient()
    client._data = {}
    monkeypatch.setattr(cache, "_client", client)

    def use_cache(i):
        key = f"item-{i}"
        client.set(key, b"v", ex=120)
        assert client.get(key) == b"v"
        client.delete(key)
        assert client.get(key) is None
        return cache.rate_limit("shared", 20, 120)

    with ThreadPoolExecutor(8) as pool:
        values = list(pool.map(use_cache, range(500)))
    assert sum(ok for ok, _ in values) == 20
    assert sorted(n for _, n in values) == list(range(1, 501))


def test_never_revive_an_expired_key(monkeypatch):
    client = cache._MemClient()
    client._data = {}
    clock = [100]
    monkeypatch.setattr(cache.time, "time", lambda: clock[0])
    client.set("first", b"1", ex=5)
    client.set("second", b"2", ex=5)
    clock[0] += 5
    client.expire("first", 90)
    assert client.get("first") is None
    assert client.get("second") is None


def test_hot_read_does_not_scan_other_keys():
    class NoScan(dict):
        def items(self):
            raise AssertionError("full scan during read")

    client = cache._MemClient()
    client._data = NoScan({"x": (None, b"ok")})
    assert client.get("x") == b"ok"


def test_periodic_cleanup_and_renewal(monkeypatch):
    client = cache._MemClient()
    client._data = {}
    clock = [100]
    monkeypatch.setattr(cache.time, "time", lambda: clock[0])
    client.set("old", b"old", ex=1)
    client.set("kept", b"before", ex=1)
    client.set("kept", b"after", ex=120)
    clock[0] += 60
    client.set("new", b"new")
    assert "old" not in client._data and client.get("kept") == b"after"


def test_memory_counter_recovers_after_its_original_window(monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr(cache.time, "time", lambda: clock["now"])
    monkeypatch.setattr(cache, "_mem_store", {})
    monkeypatch.setattr(cache, "_client", cache._MemClient())
    assert cache.rate_limit("window", 2, 60) == (True, 1)
    clock["now"] = 130.0
    assert cache.rate_limit("window", 2, 60) == (True, 2)
    assert cache.rate_limit("window", 2, 60) == (False, 3)
    clock["now"] = 161.0
    assert cache.rate_limit("window", 2, 60) == (True, 1)


def test_memory_increment_keeps_persistent_keys_persistent(monkeypatch):
    monkeypatch.setattr(cache, "_mem_store", {})
    client = cache._MemClient()
    assert client.incr("persistent") == 1
    assert client.incr("persistent") == 2
    assert client._data["persistent"][0] is None


def test_memory_cache_bounds_entries_with_lru_eviction(monkeypatch):
    monkeypatch.setattr(cache, "_mem_store", {})
    client = cache._MemClient(max_entries=3)
    client.set("a", b"1")
    client.set("b", b"2")
    client.set("c", b"3")
    # Reading "a" refreshes its recency so "b" becomes the eviction target.
    assert client.get("a") == b"1"
    client.set("d", b"4")
    assert len(client._data) == 3
    assert client.get("b") is None
    assert client.get("a") == b"1"
    assert client.get("c") == b"3"
    assert client.get("d") == b"4"

