"""Eksepsi RPC & domain. Domain (NotFound dst.) dipetakan server ke status code (kontrak §6.5)."""
from __future__ import annotations


class RpcError(Exception):
    pass


class RpcTimeout(RpcError):
    pass


class RpcConnectionError(RpcError):
    pass


class RpcRemoteError(RpcError):
    def __init__(self, status: int, message: str):
        super().__init__(f"[{status}] {message}")
        self.status = status
        self.message = message


class ProtocolError(RpcError):
    pass


class MarshalError(RpcError):
    pass


class ConnectionClosed(ConnectionError):
    """EOF dini saat membaca frame (dianggap kegagalan koneksi, boleh di-retry)."""


# --- eksepsi domain ---
class NotFound(Exception):
    pass


class IntegrityError(Exception):
    pass


class LoopDetected(Exception):
    pass


class NoRoute(Exception):
    pass
