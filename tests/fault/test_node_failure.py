"""Fault tolerance (kriteria kelulusan 4): kill -9 node pemilik -> 503, Master hidup, node lain tetap 200, pemulihan."""
import os
import threading
import time

import pytest
import requests

from conftest import wait_until, write_artifact

pytestmark = pytest.mark.fault
RETRIES, TIMEOUT = 2, 2.0


def test_kill_owner_node_scenario(fresh_cluster):
    c = fresh_cluster(4)
    files = {}  # file_id -> (name, data, owner port)
    for i in range(40):
        name, data = f"f-{i}.bin", os.urandom(1500)
        j = c.upload(name, data).json()
        files[j["file_id"]] = (name, data, j["node"]["port"])
        assert c.get(j["file_id"]).content == data  # masuk cache
    by_port: dict[int, list] = {}
    for fid, (_, _, port) in files.items():
        by_port.setdefault(port, []).append(fid)
    x_port = next(iter(by_port))
    x_idx = x_port - c.base
    other = next(f for f, (_, _, p) in files.items() if p != x_port)
    sse = c.sse()
    wait_until(lambda: sse._r is not None, 5)

    t_kill = time.time()
    c.kill_node(x_idx)

    t0 = time.time()
    r = c.get(by_port[x_port][0])
    t_503 = time.time() - t0
    assert r.status_code == 503 and r.json()["error"] == "service_unavailable"
    assert t_503 <= (RETRIES + 1) * TIMEOUT + 2
    assert requests.get(c.base_url + "/api/v1/telemetry", timeout=2).status_code == 200  # Master hidup
    assert c.get(other).content == files[other][1]  # node lain tetap 200

    def marked_down():
        t = requests.get(c.base_url + "/api/v1/telemetry").json()
        return any(n["port"] == x_port and not n["up"] for n in t["nodes"])
    wait_until(marked_down, 5, 0.3, msg="telemetry menandai node down")
    t_down = time.time() - t_kill
    wait_until(lambda: {"rpc.retry", "rpc.timeout", "node.down", "cache.invalidate_node"} <= set(sse.types()), 5,
               msg="event fault di SSE")
    assert requests.get(c.base_url + "/api/v1/metrics").json()["cache"]["invalidations"] >= 1

    # upload ke node mati -> 503 (bukan crash); upload ke node hidup tetap 200
    ups = [c.upload(f"coba-{i}.bin", b"x").status_code for i in range(30)]
    assert set(ups) <= {200, 503} and 200 in ups

    # pemulihan: start ulang index sama -> node.up, data lama 200
    t_restart = time.time()
    c.start_node(x_idx)
    wait_until(lambda: "node.up" in sse.types(), 15, 0.3, msg="node.up")
    t_up = time.time() - t_restart
    fid = by_port[x_port][0]
    wait_until(lambda: c.get(fid).status_code == 200, 15, 0.5, msg="data lama kembali 200")
    assert c.get(fid).content == files[fid][1]
    sse.close()
    write_artifact("fault_timeline", {"kill_to_503_s": round(t_503, 2), "kill_to_telemetry_down_s": round(t_down, 2),
                                      "restart_to_node_up_s": round(t_up, 2), "events": sorted(set(sse.types()))})


def test_kill_during_large_download(fresh_cluster):
    c = fresh_cluster(4)
    data = os.urandom(8 * 1024 * 1024)
    j = c.upload("besar.bin", data).json()
    idx = j["node"]["port"] - c.base
    result = {}

    def dl():
        try:
            result["r"] = requests.get(f"{c.base_url}/api/v1/files/{j['file_id']}", timeout=30)
        except requests.RequestException as e:
            result["err"] = e

    t = threading.Thread(target=dl)
    t.start()
    c.kill_node(idx)
    t.join(30)
    assert "r" in result and result["r"].status_code in (200, 503) or "err" in result
    assert requests.get(c.base_url + "/api/v1/telemetry", timeout=2).status_code == 200
