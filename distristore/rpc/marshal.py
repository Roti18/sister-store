"""Marshalling pass-by-copying little-endian (FR-01, kontrak §6.3). Tanpa pickle/json."""
from __future__ import annotations

import struct
from typing import Any

from .errors import MarshalError

T_NONE, T_INT, T_FLOAT, T_BOOL, T_STR, T_BYTES, T_LIST, T_DICT = range(8)
MAX_DEPTH = 16
MAX_ELEMS = 1_000_000
_I64 = struct.Struct("<q")
_F64 = struct.Struct("<d")
_U32 = struct.Struct("<I")


def encode(value: Any) -> bytes:
    out = bytearray()
    _enc(value, out, 0)
    return bytes(out)


def _enc(v: Any, out: bytearray, depth: int) -> None:
    if depth > MAX_DEPTH:
        raise MarshalError("nest terlalu dalam")
    if v is None:
        out.append(T_NONE)
    elif isinstance(v, bool):  # bool sebelum int
        out.append(T_BOOL)
        out.append(1 if v else 0)
    elif isinstance(v, int):
        if not -(2 ** 63) <= v < 2 ** 63:
            raise MarshalError("int di luar i64")
        out.append(T_INT)
        out += _I64.pack(v)
    elif isinstance(v, float):
        out.append(T_FLOAT)
        out += _F64.pack(v)
    elif isinstance(v, str):
        b = v.encode("utf-8")
        out.append(T_STR)
        out += _U32.pack(len(b)) + b
    elif isinstance(v, (bytes, bytearray, memoryview)):
        b = bytes(v)
        out.append(T_BYTES)
        out += _U32.pack(len(b)) + b
    elif isinstance(v, (list, tuple)):
        out.append(T_LIST)
        out += _U32.pack(len(v))
        for x in v:
            _enc(x, out, depth + 1)
    elif isinstance(v, dict):
        out.append(T_DICT)
        out += _U32.pack(len(v))
        for k, x in v.items():
            if not isinstance(k, str):
                raise MarshalError("kunci dict harus str")
            _enc(k, out, depth + 1)
            _enc(x, out, depth + 1)
    else:
        raise MarshalError(f"tipe tidak didukung: {type(v).__name__}")


def decode(buf: bytes, offset: int = 0) -> tuple[Any, int]:
    budget = [MAX_ELEMS]
    try:
        return _dec(memoryview(buf), offset, 0, budget)
    except (struct.error, IndexError, UnicodeDecodeError, ValueError) as e:
        raise MarshalError(f"buffer rusak: {e}") from e


def _need(buf: memoryview, off: int, n: int) -> None:
    if n < 0 or off + n > len(buf):
        raise MarshalError("panjang melebihi sisa buffer")


def _dec(buf: memoryview, off: int, depth: int, budget: list) -> tuple[Any, int]:
    if depth > MAX_DEPTH:
        raise MarshalError("nest terlalu dalam")
    budget[0] -= 1
    if budget[0] < 0:
        raise MarshalError("terlalu banyak elemen")
    _need(buf, off, 1)
    tag = buf[off]
    off += 1
    if tag == T_NONE:
        return None, off
    if tag == T_BOOL:
        _need(buf, off, 1)
        return buf[off] != 0, off + 1
    if tag == T_INT:
        _need(buf, off, 8)
        return _I64.unpack_from(buf, off)[0], off + 8
    if tag == T_FLOAT:
        _need(buf, off, 8)
        return _F64.unpack_from(buf, off)[0], off + 8
    if tag in (T_STR, T_BYTES):
        _need(buf, off, 4)
        n = _U32.unpack_from(buf, off)[0]
        off += 4
        _need(buf, off, n)
        raw = bytes(buf[off:off + n])
        return (raw.decode("utf-8") if tag == T_STR else raw), off + n
    if tag in (T_LIST, T_DICT):
        _need(buf, off, 4)
        n = _U32.unpack_from(buf, off)[0]
        off += 4
        if n > MAX_ELEMS or n > len(buf) - off:  # tiap elemen >= 1 byte
            raise MarshalError("jumlah elemen tidak masuk akal")
        if tag == T_LIST:
            items = []
            for _ in range(n):
                x, off = _dec(buf, off, depth + 1, budget)
                items.append(x)
            return items, off
        d = {}
        for _ in range(n):
            k, off = _dec(buf, off, depth + 1, budget)
            if not isinstance(k, str):
                raise MarshalError("kunci dict bukan str")
            d[k], off = _dec(buf, off, depth + 1, budget)
        return d, off
    raise MarshalError(f"tag tidak dikenal: {tag}")
