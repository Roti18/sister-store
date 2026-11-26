"""DedupTable: tabel duplicate-filtering at-most-once + journal JSONL (FR-02, prompt 03 §B)."""
from __future__ import annotations

import base64
import collections
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger("dedup")
NEW, INFLIGHT, DONE = "NEW", "INFLIGHT", "DONE"
JOURNAL_REWRITE_BYTES = 5 * 1024 * 1024


class Entry:
    __slots__ = ("state", "status", "body", "finished_at", "event", "method_id")

    def __init__(self):
        self.state = INFLIGHT
        self.status = 0
        self.body = b""
        self.finished_at = 0.0
        self.method_id = 0
        self.event = threading.Event()


class DedupTable:
    def __init__(self, max_entries: int = 10000, ttl_s: float = 600.0, journal_path: Path | str | None = None,
                 clock: Callable[[], float] = time.time):
        self._d: collections.OrderedDict = collections.OrderedDict()
        self._lock = threading.Lock()
        self._jlock = threading.Lock()
        self._max, self._ttl, self._clock = max_entries, ttl_s, clock
        self._jpath = Path(journal_path) if journal_path else None
        self._jfile = None
        if self._jpath:
            self._jpath.parent.mkdir(parents=True, exist_ok=True)
            self._replay()
            self._jfile = open(self._jpath, "a", encoding="utf-8")

    # ---- journal ----
    def _replay(self) -> None:
        if not self._jpath.exists():
            return
        now = self._clock()
        kept = []
        for line in self._jpath.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
                if now - r["t"] > self._ttl:
                    continue
                e = Entry()
                e.state, e.status, e.method_id = DONE, r["st"], r.get("m", 0)
                e.body, e.finished_at = base64.b64decode(r["b"]), r["t"]
                e.event.set()
                self._d[(bytes.fromhex(r["c"]), r["s"])] = e
                kept.append(line)
            except (ValueError, KeyError, TypeError):
                log.warning("baris journal rusak diabaikan")
        while len(self._d) > self._max:
            self._d.popitem(last=False)
        if self._jpath.stat().st_size > JOURNAL_REWRITE_BYTES:
            self._jpath.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
        log.info("journal replay: %d entri", len(self._d))

    def _journal(self, key, e: Entry) -> None:
        if not self._jfile:
            return
        rec = {"c": key[0].hex(), "s": key[1], "m": e.method_id, "st": e.status,
               "b": base64.b64encode(e.body).decode(), "t": e.finished_at}
        with self._jlock:
            self._jfile.write(json.dumps(rec) + "\n")
            self._jfile.flush()
            os.fsync(self._jfile.fileno())

    # ---- API ----
    def begin(self, key) -> tuple[str, Entry]:
        with self._lock:
            now = self._clock()
            while self._d:
                k, e = next(iter(self._d.items()))
                if e.state == DONE and now - e.finished_at > self._ttl:
                    del self._d[k]
                else:
                    break
            e = self._d.get(key)
            if e is not None:
                return e.state, e
            e = Entry()
            self._d[key] = e
            return NEW, e

    def finish(self, key, status: int, body: bytes, method_id: int = 0) -> Entry:
        with self._lock:
            e = self._d.get(key)
            if e is None:
                e = self._d[key] = Entry()
            e.status, e.body, e.method_id, e.finished_at = status, body, method_id, self._clock()
        try:
            self._journal(key, e)  # journal dulu, baru umumkan selesai
        except OSError:
            log.exception("gagal menulis journal dedup")
        with self._lock:
            e.state = DONE
            e.event.set()
            if len(self._d) > self._max:
                for k in list(self._d):
                    if self._d[k].state == DONE:
                        del self._d[k]
                        break
        return e

    def wait(self, key, timeout: float) -> Entry | None:
        with self._lock:
            e = self._d.get(key)
        if e is None:
            return None
        e.event.wait(timeout)
        return e if e.state == DONE else None

    def size(self) -> int:
        with self._lock:
            return len(self._d)

    def close(self) -> None:
        if self._jfile:
            self._jfile.close()
            self._jfile = None
