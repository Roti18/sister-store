"""EventBus: ring buffer 500 + antrian subscriber (SSE). Kontrak §8."""
from __future__ import annotations

import collections
import itertools
import logging
import queue
import threading
from datetime import datetime, timezone

log = logging.getLogger("events")


class EventBus:
    def __init__(self, maxlen: int = 500):
        self._buf: collections.deque = collections.deque(maxlen=maxlen)
        self._subs: list[queue.Queue] = []
        self._lock = threading.Lock()
        self._seq = itertools.count(1)

    def emit(self, type: str, msg: str = "", data: dict | None = None) -> dict:
        ev = {"seq": 0, "ts": datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds"),
              "type": type, "msg": msg, "data": data or {}}
        with self._lock:
            ev["seq"] = next(self._seq)
            self._buf.append(ev)
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(ev)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(ev)
                except (queue.Empty, queue.Full):
                    pass
        log.debug("%s %s", type, msg)
        return ev

    def recent(self, n: int = 50) -> list[dict]:
        with self._lock:
            return list(self._buf)[-n:]

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=100)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)
