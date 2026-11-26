"""Launcher cluster: start | stop | status | restart-node --index i (prompt 12).

Semua child dijalankan dengan sys.executable (interpreter venv). PID disimpan di data/cluster.pids.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from distristore.common.venv_guard import ensure_venv  # noqa: E402

ensure_venv()

from distristore.common.config import Config  # noqa: E402
from distristore.rpc import methods as M  # noqa: E402
from distristore.rpc.client import RpcClient  # noqa: E402
from distristore.rpc.errors import RpcError  # noqa: E402

PIDFILE = ROOT / "data" / "cluster.pids"
cfg = Config.from_env()
rpc = RpcClient(cfg)


def load() -> list[dict]:
    return json.loads(PIDFILE.read_text()) if PIDFILE.exists() else []


def save(entries: list[dict]) -> None:
    PIDFILE.parent.mkdir(parents=True, exist_ok=True)
    PIDFILE.write_text(json.dumps(entries, indent=1))


def spawn(name: str, cmd: list[str], env_extra: dict, port: int) -> dict:
    (ROOT / "logs").mkdir(exist_ok=True)
    log = open(ROOT / "logs" / f"{name}.out.log", "ab")
    kw = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env={**os.environ, **env_extra}, **kw)
    return {"name": name, "pid": p.pid, "port": port, "cmd": cmd}


def alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill(pid: int, force: bool = False) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        else:
            os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
    except OSError:
        pass


def ping(port: int):
    try:
        return rpc.call(cfg.host, port, M.PING, timeout=0.5, retries=0)["node_id"]
    except RpcError:
        return None


def wait_ping(port: int, timeout: float = 15) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if ping(port) is not None:
            return True
        time.sleep(0.2)
    return False


def ring_stable(ports: list[int], timeout: float = 30) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            ids = {p: ping(p) for p in ports}
            by_id = {v: k for k, v in ids.items()}
            seen, cur = [], ports[0]
            for _ in ports:
                seen.append(cur)
                sl = rpc.call(cfg.host, cur, M.GET_SUCCESSOR_LIST, timeout=0.5, retries=0)
                nxt = by_id.get(sl[0]["node_id"])
                if nxt is None:
                    break
                cur = nxt
            if len(set(seen)) == len(ports) and cur == ports[0]:
                return True
        except (RpcError, KeyError, IndexError):
            pass
        time.sleep(0.5)
    return False


def node_cmd(i: int, n: int, join_port: int | None) -> list[str]:
    cmd = [sys.executable, "-m", "distristore.storage", "--index", str(i), "--node-count", str(n)]
    if join_port:
        cmd += ["--join", f"{cfg.host}:{join_port}"]
    return cmd


def cmd_start(a) -> int:
    if any(alive(e["pid"]) for e in load()):
        print("cluster sudah berjalan; jalankan 'stop' dulu")
        return 1
    n, env = a.nodes, {"DS_NODE_COUNT": str(a.nodes), "DS_NODE_ID_MODE": a.id_mode}
    entries, base = [], cfg.node_base_port
    for i in range(n):
        e = spawn(f"node_{base + i}", node_cmd(i, n, None if i == 0 else base), env, base + i)
        entries.append(e)
        save(entries)
        if not wait_ping(base + i):
            print(f"node {i} gagal start, lihat logs/node_{base + i}.out.log")
            return 1
        time.sleep(0.3)
    print("menunggu ring stabil...")
    if not ring_stable([base + i for i in range(n)]):
        print("peringatan: ring belum stabil dalam 30 s")
    mpiexec = shutil.which("mpiexec")
    if a.no_mpi or not mpiexec:
        print("MPI dilewati (" + ("--no-mpi" if a.no_mpi else "mpiexec tidak ada") + "): job batch mode lokal")
    else:
        cmd = [mpiexec, "-n", str(1 + cfg.mpi_workers), sys.executable, "-m", "distristore.mpi"]
        entries.append(spawn("mpi", cmd, env, cfg.coord_port))
        save(entries)
    entries.append(spawn("master", [sys.executable, "-m", "distristore.master"], env, cfg.gateway_port))
    save(entries)
    wait_ping(base)
    print(f"selesai. Buka http://{cfg.host}:{cfg.gateway_port}/")
    return 0


def cmd_stop(_a) -> int:
    entries = load()
    for e in reversed(entries):
        kill(e["pid"])
    end = time.time() + 5
    while time.time() < end and any(alive(e["pid"]) for e in entries):
        time.sleep(0.2)
    for e in entries:
        if alive(e["pid"]):
            kill(e["pid"], force=True)
    PIDFILE.unlink(missing_ok=True)
    print(f"{len(entries)} proses dihentikan")
    return 0


def cmd_status(_a) -> int:
    print(f"{'nama':<14}{'pid':<8}{'port':<7}{'hidup':<7}ping")
    for e in load():
        p = ping(e["port"]) if e["name"].startswith("node_") else "-"
        print(f"{e['name']:<14}{e['pid']:<8}{e['port']:<7}{str(alive(e['pid'])):<7}{p}")
    return 0


def cmd_restart(a) -> int:
    entries = load()
    n = int(next((e["cmd"][e["cmd"].index("--node-count") + 1] for e in entries if "--node-count" in e["cmd"]), cfg.node_count))
    port = cfg.node_base_port + a.index
    old = next((e for e in entries if e["name"] == f"node_{port}"), None)
    if old:
        kill(old["pid"], force=True)
        entries.remove(old)
    join = next((e["port"] for e in entries if e["name"].startswith("node_") and ping(e["port"]) is not None), None)
    env = {"DS_NODE_COUNT": str(n), "DS_NODE_ID_MODE": os.environ.get("DS_NODE_ID_MODE", "hash")}
    entries.append(spawn(f"node_{port}", node_cmd(a.index, n, join), env, port))
    save(entries)
    print("node di-restart" if wait_ping(port) else "node gagal start")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--nodes", type=int, default=cfg.node_count)
    s.add_argument("--no-mpi", action="store_true")
    s.add_argument("--id-mode", choices=["hash", "even"], default=cfg.node_id_mode)
    sub.add_parser("stop")
    sub.add_parser("status")
    r = sub.add_parser("restart-node")
    r.add_argument("--index", type=int, required=True)
    a = ap.parse_args()
    return {"start": cmd_start, "stop": cmd_stop, "status": cmd_status, "restart-node": cmd_restart}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
