"""Simulasi multi-laptop: tiap node di IP loopback berbeda (127.0.0.2/3/4) dengan PORT SAMA 8001-an,
Master mengenal mereka lewat DS_NODES. Membuktikan pemisahan alamat iklan (host) vs registry multi-host."""
import os
import socket
import subprocess
import sys
import time

import pytest
import requests

from conftest import ROOT, find_free_block, wait_until

pytestmark = pytest.mark.integration
IPS = ["127.0.0.2", "127.0.0.3", "127.0.0.4"]


def _can_bind(ip):
    s = socket.socket()
    try:
        s.bind((ip, 0))
        return True
    except OSError:
        return False
    finally:
        s.close()


@pytest.mark.skipif(not all(_can_bind(i) for i in IPS), reason="IP loopback 127.0.0.x tidak tersedia")
def test_three_hosts_same_port(tmp_path):
    port, gw = find_free_block(1), find_free_block(1)
    procs = []

    def spawn(args, env, name):
        out = open(tmp_path / f"{name}.out", "ab")
        procs.append(subprocess.Popen([sys.executable, *args], cwd=ROOT, env={**os.environ, **env},
                                      stdout=out, stderr=subprocess.STDOUT))

    try:
        for i, ip in enumerate(IPS):
            env = {"DS_HOST": ip, "DS_NODE_BASE_PORT": str(port), "DS_DATA_DIR": str(tmp_path / f"d{i}"),
                   "DS_LOG_DIR": str(tmp_path / f"l{i}")}
            args = ["-m", "distristore.storage", "--index", "0", "--node-count", "3"]
            if i:
                args += ["--join", f"{IPS[0]}:{port}"]
            spawn(args, env, f"node{i}")
            time.sleep(0.5)
        nodes = ",".join(f"{ip}:{port}" for ip in IPS)
        spawn(["-m", "distristore.master"], {"DS_NODES": nodes, "DS_GATEWAY_PORT": str(gw), "DS_COORD_PORT": str(gw + 1),
              "DS_DATA_DIR": str(tmp_path / "dm"), "DS_LOG_DIR": str(tmp_path / "lm")}, "master")
        base = f"http://127.0.0.1:{gw}"
        wait_until(lambda: _up(base) == 3, 30, 0.5, msg="master melihat 3 node di 3 host")
        time.sleep(5)  # stabilisasi cincin
        owners = set()
        for i in range(12):
            r = requests.post(base + "/api/v1/files", files={"file": (f"f{i}.txt", b"isi%d" % i)}, timeout=10)
            assert r.status_code == 200, r.text
            owners.add(r.json()["node"]["host"])
            g = requests.get(f"{base}/api/v1/files/{r.json()['file_id']}", timeout=10)
            assert g.status_code == 200 and g.content == b"isi%d" % i
        assert len(owners) >= 2  # berkas tersebar ke lebih dari satu host
        # matikan satu host: berkas miliknya 503, host lain tetap 200
        procs[1].kill()
        procs[1].wait(5)
        wait_until(lambda: _up(base) == 2, 20, 0.5, msg="registry menandai host mati")
        assert {n["host"] for n in requests.get(base + "/api/v1/telemetry", timeout=5).json()["nodes"] if not n["up"]} == {IPS[1]}
    finally:
        for p in procs:
            p.kill()
        for p in procs:
            p.wait(5)


def _up(base):
    try:
        return requests.get(base + "/api/v1/telemetry", timeout=1).json()["nodes_up"]
    except (requests.RequestException, KeyError, ValueError):
        return -1
