"""Aritmatika lingkaran Chord + StaticRing (simulasi offline tanpa jaringan). FR-03."""
from __future__ import annotations

import bisect


def in_range(x: int, a: int, b: int, inclusive_right: bool = True, m: int | None = None) -> bool:
    """x di interval melingkar (a, b] (atau (a, b) bila inclusive_right=False). a==b = seluruh lingkaran."""
    if a == b:
        return True if inclusive_right else x != a
    if a < b:
        return a < x <= b if inclusive_right else a < x < b
    return x > a or (x <= b if inclusive_right else x < b)


class StaticRing:
    """Menghitung successor, finger table, dan lookup memakai algoritma yang sama dengan node nyata."""

    def __init__(self, node_ids, m: int):
        self.m, self.space = m, 2 ** m
        self.ids = sorted(set(node_ids))
        self.fingers = {n: [None] + [self.successor((n + 2 ** (i - 1)) % self.space) for i in range(1, m + 1)]
                        for n in self.ids}

    def successor(self, key: int) -> int:
        i = bisect.bisect_left(self.ids, key % self.space)
        return self.ids[i % len(self.ids)]

    def next_node(self, n: int) -> int:
        return self.ids[(self.ids.index(n) + 1) % len(self.ids)]

    def closest_preceding(self, n: int, key: int) -> int | None:
        for i in range(self.m, 0, -1):
            f = self.fingers[n][i]
            if f != n and in_range(f, n, key, inclusive_right=False):
                return f
        return None

    def lookup(self, start: int, key: int) -> tuple[int, list[int]]:
        """-> (node_id pemilik, path node yang memproses). hops = len(path) - 1."""
        cur, path = start, [start]
        while True:
            succ = self.next_node(cur)
            if in_range(key, cur, succ, True):
                return succ, path
            nxt = self.closest_preceding(cur, key) or succ
            path.append(nxt)
            cur = nxt
            if len(path) > 2 * self.m:
                raise RuntimeError("loop")
