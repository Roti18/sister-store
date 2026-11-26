# WBS

| ID | Tugas | Prompt | Output | Est. (jam) | Dep. | Status |
|---|---|---|---|---|---|---|
| T01 | Setup `.venv`, requirements, venv_guard, struktur repo | 12 | `scripts/setup_env.py`, `common/venv_guard.py` | 3 | - | selesai (venv terbentuk, Flask OK) |
| T02 | Dokumen PRD, ARSITEKTUR, DATA_MODEL, DECISIONS, TRACEABILITY | 01-03 | `docs/*.md` | 4 | T01 | selesai |
| T03 | `marshal.py`, `wire.py` + unit test | 04 | `rpc/`, tes unit | 6 | T01 | kode+tes ditulis, tes belum dijalankan |
| T04 | `client.py`, `server.py`, `methods.py`, `errors.py` | 04 | `rpc/` | 8 | T03 | kode ditulis; smoke test manual OK |
| T05 | `ids.py`, `ring.py`, `finger_table.py`, StaticRing | 05 | `chord/` | 6 | T01 | kode+tes ditulis, tes belum dijalankan |
| T06 | `chord/node.py` | 05 | `chord/node.py` | 10 | T04, T05 | kode ditulis; ring 4 node terbentuk (smoke) |
| T07 | `BlobStore` + tes | 03 | `storage/store.py` | 6 | T01 | kode+tes ditulis, tes belum dijalankan |
| T08 | `StorageNode` + CLI | 06 | `storage/` | 8 | T04, T06, T07 | selesai (smoke) |
| T09 | launch/kill/reset scripts | 12 | `scripts/` | 5 | T08 | selesai (start/status smoke) |
| T10 | service, registry, api, app, SSE, metrics | 07 | `master/` | 12 | T08 | selesai (smoke: upload/download/list/telemetry) |
| T11 | UI dasar | 10 | `web/` | 6 | T10 | selesai (audit statis) |
| T12 | dedup + journal + tes | 04/03 | `rpc/dedup.py` | 6 | T04 | kode+tes ditulis |
| T13 | MPI tasks/coordinator/worker | 09 | `mpi/` | 12 | T04, T08 | kode ditulis; belum bisa dijalankan (tanpa mpiexec) |
| T14 | jobs, coordinator_client, endpoint, UI jobs | 09/07/10 | `master/jobs.py` | 6 | T10, T13 | selesai (mode lokal smoke) |
| T15 | `lru_cache.py` + tes | 08 | `master/lru_cache.py` | 6 | T10 | kode+tes ditulis; cache hit terlihat di smoke |
| T16 | Monitor SSE + telemetry UI | 10 | `web/`, `sse.py` | 5 | T10, T15 | selesai |
| T17 | Tes fault + ring heal | 11 | `tests/fault/` | 8 | T09, T15 | ditulis, belum dijalankan |
| T18 | `load_test.py`, `collect_evidence.py` | 11 | `scripts/` | 6 | T17 | ditulis, belum dijalankan |
| T19 | Latihan demo, README | 01/12 | `README.md` | 3 | T18 | README selesai |
