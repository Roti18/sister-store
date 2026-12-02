"""Fixture bersama: blok port bebas, cluster subprocess nyata (node + master [+ MPI]), SSE collector."""
from __future__ import annotations

import json
import os

os.environ.setdefault("DS_NO_DOTENV", "1")  # .env pengembang tidak boleh memengaruhi tes
import random
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from distristore.common.config import Config  # noqa: E402
from distristore.rpc import methods as M  # noqa: E402
from distristore.rpc.client import RpcClient  # noqa: E402
from distristore.rpc.errors import RpcError  # noqa: E402

ARTIFACTS = ROOT / "reports" / "artifacts"


def write_artifact(name: str, data: dict) -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / f"{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")


def wait_until(cond, timeout: float = 10.0, interval: float = 0.1, msg: str = ""):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(interval)
    raise AssertionError(f"timeout menunggu: {msg or cond}")


def _free(port: int) -> bool:
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def find_free_block(n: int) -> int:
    rnd = random.Random(os.getpid() + time.time_ns())
    for _ in range(200):
        base = rnd.randrange(20000, 55000)
        if all(_free(base + i) for i in range(n)):
            return base
    raise RuntimeError("tidak ada blok port bebas")


@pytest.fixture
def free_port_block():
    return find_free_block


class SSE:
    """Mengumpulkan event SSE di thread latar."""

    def __init__(self, url: str):
        self.events: list[dict] = []
        self._stop = threading.Event()
        self._r = None
        self._t = threading.Thread(target=self._run, args=(url,), daemon=True)
        self._t.start()

    def _run(self, url):
        try:
            self._r = requests.get(url, stream=True, timeout=(3, 60))
            for line in self._r.iter_lines(decode_unicode=True):
                if self._stop.is_set():
                    break
                if line and line.startswith("data: "):
                    self.events.append(json.loads(line[6:]))
        except requests.RequestException:
            pass

    def types(self) -> list[str]:
        return [e["type"] for e in list(self.events)]

    def close(self):
        self._stop.set()
        if self._r is not None:
            self._r.close()


class Cluster:
    def __init__(self, tmp: Path, n: int = 4, id_mode: str = "hash", with_master: bool = True, with_mpi: bool = False,
                 extra_env: dict | None = None):
        self.n, self.tmp, self.with_master, self.with_mpi = n, tmp, with_master, with_mpi
        self.base = find_free_block(n + 2)
        self.gateway = self.base + n
        self.coord = self.base + n + 1
        self.env = {**os.environ, "DS_NODE_BASE_PORT": str(self.base), "DS_GATEWAY_PORT": str(self.gateway),
                    "DS_COORD_PORT": str(self.coord), "DS_NODE_COUNT": str(n), "DS_NODE_ID_MODE": id_mode,
                    "DS_DATA_DIR": str(tmp / "data"), "DS_LOG_DIR": str(tmp / "logs"), **(extra_env or {})}
        self.cfg = Config.from_env(node_base_port=self.base, gateway_port=self.gateway, coord_port=self.coord,
                                   node_count=n, node_id_mode=id_mode, data_dir=str(tmp / "data"), log_dir=str(tmp / "logs"))
        self.rpc = RpcClient(self.cfg)
        self.procs: dict[int, subprocess.Popen] = {}
        self.master: subprocess.Popen | None = None
        self.mpi: subprocess.Popen | None = None
        self.node_ids: dict[int, int] = {}

    # ---- util ----
    @property
    def ports(self) -> list[int]:
        return [self.base + i for i in range(self.n)]

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.gateway}"

    def ping(self, i: int):
        try:
            return self.rpc.call("127.0.0.1", self.base + i, M.PING, timeout=0.5, retries=0)["node_id"]
        except RpcError:
            return None

    def _spawn(self, args: list[str], name: str) -> subprocess.Popen:
        (self.tmp / "logs").mkdir(parents=True, exist_ok=True)
        out = open(self.tmp / "logs" / f"{name}.out", "ab")
        return subprocess.Popen([sys.executable, *args], cwd=ROOT, env=self.env, stdout=out, stderr=subprocess.STDOUT)

    def start_node(self, i: int) -> None:
        join = next((self.base + j for j in self.procs if j != i and self.procs[j].poll() is None), None)
        args = ["-m", "distristore.storage", "--index", str(i), "--node-count", str(self.n)]
        if join:
            args += ["--join", f"127.0.0.1:{join}"]
        self.procs[i] = self._spawn(args, f"node_{self.base + i}")
        wait_until(lambda: self.ping(i) is not None, 15, msg=f"node {i} ping")
        self.node_ids[i] = self.ping(i)

    def kill_node(self, i: int) -> None:
        p = self.procs[i]
        p.kill()
        p.wait(5)

    def ring_ok(self) -> bool:
        alive = [i for i in range(self.n) if self.procs[i].poll() is None]
        by_id = {self.ping(i): i for i in alive}
        if None in by_id:
            return False
        cur, seen = alive[0], []
        try:
            for _ in alive:
                seen.append(cur)
                sl = self.rpc.call("127.0.0.1", self.base + cur, M.GET_SUCCESSOR_LIST, timeout=0.5, retries=0)
                cur = by_id[sl[0]["node_id"]]
        except (RpcError, KeyError, IndexError):
            return False
        return len(set(seen)) == len(alive) and cur == alive[0]

    def start(self) -> "Cluster":
        for i in range(self.n):
            self.start_node(i)
            time.sleep(0.2)
        wait_until(self.ring_ok, 30, 0.5, msg="ring stabil")
        if self.with_master:
            self.master = self._spawn(["-m", "distristore.master"], "master")
            wait_until(self._master_up, 20, 0.2, msg="master up")
            wait_until(lambda: requests.get(self.base_url + "/api/v1/telemetry", timeout=2).json()["nodes_up"] == len(self.procs),
                       15, 0.3, msg="registry melihat semua node")
        if self.with_mpi:
            mpiexec = shutil.which("mpiexec")
            self.mpi = subprocess.Popen([mpiexec, "-n", str(1 + self.cfg.mpi_workers), sys.executable, "-m", "distristore.mpi"],
                                        cwd=ROOT, env=self.env, stdout=open(self.tmp / "logs" / "mpi.out", "ab"),
                                        stderr=subprocess.STDOUT)
            wait_until(lambda: requests.get(self.base_url + "/api/v1/telemetry", timeout=2).json()["coordinator"] == "up",
                       30, 0.5, msg="koordinator up")
        return self

    def _master_up(self) -> bool:
        try:
            return requests.get(self.base_url + "/api/v1/telemetry", timeout=1).status_code == 200
        except requests.RequestException:
            return False

    def stop(self) -> None:
        for p in [self.mpi, self.master, *self.procs.values()]:
            if p and p.poll() is None:
                p.terminate()
        for p in [self.mpi, self.master, *self.procs.values()]:
            if p:
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()

    # ---- helper API ----
    def upload(self, name: str, data: bytes) -> requests.Response:
        return requests.post(self.base_url + "/api/v1/files", files={"file": (name, data)}, timeout=30)

    def get(self, file_id: str, **kw) -> requests.Response:
        return requests.get(f"{self.base_url}/api/v1/files/{file_id}", timeout=kw.pop("timeout", 30), **kw)

    def sse(self) -> SSE:
        return SSE(self.base_url + "/api/v1/events")


@pytest.fixture(scope="module")
def cluster(tmp_path_factory):
    c = Cluster(tmp_path_factory.mktemp("cluster"), 4).start()
    yield c
    c.stop()


@pytest.fixture
def fresh_cluster(tmp_path):
    """Cluster baru per test (untuk skenario yang membunuh node)."""
    made = []

    def make(n=4, **kw):
        c = Cluster(tmp_path, n, **kw).start()
        made.append(c)
        return c

    yield make
    for c in made:
        c.stop()


class FakeClock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


@pytest.fixture
def fake_clock():
    return FakeClock()
