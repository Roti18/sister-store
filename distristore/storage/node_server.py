"""StorageNode: RpcServer + ChordNode + BlobStore + DedupTable dalam satu proses (prompt 06)."""
from __future__ import annotations

import logging
import re
import time

from ..chord.finger_table import NodeRef
from ..chord.node import ChordNode
from ..chord.ring import in_range
from ..common.config import Config
from ..common.ids import even_node_id, node_id_for
from ..rpc import methods as M
from ..rpc.client import RpcClient
from ..rpc.dedup import DedupTable
from ..rpc.server import FaultHooks, RpcServer, current_call
from .store import BlobStore

log = logging.getLogger("storage")
_HEX40 = re.compile(r"^[0-9a-f]{40}$")


class StorageNode:
    def __init__(self, cfg: Config, index: int, join: NodeRef | None = None, node_count: int | None = None,
                 port: int | None = None, data_dir=None, fault_hooks: FaultHooks | None = None):
        self.cfg, self.index, self.join_ref = cfg, index, join
        self.port = port if port is not None else cfg.node_base_port + index
        n = node_count or cfg.node_count
        nid = even_node_id(index, n, cfg.m_bits) if cfg.node_id_mode == "even" \
            else node_id_for(cfg.host, self.port, cfg.m_bits)
        self.ref = NodeRef(nid, cfg.host, self.port)
        base = (cfg.resolve(str(data_dir)) if data_dir else cfg.data_path) / f"node_{self.port}"
        self.store = BlobStore(base, cfg.max_upload_bytes)
        self.dedup = DedupTable(cfg.dedup_max_entries, cfg.dedup_ttl_s, base / "dedup" / "journal.jsonl")
        self.rpc = RpcClient(cfg)
        self.chord = ChordNode(cfg, self.ref, self.rpc)
        handlers = self.chord.handlers()
        handlers.update({M.STORE_FILE.id: self.h_store, M.RETRIEVE_FILE.id: self.h_retrieve, M.LIST_FILES.id: self.h_list,
                         M.DELETE_FILE.id: self.h_delete})
        self.server = RpcServer(cfg.bind, self.port, handlers, cfg, self.dedup, fault_hooks)

    # ---- handlers ----
    def h_store(self, file_id, key, filename, sha256, payload):
        if not (isinstance(file_id, str) and _HEX40.match(file_id)):
            raise ValueError("file_id harus 40 hex")
        if not isinstance(key, int) or not 0 <= key < self.cfg.space or key != int(file_id, 16) % self.cfg.space:
            raise ValueError("key tidak cocok dengan file_id")
        if not isinstance(payload, (bytes, bytearray)) or len(payload) > self.cfg.max_upload_bytes:
            raise ValueError("payload tidak valid / terlalu besar")
        if not isinstance(filename, str) or not isinstance(sha256, str):
            raise ValueError("tipe argumen salah")
        pred = self.chord.predecessor
        if pred is not None and not in_range(key, pred.node_id, self.ref.node_id, True):
            log.warning("K=%d di luar (pred, self]; tetap disimpan", key)
        t0 = time.perf_counter()
        cid, seq = current_call()
        info = self.store.put(file_id, key, filename, sha256, bytes(payload), cid.hex() if cid else "", seq or 0)
        log.info("STORE %s %d B %.1f ms", file_id[:8], info.size, (time.perf_counter() - t0) * 1000)
        return {"stored": True, "size": info.size}

    def h_retrieve(self, file_id):
        t0 = time.perf_counter()
        meta, data = self.store.get(file_id)
        log.info("RETRIEVE %s %d B %.1f ms", file_id[:8], len(data), (time.perf_counter() - t0) * 1000)
        return {"filename": meta["filename"], "sha256": meta["sha256"], "size": len(data), "payload": data}

    def h_delete(self, file_id):
        self.store.delete(file_id)
        log.info("DELETE %s", file_id[:8])
        return {"deleted": True}

    def h_list(self):
        return [{"file_id": m["file_id"], "key": m["key"], "filename": m["filename"], "size": m["size"],
                 "sha256": m["sha256"]} for m in self.store.list()]

    # ---- lifecycle ----
    def start(self) -> None:
        n = self.store.recover()
        if n:
            log.warning("recover: %d blob yatim dihapus", n)
        self.server.start()
        self.chord.join(self.join_ref)
        self.chord.start()
        log.info("node.ready id=%d port=%d", self.ref.node_id, self.port)

    def stop(self) -> None:
        self.chord.stop()
        self.server.stop(grace=3.0)
        self.dedup.close()

    def wait_ready(self, timeout: float = 15.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if self.join_ref is None or (self.chord.successor.node_id != self.ref.node_id and self.chord.fill_done.is_set()):
                return True
            time.sleep(0.1)
        return False
