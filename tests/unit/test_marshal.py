"""FR-01: marshalling round-trip, little-endian, fuzz."""
import random

import pytest

from distristore.rpc import marshal
from distristore.rpc.errors import MarshalError

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("v", [None, True, False, 0, 1, -1, 2 ** 63 - 1, -(2 ** 63), 3.14, "", "héllo ✓ 日本",
                               b"", b"\x00\xff" * 10, [], [1, [2, [3]]], {}, {"a": 1, "b": {"c": [None, b"x"]}}])
def test_roundtrip(v):
    out, off = marshal.decode(marshal.encode(v))
    assert out == v and type(out) is type(v)


def test_bytes_1mib():
    b = bytes(range(256)) * 4096
    assert marshal.decode(marshal.encode(b))[0] == b


def test_little_endian_exact_bytes():
    assert marshal.encode(1) == bytes([1, 1, 0, 0, 0, 0, 0, 0, 0])


def test_bool_not_int():
    assert marshal.encode(True)[0] == marshal.T_BOOL


def test_unsupported_and_overflow():
    for bad in (object(), {1: 2}, 2 ** 63, {"a": {1, 2}}):
        with pytest.raises(MarshalError):
            marshal.encode(bad)


def test_depth_limit():
    v = []
    for _ in range(30):
        v = [v]
    with pytest.raises(MarshalError):
        marshal.encode(v)


def test_fuzz_only_marshal_error():
    rnd = random.Random(1234)
    good = marshal.encode({"k": [1, "abc", b"zz", {"x": None}]})
    for _ in range(10000):
        r = rnd.random()
        if r < 0.4:
            buf = bytes(rnd.randrange(256) for _ in range(rnd.randrange(0, 64)))
        elif r < 0.7:
            buf = good[:rnd.randrange(0, len(good))]
        else:
            b = bytearray(good)
            b[rnd.randrange(len(b))] = rnd.randrange(256)
            buf = bytes(b)
        try:
            marshal.decode(buf)
        except MarshalError:
            pass


def test_huge_length_rejected_without_alloc():
    with pytest.raises(MarshalError):
        marshal.decode(bytes([marshal.T_BYTES]) + (2 ** 32 - 1).to_bytes(4, "little"))
    with pytest.raises(MarshalError):
        marshal.decode(bytes([marshal.T_LIST]) + (2 ** 32 - 1).to_bytes(4, "little"))
