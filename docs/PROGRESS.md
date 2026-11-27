# Progress

Tanggal: 2026-11-27. Semua perintah memakai interpreter `.venv`.

## Gate
| Gate | Status | Catatan |
|---|---|---|
| G0 setup | selesai | `.venv`, Flask, `mpi4py` terpasang |
| G1 RPC | selesai | tes unit + integrasi hijau |
| G2 Chord + REST + UI | selesai (UI belum dites di browser) | upload/download/list/search/delete, ETag, telemetry |
| G3 dedup + MPI | dedup selesai; **MPI belum terbukti** | `mpiexec` tidak ada, 2 tes di-skip |
| G4 LRU + fault + evidence | selesai | tes fault hijau |
| G5 multi-laptop | selesai di simulasi | 3 host loopback (127.0.0.2/3/4), port sama; belum dicoba di laptop fisik |

Hasil `pytest -m "not slow"`: **134 lulus, 2 di-skip (MPI), 0 gagal**.

## Perubahan 2026-11-27 (menutup kekurangan terhadap panduan dosen)
- Multi-laptop: `DS_HOST` (alamat iklan), `DS_BIND_HOST` (listen), `DS_NODES` (daftar node Master); registry mencocokkan host+port. Panduan: `docs/MULTI_LAPTOP.md`.
- REST: `GET /api/v1/search?q=`, `DELETE /api/v1/files/{id}` (RPC baru `DELETE_FILE`, at-most-once), `DELETE /api/v1/jobs/{id}`, Conditional GET (`ETag`/`If-None-Match` pada file, `Last-Modified`/`If-Modified-Since` pada job selesai).
- MPI: ditambah `MPI_Bcast` (parameter job) dan `MPI_Reduce` (jumlah berkas); hasil job memuat `result.mpi.files_reduced`. **Kode ini belum pernah dijalankan** (tidak ada `mpiexec`).
- Tes baru: `test_api_extra.py`, `test_multihost_loopback.py`, `test_config_multihost.py`.

## Blocker / belum selesai
- MS-MPI belum terpasang di mesin ini: FR-04 belum terbukti. Pasang, lalu jalankan `pytest -m mpi`. Tidak dipasang otomatis (kontrak §2 butir 7).
- Belum diuji di laptop fisik dan UI belum dites di browser (UI belum punya tombol hapus/kotak cari; endpoint ada).
- Sengaja tidak dibuat (dijelaskan di dokumen): PageRank, lease dengan callback, edge/worker cache, penamaan berbasis atribut, IDL otomatis, replikasi.
