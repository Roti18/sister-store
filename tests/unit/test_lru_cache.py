"""FR-05, RSK-02: semantik LRU + lease absolut."""
import random
import threading
import time

import pytest

from distristore.chord.finger_table import NodeRef
from distristore.common.events import EventBus
from distristore.master.lru_cache import LRUCache

pytestmark = pytest.mark.unit
A, B = NodeRef(1, "h", 1), NodeRef(2, "h", 2)


def fid(i: int) -> str:
    return f"{i:040x}"


def test_lru_evicts_least_recent():
    c = LRUCache(3, 30)
    for k in "abc":
        c.put(k * 40, 0, A, k, 1)
    c.get("a" * 40)
    c.put("d" * 40, 0, A, "d", 1)
    assert c.get("b" * 40) is None and c.get("a" * 40) is not None and len(c) == 3


def test_capacity_1000():
    c = LRUCache(1000, 30)
    for i in range(1001):
        c.put(fid(i), 0, A, "f", 1)
    assert len(c) == 1000 and c.stats().evictions == 1 and c.get(fid(0)) is None


def test_lease_absolute(fake_clock):
    bus = EventBus()
    c = LRUCache(10, 30, clock=fake_clock, events=bus)
    c.put(fid(1), 0, A, "f", 1)
    fake_clock.advance(29.9)
    assert c.get(fid(1)) is not None  # hit TIDAK memperpanjang
    fake_clock.advance(0.1)
    assert c.get(fid(1)) is None
    assert c.stats().lease_expired == 1
    assert "cache.lease_expired" in [e["type"] for e in bus.recent()]


def test_invalidate_node_and_index():
    c = LRUCache(10, 30)
    for i in range(3):
        c.put(fid(i), 0, A, "f", 1)
    for i in range(3, 5):
        c.put(fid(i), 0, B, "f", 1)
    assert c.invalidate_node(1) == 3 and len(c) == 2 and c.check_index()


def test_upsert_moves_node_index():
    c = LRUCache(10, 30)
    c.put(fid(1), 0, A, "f", 1)
    c.put(fid(1), 0, B, "f", 1)
    assert c.check_index() and c.invalidate_node(1) == 0 and c.invalidate_node(2) == 1


def test_sweep_expired(fake_clock):
    c = LRUCache(10, 5, clock=fake_clock)
    c.put(fid(1), 0, A, "f", 1)
    fake_clock.advance(6)
    assert c.sweep_expired() == 1 and len(c) == 0 and c.check_index()


def test_capacity_never_exceeded_under_load():
    c = LRUCache(50, 30)
    errs = []

    def work(seed):
        r = random.Random(seed)
        try:
            for _ in range(20000):
                f, op = fid(r.randrange(200)), r.random()
                if op < 0.4:
                    c.put(f, 0, A if r.random() < .5 else B, "f", 1)
                elif op < 0.9:
                    c.get(f)
                else:
                    c.invalidate(f)
                assert len(c) <= 50
        except Exception as e:  # noqa: BLE001
            errs.append(e)

    ts = [threading.Thread(target=work, args=(i,)) for i in range(16)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs and len(c) <= 50 and c.check_index()


def test_hit_latency_p99_under_1ms():
    c = LRUCache(1000, 30)
    c.put(fid(1), 0, A, "f", 1)
    lat = []
    for _ in range(100_000):
        t = time.perf_counter()
        c.get(fid(1))
        lat.append(time.perf_counter() - t)
    lat.sort()
    assert lat[int(len(lat) * .99)] < 0.001
