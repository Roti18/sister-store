"""FR-04 / RSK-03: job batch. Tes MPI di-skip (dengan alasan) bila mpiexec/mpi4py tidak ada."""
import ast
import shutil
import time
from pathlib import Path

import pytest
import requests

from conftest import Cluster, wait_until
from distristore.mpi import tasks

ROOT = Path(__file__).resolve().parents[2]
HAS_MPI = bool(shutil.which("mpiexec"))
need_mpi = pytest.mark.skipif(not HAS_MPI, reason="mpiexec tidak ada di PATH (MPI sistem belum terpasang)")


def post_job(c, t):
    t0 = time.perf_counter()
    r = requests.post(c.base_url + "/api/v1/jobs", json={"type": t}, timeout=5)
    return r, (time.perf_counter() - t0) * 1000


def finish(c, job_id, timeout=60):
    def done():
        j = requests.get(f"{c.base_url}/api/v1/jobs/{job_id}", timeout=5).json()
        return j if j["status"] in ("done", "failed") else None
    return wait_until(done, timeout, 0.5, msg="job selesai")


# ---- tes murni (tanpa MPI) ----
@pytest.mark.unit
def test_merge_results():
    r = {"checked": 2, "ok": 1, "mismatched": ["a"], "unreachable": []}
    assert tasks.merge_results("verify_checksum", [r, r, {}])["checked"] == 4
    assert tasks.merge_results("verify_checksum", [])["checked"] == 0
    s = {"total_files": 1, "total_bytes": 5, "per_node": {"1": {"files": 1, "bytes": 5}}}
    assert tasks.merge_results("size_index", [s, s])["per_node"]["1"] == {"files": 2, "bytes": 10}


def test_mpi_source_uses_required_calls():
    src = "\n".join(p.read_text(encoding="utf-8").lower() for p in (ROOT / "distristore" / "mpi").glob("*.py"))
    for call in ("isend", "irecv", "scatter", "gather", "bcast", "reduce"):
        assert call in src
    assert "multiprocessing" not in src


def test_small_job_runs_local(fresh_cluster):
    c = fresh_cluster(4)
    for i in range(3):
        c.upload(f"kecil-{i}.txt", b"data%d" % i)
    r, ms = post_job(c, "verify_checksum")
    assert r.status_code == 202 and r.json()["mode"] == "local" and ms < 100 + 400  # + overhead list_files
    j = finish(c, r.json()["job_id"])
    assert j["status"] == "done" and j["result"]["checked"] == 3 and j["result"]["ok"] == 3


def test_30_files_local_when_no_coordinator(fresh_cluster):
    """Degradasi anggun: koordinator tidak ada -> mode local, hasil benar (checked == 30)."""
    c = fresh_cluster(4)
    for i in range(30):
        c.upload(f"batch-{i}.bin", bytes([i]) * 500)
    r, _ = post_job(c, "verify_checksum")
    assert r.json()["mode"] == "local"
    j = finish(c, r.json()["job_id"])
    assert j["result"]["checked"] == 30 and j["result"]["ok"] == 30 and not j["result"]["mismatched"]
    r2, _ = post_job(c, "size_index")
    j2 = finish(c, r2.json()["job_id"])
    assert j2["result"]["total_files"] == 30 and j2["result"]["total_bytes"] == 15000


def test_bad_job_type(fresh_cluster):
    c = fresh_cluster(4)
    assert requests.post(c.base_url + "/api/v1/jobs", json={"type": "x"}).status_code == 400
    assert requests.get(c.base_url + "/api/v1/jobs/nope").status_code == 404


# ---- tes MPI nyata ----
@need_mpi
@pytest.mark.mpi
def test_mpi_functional_and_log(tmp_path):
    c = Cluster(tmp_path, 4, with_mpi=True).start()
    try:
        for i in range(30):
            c.upload(f"mpi-{i}.bin", bytes([i]) * 800)
        r, ms = post_job(c, "verify_checksum")
        assert r.status_code == 202 and r.json()["mode"] == "mpi" and ms < 100 + 400
        j = finish(c, r.json()["job_id"])
        assert j["result"]["checked"] == 30 and j["result"]["mpi"]["files_reduced"] == 30
        log = (tmp_path / "logs" / "mpi_rank0.log").read_text()
        for w in ("MPI Isend", "MPI Irecv", "MPI Bcast", "MPI Scatter", "MPI Gather", "MPI Reduce"):
            assert w in log
        r2, _ = post_job(c, "size_index")  # dua job berurutan, tanpa deadlock
        r3, _ = post_job(c, "size_index")
        assert finish(c, r2.json()["job_id"])["status"] == "done" and finish(c, r3.json()["job_id"])["status"] == "done"
    finally:
        c.stop()


@need_mpi
@pytest.mark.mpi
def test_mpi_nonblocking_for_gateway(tmp_path):
    c = Cluster(tmp_path, 4, with_mpi=True, extra_env={"DS_TEST_WORKER_DELAY_MS": "200"}).start()
    try:
        for i in range(24):
            c.upload(f"slow-{i}.bin", b"s" * 300)
        r, _ = post_job(c, "verify_checksum")
        for _ in range(20):
            for path in ("/api/v1/files", "/api/v1/telemetry"):
                t0 = time.perf_counter()
                assert requests.get(c.base_url + path, timeout=5).status_code == 200
                assert (time.perf_counter() - t0) < 0.3
        finish(c, r.json()["job_id"])
    finally:
        c.stop()
