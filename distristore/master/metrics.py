"""Metrics: counter + reservoir 10 000 sampel resolve_ms (p50/p95/p99)."""
from __future__ import annotations

import collections
import threading


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    i = min(len(sorted_vals) - 1, max(0, int(round(p / 100 * (len(sorted_vals) - 1)))))
    return sorted_vals[i]


class Metrics:
    def __init__(self, reservoir: int = 10000):
        self._lock = threading.Lock()
        self._res: collections.deque = collections.deque(maxlen=reservoir)
        self.lookups = 0
        self.hops_sum = 0
        self.max_hops = 0

    def observe_resolve(self, ms: float, source: str, hops: int) -> None:
        with self._lock:
            self._res.append(ms)
            if source == "network-lookup":
                self.lookups += 1
                self.hops_sum += hops
                self.max_hops = max(self.max_hops, hops)

    def snapshot(self, cache_stats, rpc_stats: dict) -> dict:
        with self._lock:
            vals = sorted(self._res)
            lk, hs, mh = self.lookups, self.hops_sum, self.max_hops
        return {
            "cache": {"hits": cache_stats.hits, "misses": cache_stats.misses, "hit_ratio": round(cache_stats.hit_ratio, 4),
                      "evictions": cache_stats.evictions, "lease_expired": cache_stats.lease_expired,
                      "invalidations": cache_stats.invalidations},
            "dht": {"lookups": lk, "avg_hops": round(hs / lk, 3) if lk else 0.0, "max_hops": mh},
            "resolve_ms": {"p50": round(percentile(vals, 50), 3), "p95": round(percentile(vals, 95), 3),
                           "p99": round(percentile(vals, 99), 3), "count": len(vals)},
            "rpc": {"calls": rpc_stats["calls"], "retries": rpc_stats["retries"], "timeouts": rpc_stats["timeouts"],
                    "duplicates_filtered": rpc_stats["duplicates_filtered"]},
        }
