# Progress

Tanggal: 2026-11-26. Semua perintah memakai interpreter `.venv`.

## Gate
| Gate | Status | Catatan |
|---|---|---|
| G0 setup | sebagian | `.venv` dan Flask OK; `mpi4py` terpasang tapi `mpiexec` tidak ada. Pengecekan "di luar venv -> exit 2" belum dijalankan |
| G1 RPC | belum diuji | kode dan tes ditulis |
| G2 Chord + REST + UI | smoke manual | cluster 4 node + Master naik; upload, download (cache hit, header X-*), list, telemetry, metrics, job lokal merespons |
| G3 dedup + MPI | belum diuji | MPI tidak bisa dijalankan tanpa `mpiexec` |
| G4 LRU + fault + evidence | belum diuji | tes fault dan `collect_evidence.py` ditulis, belum dijalankan |

**Tes otomatis (`pytest`) sengaja belum dijalankan** atas permintaan pemilik. Langkah berikutnya: `.venv\Scripts\python.exe -m pytest -m "not slow"`, lalu `scripts/collect_evidence.py`.

## Blocker
- MPI sistem (MS-MPI) belum terpasang: FR-04 tidak bisa dibuktikan di mesin ini. Job batch berjalan mode lokal. Tidak dipasang otomatis (aturan kontrak §2 butir 7).
- Coordinator/worker MPI belum pernah dijalankan; perilakunya belum terverifikasi.

## Log keputusan
Lihat `docs/DECISIONS.md`.
