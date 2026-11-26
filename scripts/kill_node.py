"""Matikan satu storage node (uji fault / demo): kill_node.py --index 2 [--signal KILL|TERM]."""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from distristore.common.venv_guard import ensure_venv  # noqa: E402

ensure_venv()

from distristore.common.config import Config  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int, required=True)
    ap.add_argument("--signal", choices=["KILL", "TERM"], default="KILL")
    a = ap.parse_args()
    pidfile = ROOT / "data" / "cluster.pids"
    if not pidfile.exists():
        print("data/cluster.pids tidak ada; cluster belum dijalankan lewat launch_cluster")
        return 1
    port = Config.from_env().node_base_port + a.index
    e = next((x for x in json.loads(pidfile.read_text()) if x["name"] == f"node_{port}"), None)
    if not e:
        print(f"node_{port} tidak ada di pidfile")
        return 1
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(e["pid"]), "/T", "/F"], capture_output=True)
    else:
        os.kill(e["pid"], signal.SIGKILL if a.signal == "KILL" else signal.SIGTERM)
    print(f"node {a.index} (pid {e['pid']}, port {port}) dimatikan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
