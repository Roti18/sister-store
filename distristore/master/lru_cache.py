"""LRU Cache + Lease absolut (FR-05, RSK-02). Meng-cache lokasi (file_id -> node), bukan isi berkas."""
from __future__ import annotations

import collections
import threading
import time
from dataclasses import dataclass
from typing import Callable, Protocol

from ..chord.finger_table import NodeRef
from ..common.events import EventBus


@dataclass(frozen=True)
class CacheEntry:
    file_id: str
    key: int
    node_id: int
    host: str
    port: int
    lease_expiry: float
    size: int
    filename: str

    @property
    def node(self) -> NodeRef:
        return NodeRef(self.node_id, self.host, self.port)


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    lease_expired: int = 0
    invalidations: int = 0
    size: int = 0
    capacity: int = 0

    @property
    def hit_ratio(self) -> float:
        t = self.hits + self.misses
        return self.hits / t if t else 0.0


class CachePort(Protocol):
    def get(self, file_id: str) -> CacheEntry | None: ...
    def put(self, file_id: str, key: int, node: NodeRef, filename: str, size: int) -> None: ...
    def invalidate(self, file_id: str) -> bool: ...
    def invalidate_node(self, node_id: int) -> int: ...
    def sweep_expired(self) -> int: ...
    def stats(self) -> CacheStats: ...
    def __len__(self) -> int: ...


class NullCache:
    """Selalu miss; antarmuka sama dengan LRUCache."""

    def __init__(self, capacity: int = 0):
        self._s = CacheStats(capacity=capacity)

    def get(self, file_id): self._s.misses += 1; return None
    def put(self, *a, **k): return None
    def invalidate(self, file_id): return False
    def invalidate_node(self, node_id): return 0
    def sweep_expired(self): return 0
    def stats(self): return self._s
    def __len__(self): return 0


class LRUCache:
    def __init__(self, capacity: int, lease_ttl_s: float, clock: Callable[[], float] = time.monotonic,
                 events: EventBus | None = None):
        self.capacity, self.ttl, self.clock, self.events = capacity, lease_ttl_s, clock, events
        self._d: collections.OrderedDict[str, CacheEntry] = collections.OrderedDict()
        self._by_node: dict[int, set[str]] = {}
        self._lock = threading.Lock()
        self._s = CacheStats(capacity=capacity)

    def _emit(self, t: str, msg: str, **data) -> None:
        if self.events:
            self.events.emit(t, msg, data)

    def _unindex(self, e: CacheEntry) -> None:
        s = self._by_node.get(e.node_id)
        if s:
            s.discard(e.file_id)
            if not s:
                del self._by_node[e.node_id]

    def get(self, file_id: str) -> CacheEntry | None:
        ev = None
        with self._lock:
            e = self._d.get(file_id)
            if e is None:
                self._s.misses += 1
                ev = ("cache.miss", f"miss {file_id[:8]}", {"file_id": file_id[:8]})
                res = None
            elif self.clock() >= e.lease_expiry:
                del self._d[file_id]
                self._unindex(e)
                self._s.lease_expired += 1
                self._s.misses += 1
                age = self.ttl
                ev = ("cache.lease_expired", f"lease {file_id[:8]} kedaluwarsa (umur {age:.0f}s)",
                      {"file_id": file_id[:8], "age": age})
                res = None
            else:
                self._d.move_to_end(file_id)  # lease TIDAK diperpanjang
                self._s.hits += 1
                ev = ("cache.hit", f"hit {file_id[:8]} -> node {e.node_id}", {"file_id": file_id[:8], "node_id": e.node_id})
                res = e
        self._emit(ev[0], ev[1], **ev[2])
        return res

    def put(self, file_id: str, key: int, node: NodeRef, filename: str, size: int) -> None:
        victim = None
        with self._lock:
            old = self._d.pop(file_id, None)
            if old:
                self._unindex(old)
            e = CacheEntry(file_id, key, node.node_id, node.host, node.port, self.clock() + self.ttl, size, filename)
            self._d[file_id] = e
            self._by_node.setdefault(e.node_id, set()).add(file_id)
            if len(self._d) > self.capacity:
                _, victim = self._d.popitem(last=False)
                self._unindex(victim)
                self._s.evictions += 1
        if victim:
            self._emit("cache.evict_lru", f"evict {victim.file_id[:8]}", file_id=victim.file_id)

    def invalidate(self, file_id: str) -> bool:
        with self._lock:
            e = self._d.pop(file_id, None)
            if e:
                self._unindex(e)
                self._s.invalidations += 1
        return e is not None

    def invalidate_node(self, node_id: int) -> int:
        with self._lock:
            ids = list(self._by_node.get(node_id, ()))
            for fid in ids:
                e = self._d.pop(fid, None)
                if e:
                    self._unindex(e)
            self._by_node.pop(node_id, None)
            self._s.invalidations += len(ids)
        if ids:
            self._emit("cache.invalidate_node", f"{len(ids)} entri node {node_id} dibuang", node_id=node_id, count=len(ids))
        return len(ids)

    def sweep_expired(self) -> int:
        now = self.clock()
        n = 0
        with self._lock:
            for fid in [f for f, e in self._d.items() if now >= e.lease_expiry]:
                self._unindex(self._d.pop(fid))
                self._s.lease_expired += 1
                n += 1
        return n

    def stats(self) -> CacheStats:
        with self._lock:
            s = CacheStats(**{k: getattr(self._s, k) for k in
                              ("hits", "misses", "evictions", "lease_expired", "invalidations", "capacity")})
            s.size = len(self._d)
        return s

    def check_index(self) -> bool:
        """Konsistensi indeks sekunder (dipakai test)."""
        with self._lock:
            idx = {(n, f) for n, fs in self._by_node.items() for f in fs}
            return idx == {(e.node_id, f) for f, e in self._d.items()}

    def __len__(self) -> int:
        with self._lock:
            return len(self._d)
