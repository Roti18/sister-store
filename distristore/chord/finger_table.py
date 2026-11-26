"""FingerTable: FT[i] = succ((p + 2^(i-1)) mod 2^m), i = 1..m (kontrak §5)."""
from __future__ import annotations

from dataclasses import dataclass

from .ring import in_range


@dataclass(frozen=True)
class NodeRef:
    node_id: int
    host: str
    port: int

    def to_dict(self) -> dict:
        return {"node_id": self.node_id, "host": self.host, "port": self.port}

    @classmethod
    def from_dict(cls, d: dict) -> "NodeRef":
        return cls(int(d["node_id"]), str(d["host"]), int(d["port"]))


class FingerTable:
    def __init__(self, m: int, owner_id: int):
        self.m, self.owner = m, owner_id
        self.entries: list[NodeRef | None] = [None] * (m + 1)  # indeks 1..m

    def start(self, i: int) -> int:
        return (self.owner + 2 ** (i - 1)) % (2 ** self.m)

    def closest_preceding(self, key: int, self_id: int | None = None) -> NodeRef | None:
        me = self.owner if self_id is None else self_id
        for i in range(self.m, 0, -1):
            f = self.entries[i]
            if f is not None and f.node_id != me and in_range(f.node_id, me, key, inclusive_right=False):
                return f
        return None

    def remove(self, node_id: int) -> None:
        for i in range(1, self.m + 1):
            if self.entries[i] is not None and self.entries[i].node_id == node_id:
                self.entries[i] = None
