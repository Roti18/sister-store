"""REST: upload/download, 400/404/413, header X-*, SSE, paralel, nama berkas jahat."""
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

from conftest import wait_until
from distristore.common.ids import file_id_for

pytestmark = pytest.mark.integration


def test_upload_download_identical(cluster):
    data = os.urandom(100_000)
    r = cluster.upload("laporan.pdf", data)
    assert r.status_code == 200
    j = r.json()
    assert j["file_id"] == file_id_for("laporan.pdf") and j["sha256"] == hashlib.sha256(data).hexdigest()
    g = cluster.get(j["file_id"])
    assert g.status_code == 200 and g.content == data
    for h in ("X-Resolve-Source", "X-Resolve-Time-Ms", "X-DHT-Hops", "X-Checksum-SHA256", "X-Served-By-Node"):
        assert h in g.headers
    assert g.headers["X-Checksum-SHA256"] == j["sha256"]


def test_same_name_overwrites(cluster):
    cluster.upload("sama.txt", b"versi 1")
    r = cluster.upload("sama.txt", b"versi 2 lebih baru")
    assert cluster.get(r.json()["file_id"]).content == b"versi 2 lebih baru"


def test_size_limits_and_errors(cluster):
    assert cluster.upload("sepuluh.bin", b"x" * 10 * 1024 * 1024).status_code == 200
    assert cluster.upload("lebih.bin", b"x" * (10 * 1024 * 1024 + 1)).status_code == 413
    assert requests.post(cluster.base_url + "/api/v1/files", timeout=10).status_code == 400
    assert cluster.get("ZZ" * 20).status_code == 400
    assert cluster.get("A" * 40).status_code == 400  # huruf besar ditolak
    r = cluster.get("0" * 40)
    assert r.status_code == 404 and r.json()["error"] == "not_found"


def test_malicious_filename_roundtrip(cluster):
    name = "<img src=x onerror=alert(1)>.txt"
    j = cluster.upload(name, b"xss").json()
    names = [f["filename"] for f in requests.get(cluster.base_url + "/api/v1/files").json()["files"]]
    assert name in names and cluster.get(j["file_id"]).content == b"xss"


def test_telemetry_metrics_index_page(cluster):
    t = requests.get(cluster.base_url + "/api/v1/telemetry").json()
    assert t["master"] == "up" and t["nodes_up"] == 4 and len(t["nodes"]) == 4
    m = requests.get(cluster.base_url + "/api/v1/metrics").json()
    assert {"cache", "dht", "resolve_ms", "rpc"} <= set(m)
    idx = requests.get(cluster.base_url + "/api/v1/files").json()
    assert idx["nodes_queried"] == 4 and idx["nodes_failed"] == []
    page = requests.get(cluster.base_url + "/")
    assert page.status_code == 200 and "DistriStore" in page.text


def test_sse_events_on_upload(cluster):
    sse = cluster.sse()
    try:
        wait_until(lambda: sse._r is not None, 5)
        cluster.upload("sse-test.txt", b"sse")
        wait_until(lambda: {"dht.lookup", "file.stored"} <= set(sse.types()), 3, 0.1, msg="event SSE < 1 s")
    finally:
        sse.close()


def test_50_parallel_no_5xx(cluster):
    def one(i):
        r = cluster.upload(f"par-{i}.bin", os.urandom(2000))
        g = cluster.get(r.json()["file_id"])
        return r.status_code, g.status_code

    with ThreadPoolExecutor(25) as ex:
        res = list(ex.map(one, range(50)))
    assert all(a == 200 and b == 200 for a, b in res)
