"""RpcServer: stub sisi penerima. At-most-once via DedupTable (FR-02)."""
from __future__ import annotations

import logging
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from ..common.config import Config
from . import marshal, wire
from .dedup import DONE, INFLIGHT, NEW, DedupTable
from .errors import (ConnectionClosed, IntegrityError, LoopDetected, MarshalError, NotFound, ProtocolError)
from .methods import BY_ID, Status

log = logging.getLogger("rpc.server")
_ctx = threading.local()


def current_call() -> tuple[bytes | None, int | None]:
    """(client_id, seq) request yang sedang diproses di thread ini."""
    return getattr(_ctx, "client_id", None), getattr(_ctx, "seq", None)


class FaultHooks:
    """Hanya untuk test: jatuhkan respons sekali untuk (client_id, seq) tertentu."""

    def __init__(self):
        self.drop_response_once: set = set()
        self._lock = threading.Lock()

    def should_drop(self, key) -> bool:
        with self._lock:
            if key in self.drop_response_once:
                self.drop_response_once.discard(key)
                return True
        return False


class RpcServer:
    def __init__(self, host: str, port: int, handlers: dict[int, Callable[..., Any]], cfg: Config,
                 dedup: DedupTable | None = None, fault_hooks: FaultHooks | None = None):
        self.host, self.port, self.handlers, self.cfg = host, port, handlers, cfg
        self.dedup, self.hooks = dedup, fault_hooks
        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self._pool = ThreadPoolExecutor(max_workers=32, thread_name_prefix="rpc")
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform != "win32":  # di Windows SO_REUSEADDR mengizinkan bind ganda
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((self.host, self.port))
        s.listen(128)
        s.settimeout(0.5)
        self._sock = s
        self._thread = threading.Thread(target=self._accept_loop, daemon=True, name="rpc-accept")
        self._thread.start()

    def stop(self, grace: float = 3.0) -> None:
        self._stop.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread:
            self._thread.join(timeout=grace)
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._pool.submit(self._handle_conn, conn)
            except RuntimeError:
                conn.close()

    def _reply(self, conn, h: wire.Header, status: int, body: bytes, flags: int = 0) -> None:
        wire.send_frame(conn, wire.Header(wire.KIND_RESPONSE, h.method_id, status, flags, h.client_id, h.seq), body)

    def _execute(self, fn, args, h: wire.Header) -> tuple[int, bytes]:
        _ctx.client_id, _ctx.seq = h.client_id, h.seq
        try:
            return Status.OK, marshal.encode(fn(*args))
        except NotFound as e:
            return Status.NOT_FOUND, marshal.encode(str(e) or "not found")
        except IntegrityError as e:
            return Status.INTEGRITY_ERROR, marshal.encode(str(e) or "integrity")
        except LoopDetected as e:
            return Status.LOOP_DETECTED, marshal.encode(str(e) or "loop")
        except (ValueError, TypeError, MarshalError) as e:
            return Status.BAD_REQUEST, marshal.encode(str(e) or "bad request")
        except Exception as e:  # server tidak boleh mati
            log.exception("handler gagal")
            return Status.INTERNAL_ERROR, marshal.encode(f"{type(e).__name__}: {e}")
        finally:
            _ctx.client_id = _ctx.seq = None

    def _handle_conn(self, conn: socket.socket) -> None:
        t0 = time.perf_counter()
        try:
            conn.settimeout(10)
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            try:
                h, body = wire.recv_frame(conn)
            except (ProtocolError, ConnectionClosed, OSError) as e:
                log.debug("frame buruk/terputus: %s", e)
                return
            if h.kind != wire.KIND_REQUEST:
                return
            log.debug("<- method=%d seq=%d body=%s", h.method_id, h.seq, wire.hexdump(body))
            method = BY_ID.get(h.method_id)
            fn = self.handlers.get(h.method_id)
            if method is None or fn is None:
                self._reply(conn, h, Status.UNKNOWN_METHOD, marshal.encode("unknown method"))
                return
            try:
                args, _ = marshal.decode(body)
                if not isinstance(args, list):
                    raise MarshalError("body request harus LIST")
            except MarshalError as e:
                self._reply(conn, h, Status.BAD_REQUEST, marshal.encode(str(e)))
                return

            flags = 0
            if method.at_most_once and self.dedup is not None:
                key = (h.client_id, h.seq)
                state, entry = self.dedup.begin(key)
                if state == DONE:
                    status, rbody, flags = entry.status, entry.body, wire.FLAG_REPLAYED
                elif state == INFLIGHT:
                    e = self.dedup.wait(key, 2 * self.cfg.rpc_timeout_s)
                    if e is None:
                        status, rbody = Status.INTERNAL_ERROR, marshal.encode("request in-flight belum selesai")
                    else:
                        status, rbody, flags = e.status, e.body, wire.FLAG_REPLAYED
                else:
                    status, rbody = self._execute(fn, args, h)
                    self.dedup.finish(key, int(status), rbody, method.id)
                if self.hooks and self.hooks.should_drop(key):
                    log.info("fault: respons dijatuhkan %s seq=%d", h.client_id.hex()[:8], h.seq)
                    return
            else:
                status, rbody = self._execute(fn, args, h)
            self._reply(conn, h, int(status), rbody, flags)
            log.info("%s %s seq=%d status=%d %.1fms%s", method.name, h.client_id.hex()[:8], h.seq, int(status),
                     (time.perf_counter() - t0) * 1000, " REPLAYED" if flags else "")
        except OSError as e:
            log.debug("koneksi error: %s", e)
        finally:
            try:
                conn.close()
            except OSError:
                pass
