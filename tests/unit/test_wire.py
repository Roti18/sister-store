"""FR-01: framing, partial read, frame oversize, header 35 byte."""
import socket
import threading

import pytest

from distristore.rpc import wire
from distristore.rpc.errors import ConnectionClosed, ProtocolError

pytestmark = pytest.mark.unit


def test_header_size():
    assert wire.HEADER.size == 35


def test_roundtrip_and_partial_read():
    a, b = socket.socketpair()
    h = wire.Header(wire.KIND_REQUEST, 3, 0, 0, b"c" * 16, 42)
    payload = wire.HEADER.pack(wire.MAGIC, 1, 1, 3, 0, 0, b"c" * 16, 42) + b"BODY"
    raw = wire.LEN.pack(len(payload)) + payload

    def slow():
        for i in range(len(raw)):  # 1 byte per send
            a.send(raw[i:i + 1])

    t = threading.Thread(target=slow)
    t.start()
    h2, body = wire.recv_frame(b)
    t.join()
    assert (h2.method_id, h2.seq, h2.client_id, body) == (3, 42, b"c" * 16, b"BODY")
    a.close(); b.close()


def test_oversize_frame_rejected():
    a, b = socket.socketpair()
    a.sendall(wire.LEN.pack(wire.MAX_FRAME + 1))
    with pytest.raises(ProtocolError):
        wire.recv_frame(b)
    a.close(); b.close()


def test_bad_magic_and_eof():
    a, b = socket.socketpair()
    payload = wire.HEADER.pack(b"XXXX", 1, 1, 1, 0, 0, b"\0" * 16, 0)
    a.sendall(wire.LEN.pack(len(payload)) + payload)
    with pytest.raises(ProtocolError):
        wire.recv_frame(b)
    a.close()
    with pytest.raises(ConnectionClosed):
        wire.recv_exact(b, 4)
    b.close()


def test_hexdump():
    assert wire.hexdump(bytes(range(40)), 4).startswith("00 01 02 03")
