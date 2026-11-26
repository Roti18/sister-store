"""Identifier & hashing (kontrak §5): file_id, key K, node_id."""
from __future__ import annotations

import hashlib
import unicodedata


def sha1_int(data: bytes) -> int:
    return int(hashlib.sha1(data).hexdigest(), 16)


def normalize_name(name: str) -> str:
    n = unicodedata.normalize("NFC", name).strip()
    if not n:
        raise ValueError("nama berkas kosong")
    return n


def file_id_for(filename: str) -> str:
    return hashlib.sha1(normalize_name(filename).encode("utf-8")).hexdigest()


def key_for(file_id: str, m: int) -> int:
    return int(file_id, 16) % (2 ** m)


def node_id_for(host: str, port: int, m: int) -> int:
    return sha1_int(f"{host}:{port}".encode()) % (2 ** m)


def even_node_id(i: int, n: int, m: int) -> int:
    return i * ((2 ** m) // n)
