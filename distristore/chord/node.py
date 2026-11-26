"""ChordNode: find_successor rekursif, join, stabilize/fix_fingers/check_predecessor (FR-03, RSK-01)."""
from __future__ import annotations

import logging
import threading
from typing import Any

from ..common.config import Config
from ..rpc import methods as M
from ..rpc.client import RpcClient
from ..rpc.errors import LoopDetected, NoRoute, RpcConnectionError, RpcRemoteError, RpcTimeout
from .finger_table import FingerTable, NodeRef
from .ring import in_range

log = logging.getLogger("chord")
_DOWN = (RpcTimeout, RpcConnectionError)


class ChordNode:
    def __init__(self, cfg: Config, self_ref: NodeRef, rpc: RpcClient):
        self.cfg, self.ref, self.rpc, self.m = cfg, self_ref, rpc, cfg.m_bits
        self.lock = threading.RLock()
        self.predecessor: NodeRef | None = None
        self.successor_list: list[NodeRef] = [self_ref]
        self.fingers = FingerTable(self.m, self_ref.node_id)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._next_i = 1
        self.fill_done = threading.Event()

    @property
    def id(self) -> int:
        return self.ref.node_id

    @property
    def successor(self) -> NodeRef:
        with self.lock:
            return self.successor_list[0]

    # ---------- lookup ----------
    def find_successor(self, key: int, path: list[int] | None = None) -> dict:
        path = list(path or []) + [self.id]
        if len(path) > 2 * self.m:
            raise LoopDetected(f"path terlalu panjang: {path}")
        with self.lock:
            succ = self.successor_list[0]
            f = self.fingers.closest_preceding(key)
            slist = list(self.successor_list)
        if in_range(key, self.id, succ.node_id, True):
            return {**succ.to_dict(), "hops": len(path) - 1, "path": path}
        cands: list[NodeRef] = []
        for c in [f, *slist]:
            if c is not None and c.node_id != self.id and c not in cands:
                cands.append(c)
        for nxt in cands:
            log.info("dht.hop node=%d key=%d -> next=%d", self.id, key, nxt.node_id)
            try:
                return self.rpc.call(nxt.host, nxt.port, M.FIND_SUCCESSOR, key, path, retries=0)
            except _DOWN:
                self._mark_dead(nxt)
            except RpcRemoteError as e:
                if e.status == M.Status.LOOP_DETECTED:
                    raise LoopDetected(e.message) from e
                raise
        raise NoRoute(f"tidak ada rute untuk key={key}")

    def _mark_dead(self, ref: NodeRef) -> None:
        with self.lock:
            self.fingers.remove(ref.node_id)
            self.successor_list = [s for s in self.successor_list if s.node_id != ref.node_id] or [self.ref]
            if self.predecessor and self.predecessor.node_id == ref.node_id:
                self.predecessor = None
        log.warning("node %d ditandai mati", ref.node_id)

    # ---------- join ----------
    def join(self, bootstrap: NodeRef | None) -> None:
        if bootstrap is None:
            with self.lock:
                self.successor_list = [self.ref]
            return
        last: Exception | None = None
        for _ in range(40):
            try:
                # id+1 agar tidak mengembalikan diri sendiri saat node start ulang dengan id lama
                res = self.rpc.call(bootstrap.host, bootstrap.port, M.FIND_SUCCESSOR,
                                    (self.id + 1) % (2 ** self.m), [], retries=0)
                with self.lock:
                    self.successor_list = [NodeRef.from_dict(res)]
                return
            except (*_DOWN, RpcRemoteError) as e:
                last = e
                self._stop.wait(0.25)
        raise RuntimeError(f"join gagal: {last}")

    # ---------- RPC handlers ----------
    def h_ping(self):
        return {"node_id": self.id}

    def h_get_predecessor(self):
        with self.lock:
            return self.predecessor.to_dict() if self.predecessor else None

    def h_notify(self, node_id: int, host: str, port: int):
        n = NodeRef(int(node_id), host, int(port))
        with self.lock:
            if n.node_id != self.id and (self.predecessor is None or
                                         in_range(n.node_id, self.predecessor.node_id, self.id, False)):
                self.predecessor = n
        return True

    def h_get_successor_list(self):
        with self.lock:
            return [s.to_dict() for s in self.successor_list]

    def handlers(self) -> dict[int, Any]:
        return {M.PING.id: self.h_ping, M.FIND_SUCCESSOR.id: self.find_successor,
                M.GET_PREDECESSOR.id: self.h_get_predecessor, M.NOTIFY.id: self.h_notify,
                M.GET_SUCCESSOR_LIST.id: self.h_get_successor_list}

    # ---------- periodic ----------
    def stabilize(self) -> None:
        x = None
        succ = self.successor
        for _ in range(self.cfg.successor_list_size + 2):
            with self.lock:
                succ, pred = self.successor_list[0], self.predecessor
                if succ.node_id == self.id:
                    if pred is None:
                        return
                    self.successor_list = [pred]
                    succ = pred
            try:
                r = self.rpc.call(succ.host, succ.port, M.GET_PREDECESSOR, retries=0)
                x = NodeRef.from_dict(r) if r else None
                break
            except _DOWN:
                self._mark_dead(succ)
        else:
            return
        if x and x.node_id != self.id and in_range(x.node_id, self.id, succ.node_id, False):
            succ = x
            with self.lock:
                self.successor_list = [x] + [s for s in self.successor_list if s.node_id != x.node_id]
        try:
            self.rpc.call(succ.host, succ.port, M.NOTIFY, self.id, self.ref.host, self.ref.port, retries=0)
            sl = self.rpc.call(succ.host, succ.port, M.GET_SUCCESSOR_LIST, retries=0)
        except _DOWN:
            self._mark_dead(succ)
            return
        new = [succ]
        for d in sl:
            r = NodeRef.from_dict(d)
            if r.node_id not in (self.id, succ.node_id) and r not in new:
                new.append(r)
        with self.lock:
            self.successor_list = new[:self.cfg.successor_list_size]

    def fix_fingers(self, count: int = 4) -> None:
        for _ in range(count):
            i = self._next_i
            self._next_i = i % self.m + 1
            res = self.find_successor(self.fingers.start(i), [])
            with self.lock:
                self.fingers.entries[i] = NodeRef.from_dict(res)

    def fill_fingers(self) -> None:
        self.fix_fingers(self.m)
        self.fill_done.set()

    def check_predecessor(self) -> None:
        with self.lock:
            p = self.predecessor
        if p is None:
            return
        try:
            self.rpc.call(p.host, p.port, M.PING, retries=0)
        except _DOWN:
            with self.lock:
                if self.predecessor == p:
                    self.predecessor = None
            log.warning("predecessor %d mati", p.node_id)

    # ---------- thread ----------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name="chord-stabilizer")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        ticks = 0
        while not self._stop.is_set():
            for name, fn in (("stabilize", self.stabilize), ("fix_fingers", self.fix_fingers),
                             ("check_predecessor", self.check_predecessor)):
                try:
                    fn()
                except Exception:
                    log.exception("%s gagal", name)
            ticks += 1
            if ticks == 3 and not self.fill_done.is_set():
                try:
                    self.fill_fingers()
                except Exception:
                    log.exception("fill_fingers gagal")
            self._stop.wait(self.cfg.stabilize_interval_s)
