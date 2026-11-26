"""Generator SSE dari EventBus: replay 50 terakhir, heartbeat 15 s, cleanup saat putus."""
from __future__ import annotations

import json
import queue

from ..common.events import EventBus


def _fmt(ev: dict) -> str:
    return f"id: {ev['seq']}\nevent: {ev['type']}\ndata: {json.dumps(ev)}\n\n"


def stream(bus: EventBus, heartbeat_s: float = 15.0):
    q = bus.subscribe()
    try:
        last = 0
        for ev in bus.recent(50):
            last = ev["seq"]
            yield _fmt(ev)
        yield ": connected\n\n"
        while True:
            try:
                ev = q.get(timeout=heartbeat_s)
            except queue.Empty:
                yield ": ping\n\n"
                continue
            if ev["seq"] > last:
                last = ev["seq"]
                yield _fmt(ev)
    finally:  # GeneratorExit saat klien putus
        bus.unsubscribe(q)
