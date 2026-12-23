"""Values kept in memory: read once, never older than the last change."""

from __future__ import annotations

import asyncio
from collections import Counter
from types import SimpleNamespace

import pytest

from app.utils import cached_reads
from app.utils.cached_reads import CachedReads


class Source:
    """A database that answers slowly and counts the questions."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.reads: Counter[str] = Counter()
        self.broken = False

    async def read(self, key: str) -> str | None:
        self.reads[key] += 1
        if self.broken:
            raise OSError("the disk is gone")
        value = self.values.get(key)
        await asyncio.sleep(0.02)
        return value


async def test_questions_that_come_together_are_answered_by_one_read() -> None:
    source = Source()
    source.values = {"a": "один", "b": "два"}
    cache = CachedReads(source.read, limit=10)
    assert await asyncio.gather(*(cache.get(key) for key in "ab" * 50)) == ["один", "два"] * 50
    assert source.reads == {"a": 1, "b": 1}
    assert cache.known("a") == "один" and cache.known("c") is None


async def test_a_change_during_the_read_is_not_hidden_by_the_old_value() -> None:
    source = Source()
    source.values["a"] = "старое"
    cache = CachedReads(source.read, limit=10)
    first = asyncio.create_task(cache.get("a"))
    await asyncio.sleep(0.005)
    source.values["a"] = "новое"
    cache.forget("a")
    later = asyncio.create_task(cache.get("a"))
    assert await first == "старое", "asked before the change"
    assert await later == "новое" == await cache.get("a")
    assert source.reads["a"] == 2


async def test_forgetting_by_condition_reaches_what_is_being_read() -> None:
    source = Source()
    source.values = {"ann:1": "x", "ann:2": "x", "bob:1": "x"}
    cache = CachedReads(source.read, limit=10)
    await cache.get("ann:1")
    await cache.get("bob:1")
    reading = asyncio.create_task(cache.get("ann:2"))
    await asyncio.sleep(0.005)
    cache.forget_where(lambda key, _: key.startswith("ann"))
    await reading
    assert [cache.known(key) for key in ("ann:1", "ann:2", "bob:1")] == [None, None, "x"]


async def test_a_missing_value_and_an_error_are_not_remembered() -> None:
    source = Source()
    cache = CachedReads(source.read, limit=10)
    assert await cache.get("a") is None
    source.broken = True
    with pytest.raises(OSError):
        await cache.get("a")
    source.broken = False
    source.values["a"] = "появилось"
    assert await cache.get("a") == "появилось"


async def test_an_old_value_is_read_again(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1000.0
    monkeypatch.setattr(cached_reads, "time", SimpleNamespace(monotonic=lambda: now))
    source = Source()
    source.values["a"] = "x"
    cache = CachedReads(source.read, limit=10, seconds=60)
    await cache.get("a")
    now += 59
    await cache.get("a")
    assert source.reads["a"] == 1
    now += 2
    assert cache.known("a") is None
    await cache.get("a")
    assert source.reads["a"] == 2


async def test_only_the_last_used_values_are_kept() -> None:
    source = Source()
    source.values = {str(n): "x" for n in range(20)}
    cache = CachedReads(source.read, limit=5)
    for n in range(20):
        await cache.get(str(n))
    assert [n for n in range(20) if cache.known(str(n))] == [15, 16, 17, 18, 19]
