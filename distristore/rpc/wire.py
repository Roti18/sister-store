"""Framing + header DSRP 35 byte (kontrak §6.1-6.2)."""
from __future__ import annotations

import socket
import struct
from dataclasses import dataclass

from .errors import ConnectionClosed, ProtocolError

MAGIC = b"DSRP"
VERSION = 1
KIND_REQUEST, KIND_RESPONSE = 1, 2
FLAG_REPLAYED = 1
HEADER = struct.Struct("<4sBBHHB16sQ")
LEN = struct.Struct("<I")
MAX_FRAME = 16 * 1024 * 1024 + 64 * 1024


@dataclass
class Header:
    kind: int
    method_id: int
    status: int = 0
    flags: int = 0
    client_id: bytes = b"\0" * 16
    seq: int = 0


def hexdump(data: bytes, limit: int = 32) -> str:
    s = " ".join(f"{b:02x}" for b in data[:limit])
    return s + (" ..." if len(data) > limit else "")


def recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(min(n - len(buf), 1 << 20))
        if not chunk:
            raise ConnectionClosed("koneksi ditutup di tengah frame")
        buf += chunk
    return bytes(buf)


def send_frame(sock: socket.socket, h: Header, body: bytes) -> None:
    payload = HEADER.pack(MAGIC, VERSION, h.kind, h.method_id, h.status, h.flags, h.client_id, h.seq) + body
    sock.sendall(LEN.pack(len(payload)) + payload)


def recv_frame(sock: socket.socket) -> tuple[Header, bytes]:
    (length,) = LEN.unpack(recv_exact(sock, LEN.size))
    if length > MAX_FRAME:
        raise ProtocolError(f"frame {length} > MAX_FRAME")
    if length < HEADER.size:
        raise ProtocolError("frame lebih kecil dari header")
    raw = recv_exact(sock, length)
    magic, ver, kind, mid, status, flags, cid, seq = HEADER.unpack_from(raw, 0)
    if magic != MAGIC or ver != VERSION or kind not in (KIND_REQUEST, KIND_RESPONSE):
        raise ProtocolError("header tidak valid")
    return Header(kind, mid, status, flags, cid, seq), raw[HEADER.size:]
