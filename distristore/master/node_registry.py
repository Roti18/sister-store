"""NodeRegistry: seed node, status up/down, health check PING tiap 3 s (tanpa retry)."""
from __future__ import annotations

import logging
import threading

from ..chord.finger_table import NodeRef
from ..common.config import Config
from ..common.events import EventBus
from ..rpc import methods as M
from ..rpc.client import RpcClient
from ..rpc.errors import RpcError

log = logging.getLogger("registry")


class NodeRegistry:
    def __init__(self, cfg: Config, rpc: RpcClient, events: EventBus | None = None, interval_s: float = 3.0):
        self.cfg, self.rpc, self.events, self.interval = cfg, rpc, events, interval_s
        self._lock = threading.Lock()
        self._nodes = [{"index": i, "host": h, "port": p, "id": None, "up": False}
                       for i, (h, p) in enumerate(cfg.node_addrs)]
        self._rr = 0
        self._stop = threading.Event()

    def _find(self, port: int, host: str | None = None):
        # multi-laptop: port sama (8001) di host berbeda, jadi cocokkan host juga bila diketahui
        return next((n for n in self._nodes if n["port"] == port and (host is None or n["host"] == host)), None)

    def _set(self, n: dict, up: bool, node_id: int | None = None) -> None:
        with self._lock:
            changed = n["up"] != up
            n["up"] = up
            if node_id is not None:
                n["id"] = node_id
            nid = n["id"]
        if changed and self.events:
            self.events.emit("node.up" if up else "node.down", f"node {nid} {n['host']}:{n['port']} {'up' if up else 'down'}",
                             {"node_id": nid, "host": n["host"], "port": n["port"]})

    def check_all(self) -> None:
        for n in list(self._nodes):
            try:
                r = self.rpc.call(n["host"], n["port"], M.PING, timeout=0.5, retries=0)
                self._set(n, True, r["node_id"])
            except RpcError:
                self._set(n, False)

    def mark_down(self, ref_or_port) -> int | None:
        host = ref_or_port.host if isinstance(ref_or_port, NodeRef) else None
        port = ref_or_port.port if isinstance(ref_or_port, NodeRef) else int(ref_or_port)
        n = self._find(port, host)
        if n:
            self._set(n, False)
            return n["id"]
        return None

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [{"id": n["id"] if n["id"] is not None else n["index"], "port": n["port"], "up": n["up"],
                     "host": n["host"]} for n in self._nodes]

    def up_nodes(self) -> list[NodeRef]:
        with self._lock:
            return [NodeRef(n["id"], n["host"], n["port"]) for n in self._nodes if n["up"] and n["id"] is not None]

    def entry_candidates(self) -> list[NodeRef]:
        """Node up (round-robin) lebih dulu, lalu yang down (peluang terakhir)."""
        with self._lock:
            ups = [n for n in self._nodes if n["up"]]
            downs = [n for n in self._nodes if not n["up"]]
            if ups:
                k = self._rr % len(ups)
                self._rr += 1
                ups = ups[k:] + ups[:k]
            return [NodeRef(n["id"] or 0, n["host"], n["port"]) for n in ups + downs]

    def pick_entry(self) -> NodeRef | None:
        with self._lock:
            ups = [n for n in self._nodes if n["up"]]
            if not ups:
                return None
            n = ups[self._rr % len(ups)]
            self._rr += 1
            return NodeRef(n["id"], n["host"], n["port"])

    def start(self) -> None:
        self.check_all()
        threading.Thread(target=self._loop, daemon=True, name="health").start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.check_all()
            except Exception:
                log.exception("health check gagal")
