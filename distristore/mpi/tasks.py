"""Tugas murni job batch (tanpa MPI): dipakai worker MPI DAN eksekusi lokal (FR-04, RSK-03)."""
from __future__ import annotations

import hashlib
import os
import time
from typing import Callable

from ..rpc import methods as M
from ..rpc.errors import RpcConnectionError, RpcRemoteError, RpcTimeout

JOB_TYPES = ("verify_checksum", "size_index")


def process_chunk(job_type: str, entries: list[dict], rpc, progress_cb: Callable[[int, int], None] | None = None) -> dict:
    total = len(entries)
    delay = float(os.environ.get("DS_TEST_WORKER_DELAY_MS", "0")) / 1000.0
    if job_type == "verify_checksum":
        res = {"checked": 0, "ok": 0, "mismatched": [], "unreachable": []}
        for i, e in enumerate(entries, 1):
            if delay:
                time.sleep(delay)
            res["checked"] += 1
            try:
                r = rpc.call(e["host"], e["port"], M.RETRIEVE_FILE, e["file_id"])
                if hashlib.sha256(r["payload"]).hexdigest() == e["sha256"]:
                    res["ok"] += 1
                else:
                    res["mismatched"].append(e["file_id"])
            except (RpcTimeout, RpcConnectionError, RpcRemoteError):
                res["unreachable"].append(e["file_id"])
            if progress_cb:
                progress_cb(i, total)
        return res
    if job_type == "size_index":
        per: dict[str, dict] = {}
        tb = 0
        for i, e in enumerate(entries, 1):
            if delay:
                time.sleep(delay)
            p = per.setdefault(str(e["node_id"]), {"files": 0, "bytes": 0})
            p["files"] += 1
            p["bytes"] += int(e["size"])
            tb += int(e["size"])
            if progress_cb:
                progress_cb(i, total)
        return {"total_files": total, "total_bytes": tb, "per_node": per}
    raise ValueError(f"job type tidak dikenal: {job_type}")


def merge_results(job_type: str, results: list[dict]) -> dict:
    results = [r for r in results if r]
    if job_type == "verify_checksum":
        out = {"checked": 0, "ok": 0, "mismatched": [], "unreachable": []}
        for r in results:
            out["checked"] += r["checked"]
            out["ok"] += r["ok"]
            out["mismatched"] += r["mismatched"]
            out["unreachable"] += r["unreachable"]
        return out
    if job_type == "size_index":
        out = {"total_files": 0, "total_bytes": 0, "per_node": {}}
        for r in results:
            out["total_files"] += r["total_files"]
            out["total_bytes"] += r["total_bytes"]
            for nid, v in r["per_node"].items():
                p = out["per_node"].setdefault(nid, {"files": 0, "bytes": 0})
                p["files"] += v["files"]
                p["bytes"] += v["bytes"]
        return out
    raise ValueError(f"job type tidak dikenal: {job_type}")
