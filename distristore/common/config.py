"""Config immutable dari env DS_* (kontrak §4). Satu-satunya tempat angka konfigurasi."""
from __future__ import annotations

import os
from dataclasses import dataclass, fields, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Config:
    host: str = "127.0.0.1"
    gateway_port: int = 8080
    coord_port: int = 9000
    node_base_port: int = 8001
    node_count: int = 4
    node_id_mode: str = "hash"
    m_bits: int = 16
    successor_list_size: int = 3
    stabilize_interval_s: float = 1.0
    rpc_timeout_s: float = 2.0
    rpc_retries: int = 2
    rpc_retry_backoff_s: float = 0.1
    lru_capacity: int = 1000
    lease_ttl_s: float = 30.0
    max_upload_bytes: int = 10485760
    mpi_min_files: int = 8
    mpi_workers: int = 3
    dedup_max_entries: int = 10000
    dedup_ttl_s: float = 600.0
    data_dir: str = "./data"
    log_dir: str = "./logs"
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, **overrides) -> "Config":
        vals = {}
        for f in fields(cls):
            raw = os.environ.get("DS_" + f.name.upper())
            if raw is not None:
                vals[f.name] = type(f.default)(raw)
        vals.update(overrides)
        return cls(**vals)

    def with_(self, **kw) -> "Config":
        return replace(self, **kw)

    @property
    def space(self) -> int:
        return 2 ** self.m_bits

    def resolve(self, p: str) -> Path:
        path = Path(p)
        return path if path.is_absolute() else (ROOT / path).resolve()

    @property
    def data_path(self) -> Path:
        return self.resolve(self.data_dir)

    @property
    def log_path(self) -> Path:
        return self.resolve(self.log_dir)
