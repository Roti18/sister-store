"""REST tambahan dari panduan dosen: GET /search, DELETE file, Conditional GET (ETag), DELETE job."""
import time

import pytest
import requests

from conftest import wait_until
from distristore.common.ids import file_id_for

pytestmark = pytest.mark.integration


def test_search_exact_and_substring(cluster):
    cluster.upload("laporan-akhir.pdf", b"a")
    cluster.upload("laporan-awal.pdf", b"b")
    r = requests.get(cluster.base_url + "/api/v1/search", params={"q": "laporan-akhir.pdf"}, timeout=5).json()
    assert r["count"] == 1 and r["exact"]["file_id"] == file_id_for("laporan-akhir.pdf")
    r = requests.get(cluster.base_url + "/api/v1/search", params={"q": "LAPORAN"}, timeout=5).json()
    assert r["count"] >= 2 and r["exact"] is None
    assert requests.get(cluster.base_url + "/api/v1/search", timeout=5).status_code == 400


def test_delete_file(cluster):
    fid = cluster.upload("hapus-aku.txt", b"bye").json()["file_id"]
    assert cluster.get(fid).status_code == 200
    d = requests.delete(f"{cluster.base_url}/api/v1/files/{fid}", timeout=10)
    assert d.status_code == 200 and d.json()["deleted"] is True
    assert cluster.get(fid).status_code == 404
    assert requests.delete(f"{cluster.base_url}/api/v1/files/{fid}", timeout=10).status_code == 404
    assert requests.delete(f"{cluster.base_url}/api/v1/files/xyz", timeout=10).status_code == 400


def test_conditional_get_etag(cluster):
    fid = cluster.upload("etag.txt", b"isi tetap").json()["file_id"]
    g = cluster.get(fid)
    etag = g.headers["ETag"]
    g2 = cluster.get(fid, headers={"If-None-Match": etag})
    assert g2.status_code == 304 and g2.content == b""
    cluster.upload("etag.txt", b"isi berubah")
    assert cluster.get(fid, headers={"If-None-Match": etag}).status_code == 200


def test_delete_job_cancel_and_if_modified_since(fresh_cluster):
    c = fresh_cluster(4, extra_env={"DS_TEST_WORKER_DELAY_MS": "300"})
    for i in range(6):
        c.upload(f"j{i}.txt", b"x%d" % i)
    jid = requests.post(c.base_url + "/api/v1/jobs", json={"type": "verify_checksum"}, timeout=5).json()["job_id"]
    d = requests.delete(f"{c.base_url}/api/v1/jobs/{jid}", timeout=5)
    assert d.status_code == 200 and d.json()["status"] == "cancelled"
    assert requests.delete(f"{c.base_url}/api/v1/jobs/nope", timeout=5).status_code == 404
    j2 = requests.post(c.base_url + "/api/v1/jobs", json={"type": "size_index"}, timeout=5).json()["job_id"]
    wait_until(lambda: requests.get(f"{c.base_url}/api/v1/jobs/{j2}", timeout=5).json()["status"] == "done", 15)
    r = requests.get(f"{c.base_url}/api/v1/jobs/{j2}", timeout=5)
    lm = r.headers["Last-Modified"]
    assert requests.get(f"{c.base_url}/api/v1/jobs/{j2}", headers={"If-Modified-Since": lm}, timeout=5).status_code == 304
