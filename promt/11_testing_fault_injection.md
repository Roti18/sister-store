# 11 — TESTING, FAULT INJECTION & EVIDENCE

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**QA Engineer.** Bangun test otomatis + skrip uji beban + pengumpul bukti (evidence) yang membuktikan seluruh **Acceptance Criteria** dan **Release Criteria** PRD. Jadwal: berjalan sepanjang proyek; puncak Minggu 7-8.

## Perkakas (hanya di `.venv`)
`pytest`, `pytest-timeout`, `pytest-cov`, `requests` (khusus test/skrip — **dilarang** di `distristore/{rpc,chord,storage,mpi}` dan jalur internal Master). Tes dijalankan dengan `.venv/bin/python -m pytest` (Windows: `.venv\Scripts\python.exe -m pytest`).

`pyproject.toml` → `[tool.pytest.ini_options]`: `testpaths=["tests"]`, `timeout=120`, markers: `unit`, `integration`, `fault`, `mpi`, `slow`.

## Fixture inti (`tests/conftest.py`)
- `free_port_block(n)`: cari blok port bebas berurutan; set env `DS_NODE_BASE_PORT`, `DS_GATEWAY_PORT`, `DS_COORD_PORT` untuk isolasi (test tidak bentrok dengan cluster dev).
- `cluster(n_nodes=4, with_mpi=False, id_mode="hash")` (scope module): jalankan storage node (subprocess `[sys.executable, "-m", "distristore.storage", ...]`), tunggu ring siap (poll `PING` + konsistensi successor), jalankan Master (subprocess) dan opsional MPI (`mpiexec`). Menyediakan `base_url`, `kill_node(i)`, `start_node(i)`, `nodes`. Teardown: terminate semua, lalu kill sisa; hapus data temp (`tmp_path`).
- Semua subprocess memakai `sys.executable` (interpreter venv). `ensure_venv()` berlaku di tiap proses.
- `fake_clock` untuk test cache.

## Peta Requirement → Test (WAJIB ada, nama file tepat)

| Requirement | File test | Isi inti |
|---|---|---|
| FR-01 marshalling | `tests/unit/test_marshal.py`, `tests/unit/test_wire.py` | round-trip, fuzz, little-endian bytes, partial read, oversize frame |
| FR-01 no HTTP | `tests/unit/test_no_http.py` | AST scan `rpc/chord/storage/mpi` + `scripts/check_no_http.py` exit 0 |
| FR-02 at-most-once | `tests/unit/test_dedup.py`, `tests/integration/test_duplicate_store.py` | 5 thread seq sama → handler 1×; respons hilang → retry 1×; replay setelah restart |
| FR-03 hop | `tests/unit/test_chord_ring.py`, `tests/integration/test_chord_network.py` | `in_range`; StaticRing 16 node hop ≤ 4; jaringan 8 node cocok StaticRing |
| FR-04 MPI | `tests/integration/test_mpi_jobs.py` (`mpi`) | fungsional, non-blocking, log Isend/Irecv/Scatter/Gather |
| FR-05 lease/LRU | `tests/unit/test_lru_cache.py`, `tests/integration/test_lease_realtime.py` (`slow`) | semantik LRU, FakeClock 30 s, nyata 31 s |
| Storage | `tests/unit/test_blob_store.py`, `tests/integration/test_storage_node.py` | atomicity, crash recovery, path traversal |
| REST | `tests/integration/test_api.py` | upload/download, 400/404/413, header X-*, SSE |
| Latensi < 100 ms | `tests/integration/test_latency.py` | 200 GET berulang → p99 `X-Resolve-Time-Ms` < 100 |
| Fault tolerance | `tests/fault/test_node_failure.py` (`fault`) | lihat skenario di bawah |
| RSK-01 | `tests/fault/test_ring_heal.py` | kill node di ring 8 → pulih ≤ 10 s, tak ada loop |
| RSK-02 | `tests/unit/test_lru_cache.py::test_capacity_never_exceeded_under_load` | |
| RSK-03 | `tests/integration/test_mpi_jobs.py::test_small_job_runs_local` | |

## Skenario Fault Injection (`tests/fault/test_node_failure.py`)
Cluster 4 node + Master (+MPI bila tersedia).
1. **Persiapan:** unggah ≥ 40 berkas bernama berbeda; catat pemilik tiap `file_id` (dari respons upload). Unduh semuanya sekali agar masuk cache.
2. **Kill:** pilih node `X` yang memiliki ≥ 1 berkas; `kill -9` (Windows: `Popen.kill()`), catat waktu.
3. **Assert (kriteria kelulusan 4):**
   - GET berkas milik `X` → **503** dengan body JSON `{"error":"service_unavailable"}`, selesai ≤ `(RETRIES+1)×TIMEOUT + 2` detik (default ≤ 8 s). **Bukan** hang, bukan 500.
   - Proses Master **masih hidup**; `GET /telemetry` ≤ 5 s kemudian menandai `X` down.
   - GET berkas milik **node lain** → 200 dan bytes identik.
   - Event SSE memuat `rpc.retry`, `rpc.timeout`, `node.down`, `cache.invalidate_node` (count ≥ 1).
   - `/metrics`: `invalidations ≥ 1`.
4. **Pemulihan:** start ulang node `X` (index & port sama) → ≤ 15 s `node.up`; GET berkas lama → **200** (data persisten di disk).
5. **Upload saat node mati:** upload berkas yang kuncinya jatuh pada node mati (cari nama yang memetakan ke `X`) → 503, **bukan** crash; upload kunci node hidup tetap 200.
6. **Kill saat transfer:** unduh berkas 8 MiB sambil kill pemiliknya di tengah → klien menerima 503/akhir koneksi deterministik; Master tetap hidup.

## Uji Duplikasi Jaringan (kriteria 3, "0% error")
`tests/integration/test_duplicate_store.py`: 1 storage node nyata; 5 thread `RpcClient` (client_id & seq identik) memanggil `STORE_FILE` dengan payload sama bersamaan, 20 ronde dengan seq berbeda per ronde, lalu variasi payload **berbeda** untuk seq sama (replay harus mengembalikan hasil lama dan **tidak** menimpa). Assert: tiap ronde hanya satu penulisan (hitung via `meta.stored_at`/mtime/counter di node), tidak ada file rusak, error overwrite = 0.

## `scripts/load_test.py`
CLI: `--base-url`, `--files 50`, `--size-kb 64`, `--concurrency 16`, `--duration 30`, `--kill-after N` (opsional: kill node acak setelah N detik via `kill_node.py`). Fase: unggah N berkas → warm-up → beban baca acak (80% berkas panas) → cetak tabel: RPS, p50/p95/p99 end-to-end, p50/p95/p99 `X-Resolve-Time-Ms` dipisah `cache-hit` vs `network-lookup`, jumlah 2xx/4xx/5xx, hit ratio dari `/metrics`. Keluaran juga ke `reports/load_<timestamp>.json`.

## `scripts/collect_evidence.py` → `reports/evidence.md`
Jalankan (tanpa mengubah kode sumber) dan tulis laporan siap tempel ke dokumen tugas:
1. Tabel pass/fail tiap FR & kriteria (hasil pytest per marker).
2. **Histogram hop** 16 node (`StaticRing`) + perbandingan dengan pencarian linear.
3. Tabel latensi cache-hit vs network-lookup (p50/p95/p99) dan verifikasi < 100 ms.
4. Hasil uji duplikasi (jumlah request duplikat, jumlah eksekusi nyata, error = 0%).
5. Timeline uji fault (waktu kill → 503 → node.down → pulih).
6. Kutipan log baris `MPI Isend/Irecv/Scatter/Gather` dan 20 baris event SSE representatif.
Bahasa Indonesia akademis, setiap bukti diberi ID requirement.

## Aturan test yang baik
- Tidak ada `sleep` buta: pakai `wait_until(cond, timeout)`.
- Test deterministik: seed acak tetap, port dinamis, direktori data temp.
- Test yang butuh MPI di-`skip` dengan alasan eksplisit jika `mpiexec`/`mpi4py` tak tersedia, **dan** `collect_evidence.py` menandainya "TIDAK TERUJI" (bukan lulus).
- Cakupan: `pytest --cov=distristore --cov-report=term-missing`, target ≥ 80% untuk `rpc/`, `chord/`, `master/lru_cache.py`.

## Definition of Done (seluruh proyek)
Semua test non-`slow` hijau; `slow` dan `fault` hijau minimal sekali; `evidence.md` terbentuk; `check_no_http.py` exit 0; seluruh perintah instalasi/menjalankan hanya memakai `.venv`.

## Jangan
- Jangan menurunkan ambang (100 ms, 4 hop, 0% error) agar test lulus.
- Jangan me-mock `RpcClient`/`RpcServer` pada test integrasi dan fault (harus socket nyata).
- Jangan menginstal paket di luar `.venv` untuk menjalankan test.
