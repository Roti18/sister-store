# DistriStore — Paket Mega Prompt (Python + Flask)

Paket ini berisi **prompt terpisah per area** untuk membangun proyek DistriStore (Distributed File Storage System) dari dokumen *PRD v5.0*. Setiap file bisa langsung kamu berikan ke AI coding agent (mis. Claude Code) satu per satu.

> **Aturan utama:** semua instalasi Python dilakukan **di dalam `.venv`**, tidak pernah global. Aturan ini tertulis di setiap file prompt dan ditegakkan oleh kode (`venv_guard`).

## Isi paket

| File | Fungsi |
|---|---|
| `00_global_contract.md` | **Kontrak bersama**: aturan `.venv`, struktur folder, konstanta, port, wire protocol RPC, kontrak REST, nama event. *Selalu diberikan bersama prompt lain.* |
| `01_prd.md` | Konteks produk, FR/kriteria kelulusan, traceability |
| `02_architecture.md` | Arsitektur 4-tier, daftar proses, alur upload/download/fault/job, konkurensi |
| `03_database.md` | Penyimpanan data tanpa SQL (blob store, dedup journal, LRU, job/event) |
| `04_rpc.md` | Library RPC (marshalling, wire, at-most-once, duplicate filtering) |
| `05_chord_dht.md` | Chord DHT, Finger Table, stabilization |
| `06_storage_node.md` | Proses storage node (RPC + Chord + BlobStore) |
| `07_master_api.md` | Flask REST API, service layer, SSE, node registry |
| `08_cache_lease.md` | LRU Cache + Lease (TTL 30 s) |
| `09_mpi.md` | Koordinator & worker MPI, job batch asinkron |
| `10_frontend.md` | UI satu halaman (3 modul, observabilitas) |
| `11_testing_fault_injection.md` | Test, uji kegagalan, load test, evidence laporan |
| `12_setup_venv_devops.md` | Setup `.venv`, requirements, launcher cluster |
| `13_timeline_wbs.md` | Timeline 8 minggu, WBS, gate penerimaan |

## Cara pakai (urutan yang disarankan)

Untuk **setiap sesi** dengan AI agent: lampirkan `00_global_contract.md` + **satu** file prompt di bawah, lalu minta *"Kerjakan prompt ini sampai acceptance criteria-nya lulus."*

1. **`12`** — setup `.venv` dan struktur repo *(selalu pertama)*
2. **`01`, `02`, `03`** — dokumen konteks + model data
3. **`04`** — RPC *(fondasi; test harus hijau sebelum lanjut)*
4. **`05`** — Chord → **`06`** — Storage node
5. **`07`** — Master Flask (cache sementara `NullCache`) → **`10`** — UI dasar
6. **`09`** — MPI *(butuh library MPI sistem, lihat catatan)*
7. **`08`** — LRU + Lease → **`10`** — monitor lengkap
8. **`11`** — test fault, load test, `evidence.md`
9. **`13`** — dipakai sepanjang proyek untuk gate & progres

## Catatan penting
- **MPI:** `mpi4py` dipasang di `.venv`, tapi butuh library MPI sistem (OpenMPI/MS-MPI) yang bukan paket Python. Agent hanya akan *mendeteksi dan melapor*, kamu yang menginstalnya (Ubuntu: `sudo apt install openmpi-bin libopenmpi-dev`, macOS: `brew install open-mpi`, Windows: MS-MPI). Tanpa MPI, sistem tetap jalan dengan job batch mode lokal.
- Keputusan desain di tempat PRD ambigu ada di `00_global_contract.md` §10 (mis. uji "5 duplikat" diterapkan ke `STORE_FILE`, Gateway + Master satu proses Flask, indeks metadata tanpa DB pusat).
- Kalau mau mengubah angka/port/nama, ubah **hanya** di `00_global_contract.md`, lalu sebutkan perubahan itu ke agent.
