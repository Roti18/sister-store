"""RpcClient: stub sisi pemanggil. TCP baru per call, retry dengan seq SAMA (FR-02)."""
from __future__ import annotations

import logging
import socket
import threading
import time
import uuid
from typing import Any

from ..common.config import Config
from ..common.events import EventBus
from . import marshal, wire
from .errors import ConnectionClosed, ProtocolError, RpcConnectionError, RpcRemoteError, RpcTimeout
from .methods import Method

log = logging.getLogger("rpc.client")


class RpcClient:
    def __init__(self, cfg: Config, client_id: bytes | None = None, events: EventBus | None = None):
        self.cfg, self.events = cfg, events
        self.client_id = client_id or uuid.uuid4().bytes
        self._seq = 0
        self._lock = threading.Lock()
        self.stats = {"calls": 0, "retries": 0, "timeouts": 0, "duplicates_filtered": 0}

    def _bump(self, k: str) -> None:
        with self._lock:
            self.stats[k] += 1

    def _emit(self, type_: str, msg: str, **data) -> None:
        if self.events:
            self.events.emit(type_, msg, data)

    def next_seq(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def call(self, host: str, port: int, method: Method, *args: Any, timeout: float | None = None,
             retries: int | None = None, seq: int | None = None) -> Any:
        timeout = self.cfg.rpc_timeout_s if timeout is None else timeout
        retries = self.cfg.rpc_retries if retries is None else retries
        seq = self.next_seq() if seq is None else seq
        body = marshal.encode(list(args))
        self._bump("calls")
        t0 = time.perf_counter()
        last: Exception | None = None
        timed_out = False
        for attempt in range(retries + 1):
            try:
                result, flags = self._once(host, port, method, seq, body, timeout)
                if flags & wire.FLAG_REPLAYED:
                    self._bump("duplicates_filtered")
                    self._emit("rpc.duplicate_filtered", f"{method.name} seq={seq} dijawab dari tabel dedup",
                               method=method.name, seq=seq, port=port)
                if method.id != 1:  # PING tidak dicatat (health check berisik)
                    self._emit("rpc.call", f"{method.name} -> {host}:{port} ok {(time.perf_counter() - t0) * 1000:.1f} ms",
                               method=method.name, port=port, seq=seq)
                return result
            except RpcRemoteError:
                raise
            except (socket.timeout, TimeoutError) as e:
                last, timed_out = e, True
            except (OSError, ConnectionClosed) as e:
                last, timed_out = e, False
            if attempt < retries:
                self._bump("retries")
                self._emit("rpc.retry", f"{method.name} -> {host}:{port} percobaan {attempt + 1} gagal ({type(last).__name__}), retry seq={seq}",
                           method=method.name, port=port, seq=seq)
                time.sleep(self.cfg.rpc_retry_backoff_s)
        if timed_out:
            self._bump("timeouts")
        self._emit("rpc.timeout", f"{method.name} -> {host}:{port} gagal setelah {retries + 1} percobaan",
                   method=method.name, port=port, seq=seq)
        exc = RpcTimeout if timed_out else RpcConnectionError
        raise exc(f"{method.name} {host}:{port}: {last}") from last

    def _once(self, host, port, method: Method, seq: int, body: bytes, timeout: float):
        sock = socket.create_connection((host, port), timeout=min(timeout, self.cfg.connect_timeout_s))
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(timeout)
            wire.send_frame(sock, wire.Header(wire.KIND_REQUEST, method.id, 0, 0, self.client_id, seq), body)
            h, rbody = wire.recv_frame(sock)
        finally:
            sock.close()
        if h.kind != wire.KIND_RESPONSE or h.client_id != self.client_id or h.seq != seq or h.method_id != method.id:
            raise ProtocolError("respons tidak cocok dengan request")
        value, _ = marshal.decode(rbody)
        if h.status != 0:
            raise RpcRemoteError(h.status, str(value))
        return value, h.flags
