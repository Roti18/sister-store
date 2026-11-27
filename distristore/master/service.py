"""FileService: logika bisnis Master (upload/download/list/resolve). TANPA import Flask. Alur 02 §3."""
from __future__ import annotations

import hashlib
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from ..chord.finger_table import NodeRef
from ..common.config import Config
from ..common.events import EventBus
from ..common.ids import file_id_for, key_for, normalize_name
from ..rpc import methods as M
from ..rpc.client import RpcClient
from ..rpc.errors import RpcConnectionError, RpcRemoteError, RpcTimeout
from .lru_cache import CachePort
from .metrics import Metrics
from .node_registry import NodeRegistry

log = logging.getLogger("service")
_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_DOWN = (RpcTimeout, RpcConnectionError)


class ServiceError(Exception):
    code = "internal_error"
    http = 500


class BadRequest(ServiceError):
    code, http = "bad_request", 400


class TooLarge(ServiceError):
    code, http = "too_large", 413


class NotFound(ServiceError):
    code, http = "not_found", 404


class IntegrityFailure(ServiceError):
    code, http = "integrity_error", 502


class ServiceUnavailable(ServiceError):
    code, http = "service_unavailable", 503

    def __init__(self, msg: str, node: int | None = None):
        super().__init__(msg)
        self.node = node


@dataclass
class Resolution:
    node: NodeRef
    hops: int
    source: str
    ms: float


class FileService:
    def __init__(self, cfg: Config, rpc: RpcClient, registry: NodeRegistry, cache: CachePort, metrics: Metrics,
                 events: EventBus):
        self.cfg, self.rpc, self.registry, self.cache, self.metrics, self.events = cfg, rpc, registry, cache, metrics, events

    # ---- resolve ----
    def _dht_lookup(self, key: int) -> tuple[NodeRef, int, list[int]]:
        last_node = None
        for cand in self.registry.entry_candidates():
            try:
                r = self.rpc.call(cand.host, cand.port, M.FIND_SUCCESSOR, key, [])
            except _DOWN:
                last_node = self.registry.mark_down(cand)
                continue
            except RpcRemoteError as e:
                log.warning("FIND_SUCCESSOR ditolak %s: %s", cand.port, e)
                continue
            node = NodeRef.from_dict(r)
            path = [int(x) for x in r["path"]]
            self.events.emit("dht.lookup", f"key={key} node={node.node_id} hops={r['hops']} path={path}",
                             {"key": key, "node_id": node.node_id, "hops": r["hops"], "path": path})
            for a, b in zip(path, path[1:] + [node.node_id]):
                self.events.emit("dht.hop", f"node={a} key={key} -> next={b}", {"node": a, "key": key, "next": b})
            return node, int(r["hops"]), path
        raise ServiceUnavailable("tidak ada node entry yang merespons", last_node)

    def resolve(self, file_id: str, key: int) -> Resolution:
        t0 = time.perf_counter()
        entry = self.cache.get(file_id)
        if entry:
            node, hops, src = entry.node, 0, "cache-hit"
        else:
            node, hops, _ = self._dht_lookup(key)
            src = "network-lookup"
        ms = (time.perf_counter() - t0) * 1000
        self.metrics.observe_resolve(ms, src, hops)
        return Resolution(node, hops, src, ms)

    def _node_failed(self, node: NodeRef) -> ServiceUnavailable:
        self.registry.mark_down(node)
        self.cache.invalidate_node(node.node_id)
        self.events.emit("node.down", f"node {node.node_id} :{node.port} tidak merespons",
                         {"node_id": node.node_id, "port": node.port})
        return ServiceUnavailable(f"node {node.node_id} tidak merespons", node.node_id)

    # ---- operasi ----
    def upload(self, filename: str, data: bytes) -> dict:
        try:
            name = normalize_name(filename or "")
        except ValueError:
            raise BadRequest("nama berkas kosong") from None
        if len(data) > self.cfg.max_upload_bytes:
            raise TooLarge(f"maksimum {self.cfg.max_upload_bytes} byte")
        sha = hashlib.sha256(data).hexdigest()
        fid = file_id_for(name)
        key = key_for(fid, self.cfg.m_bits)
        res = self.resolve(fid, key)
        try:
            self.rpc.call(res.node.host, res.node.port, M.STORE_FILE, fid, key, name, sha, data)
        except _DOWN:
            raise self._node_failed(res.node) from None
        except RpcRemoteError as e:
            if e.status == M.Status.BAD_REQUEST:
                raise BadRequest(e.message) from None
            if e.status == M.Status.INTEGRITY_ERROR:
                raise IntegrityFailure(e.message) from None
            raise ServiceUnavailable(e.message, res.node.node_id) from None
        self.cache.put(fid, key, res.node, name, len(data))
        self.events.emit("file.stored", f"{name} ({len(data)} B) -> node {res.node.node_id}",
                         {"file_id": fid, "node_id": res.node.node_id})
        return {"file_id": fid, "key": key, "filename": name, "size": len(data), "sha256": sha,
                "node": {"id": res.node.node_id, "host": res.node.host, "port": res.node.port},
                "hops": res.hops, "resolve_source": res.source, "resolve_ms": round(res.ms, 2)}

    def download(self, file_id: str) -> tuple[dict, bytes]:
        if not _HEX40.match(file_id or ""):
            raise BadRequest("file_id harus 40 hex huruf kecil")
        key = key_for(file_id, self.cfg.m_bits)
        for attempt in (0, 1):
            res = self.resolve(file_id, key)
            try:
                r = self.rpc.call(res.node.host, res.node.port, M.RETRIEVE_FILE, file_id)
                break
            except _DOWN:
                raise self._node_failed(res.node) from None
            except RpcRemoteError as e:
                if e.status == M.Status.NOT_FOUND:
                    if res.source == "cache-hit" and attempt == 0:
                        self.cache.invalidate(file_id)
                        continue
                    raise NotFound("berkas tidak ditemukan") from None
                if e.status == M.Status.INTEGRITY_ERROR:
                    raise IntegrityFailure(e.message) from None
                raise ServiceUnavailable(e.message, res.node.node_id) from None
        data = r["payload"]
        if hashlib.sha256(data).hexdigest() != r["sha256"]:
            raise IntegrityFailure("sha256 payload tidak cocok dengan metadata")
        if res.source == "network-lookup":
            self.cache.put(file_id, key, res.node, r["filename"], len(data))
        self.events.emit("file.retrieved", f"{r['filename']} dari node {res.node.node_id} ({res.source})",
                         {"file_id": file_id, "source": res.source})
        return ({"filename": r["filename"], "sha256": r["sha256"], "size": len(data), "source": res.source,
                 "resolve_ms": res.ms, "hops": res.hops, "node_id": res.node.node_id}, data)

    def delete(self, file_id: str) -> dict:
        if not _HEX40.match(file_id or ""):
            raise BadRequest("file_id harus 40 hex huruf kecil")
        key = key_for(file_id, self.cfg.m_bits)
        res = self.resolve(file_id, key)
        try:
            self.rpc.call(res.node.host, res.node.port, M.DELETE_FILE, file_id)
        except _DOWN:
            raise self._node_failed(res.node) from None
        except RpcRemoteError as e:
            if e.status == M.Status.NOT_FOUND:
                self.cache.invalidate(file_id)
                raise NotFound("berkas tidak ditemukan") from None
            raise ServiceUnavailable(e.message, res.node.node_id) from None
        self.cache.invalidate(file_id)
        self.events.emit("file.deleted", f"{file_id[:8]} dihapus dari node {res.node.node_id}",
                         {"file_id": file_id, "node_id": res.node.node_id})
        return {"file_id": file_id, "deleted": True, "node_id": res.node.node_id}

    def search(self, q: str) -> dict:
        """Cari berkas: nama persis -> resolusi via cache/Chord; selain itu pencocokan substring pada indeks semua node."""
        q = (q or "").strip()
        if not q:
            raise BadRequest("parameter q kosong")
        listing = self.list_files()
        ql = q.lower()
        hits = [f for f in listing["files"] if ql in f["filename"].lower() or f["file_id"].startswith(ql)]
        exact = None
        try:
            fid = file_id_for(q)
            if any(f["file_id"] == fid for f in hits):
                r = self.resolve(fid, key_for(fid, self.cfg.m_bits))
                exact = {"file_id": fid, "node_id": r.node.node_id, "hops": r.hops, "resolve_source": r.source,
                         "resolve_ms": round(r.ms, 2)}
        except ValueError:
            pass
        return {"query": q, "count": len(hits), "exact": exact, "files": hits, "nodes_failed": listing["nodes_failed"]}

    def list_files(self) -> dict:
        nodes = self.registry.up_nodes()
        out, failed = [], []

        def one(n: NodeRef):
            try:
                return n, self.rpc.call(n.host, n.port, M.LIST_FILES, timeout=1.0, retries=0)
            except (*_DOWN, RpcRemoteError):
                return n, None

        if nodes:
            with ThreadPoolExecutor(max_workers=len(nodes)) as ex:
                for n, items in ex.map(one, nodes):
                    if items is None:
                        failed.append(n.port)
                        continue
                    for it in items:
                        it.update({"node_id": n.node_id, "port": n.port, "host": n.host,
                                   "node": {"id": n.node_id, "host": n.host, "port": n.port}})
                        out.append(it)
        out.sort(key=lambda f: f["filename"])
        return {"files": out, "nodes_queried": len(nodes), "nodes_failed": failed}
