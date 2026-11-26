# Traceability

Status: **DITULIS** = kode dan tes sudah ada; **TERUJI** = tes sudah dijalankan dan hijau (isi saat gate dijalankan, lihat `PROGRESS.md`).

| Requirement | Modul | File test | Status |
|---|---|---|---|
| FR-01 | `rpc/marshal.py`, `rpc/wire.py` | `tests/unit/test_marshal.py`, `test_wire.py`, `test_no_http.py` | DITULIS |
| FR-02 | `rpc/dedup.py`, `rpc/server.py` | `tests/unit/test_dedup.py`, `tests/integration/test_rpc_net.py`, `test_duplicate_store.py` | DITULIS |
| FR-03 | `chord/*` | `tests/unit/test_chord_ring.py`, `tests/integration/test_chord_network.py` | DITULIS |
| FR-04 | `mpi/*`, `master/jobs.py` | `tests/integration/test_mpi_jobs.py` (butuh `mpiexec`) | DITULIS, MPI belum bisa diuji (mpiexec tidak ada) |
| FR-05 | `master/lru_cache.py` | `tests/unit/test_lru_cache.py`, `tests/integration/test_lease_realtime.py` (slow) | DITULIS |
| Kriteria 1 (< 100 ms) | `master/service.py`, `lru_cache.py` | `tests/integration/test_latency.py` | DITULIS |
| Kriteria 2 (16 node <= 4 hop) | `chord/ring.py` | `tests/unit/test_chord_ring.py::test_static_ring_16_nodes_max_4_hops` | DITULIS |
| Kriteria 3 (duplikat 0% error) | `rpc/dedup.py` | `tests/integration/test_duplicate_store.py` | DITULIS |
| Kriteria 4 (fault tolerance) | `master/service.py`, `node_registry.py` | `tests/fault/test_node_failure.py` | DITULIS |
| RSK-01 | `chord/node.py` | `tests/fault/test_ring_heal.py` | DITULIS |
| RSK-02 | `master/lru_cache.py` | `tests/unit/test_lru_cache.py::test_capacity_never_exceeded_under_load` | DITULIS |
| RSK-03 | `master/jobs.py` | `tests/integration/test_mpi_jobs.py::test_small_job_runs_local` | DITULIS |
| Storage | `storage/*` | `tests/unit/test_blob_store.py`, `tests/integration/test_storage_node.py` | DITULIS |
| REST | `master/api.py` | `tests/integration/test_api.py` | DITULIS |
