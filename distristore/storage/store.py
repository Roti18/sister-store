"""BlobStore: penyimpanan berkas atomic di file system (prompt 03 §A). Nama klien tidak pernah jadi path."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..rpc.errors import IntegrityError, NotFound

__all__ = ["BlobStore", "StoredInfo", "NotFound", "IntegrityError"]
log = logging.getLogger("store")
_HEX40 = re.compile(r"^[0-9a-f]{40}$")


@dataclass
class StoredInfo:
    file_id: str
    size: int
    stored_at: str


def _write_atomic(tmp_dir: Path, final: Path, data: bytes) -> None:
    tmp = tmp_dir / f"{final.name}.{uuid.uuid4().hex}.part"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, final)


class BlobStore:
    def __init__(self, base: Path | str, max_bytes: int = 10 * 1024 * 1024):
        self.base = Path(base)
        self.blobs, self.meta, self.tmp = self.base / "blobs", self.base / "meta", self.base / "tmp"
        self.max_bytes = max_bytes
        for d in (self.blobs, self.meta, self.tmp):
            d.mkdir(parents=True, exist_ok=True)
        self._locks = [threading.Lock() for _ in range(256)]

    def _lock(self, file_id: str) -> threading.Lock:
        return self._locks[int(file_id[:4], 16) % 256]

    @staticmethod
    def _check_id(file_id: str) -> None:
        if not isinstance(file_id, str) or not _HEX40.match(file_id):
            raise ValueError("file_id harus 40 hex huruf kecil")

    def recover(self) -> int:
        """Bersihkan tmp/ dan blob yatim (tanpa meta). Mengembalikan jumlah yatim yang dihapus."""
        for p in self.tmp.iterdir():
            p.unlink(missing_ok=True)
        n = 0
        for p in self.blobs.glob("*.bin"):
            if not (self.meta / (p.stem + ".json")).exists():
                p.unlink(missing_ok=True)
                n += 1
        return n

    def put(self, file_id: str, key: int, filename: str, sha256: str, payload: bytes,
            client_id: str = "", seq: int = 0) -> StoredInfo:
        self._check_id(file_id)
        if len(payload) > self.max_bytes:
            raise ValueError("payload melebihi batas")
        if hashlib.sha256(payload).hexdigest() != sha256:
            raise IntegrityError("sha256 payload tidak cocok")
        stored_at = datetime.now().astimezone().isoformat(timespec="seconds")
        meta = {"file_id": file_id, "key": key, "filename": filename, "size": len(payload), "sha256": sha256,
                "stored_at": stored_at, "client_id": client_id, "seq": seq, "schema_version": 1}
        with self._lock(file_id):
            _write_atomic(self.tmp, self.blobs / f"{file_id}.bin", payload)
            _write_atomic(self.tmp, self.meta / f"{file_id}.json", json.dumps(meta).encode("utf-8"))  # commit marker
            if os.name != "nt":
                fd = os.open(self.base, os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        return StoredInfo(file_id, len(payload), stored_at)

    def get(self, file_id: str) -> tuple[dict, bytes]:
        self._check_id(file_id)
        with self._lock(file_id):
            try:
                meta = json.loads((self.meta / f"{file_id}.json").read_text(encoding="utf-8"))
                data = (self.blobs / f"{file_id}.bin").read_bytes()
            except FileNotFoundError:
                raise NotFound(file_id) from None
        if hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise IntegrityError("blob rusak (sha256 tidak cocok)")
        return meta, data

    def delete(self, file_id: str) -> bool:
        """Hapus berkas. meta dihapus dulu (commit marker) agar crash di tengah tidak meninggalkan berkas 'setengah ada'."""
        self._check_id(file_id)
        with self._lock(file_id):
            m = self.meta / f"{file_id}.json"
            if not m.exists():
                raise NotFound(file_id)
            m.unlink()
            (self.blobs / f"{file_id}.bin").unlink(missing_ok=True)
        return True

    def exists(self, file_id: str) -> bool:
        self._check_id(file_id)
        return (self.meta / f"{file_id}.json").exists() and (self.blobs / f"{file_id}.bin").exists()

    def list(self) -> list[dict]:
        out = []
        for p in sorted(self.meta.glob("*.json")):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                log.warning("meta korup diabaikan: %s", p.name)
        return out
