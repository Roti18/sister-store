"""Klien RPC ke koordinator MPI (rank 0, port DS_COORD_PORT)."""
from __future__ import annotations

from ..common.config import Config
from ..rpc import methods as M
from ..rpc.client import RpcClient
from ..rpc.errors import RpcError


class CoordinatorClient:
    def __init__(self, cfg: Config, rpc: RpcClient):
        self.cfg, self.rpc = cfg, rpc

    def ping(self) -> bool:
        try:
            self.rpc.call(self.cfg.host, self.cfg.coord_port, M.PING, timeout=0.5, retries=0)
            return True
        except RpcError:
            return False

    def submit(self, job_id: str, job_type: str, files: list[dict]):
        return self.rpc.call(self.cfg.host, self.cfg.coord_port, M.JOB_SUBMIT, job_id, job_type, files)

    def status(self, job_id: str) -> dict:
        return self.rpc.call(self.cfg.host, self.cfg.coord_port, M.JOB_STATUS, job_id, timeout=1.0, retries=0)
