# 13 — TIMELINE 8 MINGGU, WBS & GATE PENERIMAAN

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Project Manager.** Ubah rencana rilis PRD (8 minggu) menjadi **Work Breakdown Structure** yang bisa dieksekusi, dengan **gate** (syarat lulus) di tiap milestone, dan kelola `docs/PROGRESS.md`.

## Deliverable
- `docs/WBS.md`: tabel tugas (`ID, Tugas, Prompt acuan, Output/file, Estimasi jam, Dependensi, Status`).
- `docs/PROGRESS.md`: checklist per minggu + log keputusan/blocker (diperbarui setiap selesai gate).
- Pembaruan kolom `status` di `docs/TRACEABILITY.md` (dari prompt 01) tiap gate.

## Peta Minggu → Prompt → Gate

| Minggu | Fokus (PRD) | Kerjakan prompt | Output utama | **Gate (harus hijau sebelum lanjut)** |
|---|---|---|---|---|
| 0 / awal 1 | Fondasi lingkungan | **12**, 01, 02, 03 | `.venv`, struktur repo, `venv_guard`, docs PRD/ARSITEKTUR/DATA_MODEL | G0: `setup_env.py` sukses; menjalankan di luar venv → exit 2 |
| 1-2 | Transport & RPC scaffolding | **04** (Fase A) | `rpc/marshal,wire,client,server` | G1: test FR-01 (marshal/wire/no-HTTP) hijau; PING lintas proses ≥ 500/s; transmisi string/bytes lintas proses benar |
| 3-4 | Chord DHT + REST gateway | **05**, **06**, **07**, **10** (panel dasar) | `chord/*`, storage node, Flask API, UI dasar | G2: FR-03 (16 node → hop ≤ 4) hijau; upload→download via UI identik; ring 4 node via `launch_cluster` |
| 5-6 | Filter duplikasi & MPI | **04** (Fase B dedup), **09** | `rpc/dedup.py` + journal, `mpi/*`, `jobs.py` | G3: FR-02 (5 duplikat → 1 eksekusi) hijau; FR-04 (non-blocking + log Isend/Irecv) hijau; RSK-03 (job kecil lokal) hijau |
| 7-8 | LRU+Lease & uji bencana | **08**, **10** (monitor lengkap), **11** | `lru_cache.py`, monitor SSE, test fault, `evidence.md` | G4: FR-05 hijau; p99 resolve cache-hit < 100 ms; kill-node → 503 + Master hidup; `collect_evidence.py` selesai; `check_no_http.py` exit 0 |

> Urutan di dalam satu minggu boleh bergeser, **urutan antar-gate tidak**: jangan mulai gate berikut sebelum gate sebelumnya hijau.

## WBS rinci (isi tabel `docs/WBS.md` dengan ini sebagai titik awal)

| ID | Tugas | Prompt | Est. (jam) | Dep. |
|---|---|---|---|---|
| T01 | Setup `.venv`, requirements, venv_guard, struktur repo | 12 | 3 | – |
| T02 | Dokumen PRD, ARSITEKTUR, DATA_MODEL, DECISIONS, TRACEABILITY | 01-03 | 4 | T01 |
| T03 | `marshal.py`, `wire.py` + unit test | 04 | 6 | T01 |
| T04 | `client.py`, `server.py`, `methods.py`, `errors.py` | 04 | 8 | T03 |
| T05 | `ids.py`, `ring.py`, `finger_table.py` + `StaticRing` + test hop | 05 | 6 | T01 |
| T06 | `chord/node.py` (find_successor, join, stabilize, fix_fingers) | 05 | 10 | T04, T05 |
| T07 | `BlobStore` + test atomicity/crash | 03 | 6 | T01 |
| T08 | `StorageNode` + CLI + integrasi | 06 | 8 | T04, T06, T07 |
| T09 | `launch_cluster.py`, `kill_node.py`, `reset_data.py` | 12 | 5 | T08 |
| T10 | `service.py`, `node_registry.py`, `api.py`, `app.py`, SSE, metrics | 07 | 12 | T08 |
| T11 | UI dasar (upload, download, tabel) | 10 | 6 | T10 |
| T12 | `dedup.py` + journal + test duplikasi | 04/03 | 6 | T04 |
| T13 | `mpi/tasks.py`, `coordinator.py`, `worker.py` | 09 | 12 | T04, T08 |
| T14 | `jobs.py`, `coordinator_client.py`, endpoint jobs, UI jobs | 09/07/10 | 6 | T10, T13 |
| T15 | `lru_cache.py` + test + integrasi service | 08 | 6 | T10 |
| T16 | Monitor SSE lengkap + telemetry UI | 10 | 5 | T10, T15 |
| T17 | Test fault injection + ring heal | 11 | 8 | T09, T15 |
| T18 | `load_test.py`, `collect_evidence.py`, `evidence.md` | 11 | 6 | T17 |
| T19 | Latihan demo (kill node di depan dosen), README final | 01/12 | 3 | T18 |

## Aturan eksekusi untuk agent
1. Sebelum mengerjakan sebuah gate, baca `00_global_contract.md` + prompt terkait.
2. Selesai satu gate → jalankan test gate itu → tulis hasilnya di `docs/PROGRESS.md` (tanggal, perintah, hasil) → baru lanjut.
3. Jika menemukan konflik/ambiguitas dengan kontrak: **jangan mengubah kontrak diam-diam**; catat di `docs/DECISIONS.md` dan beri tahu pemilik.
4. Semua perintah di log progres ditulis dengan interpreter `.venv`.

## Risiko jadwal & mitigasi
| Risiko | Mitigasi |
|---|---|
| MPI sistem belum terpasang di laptop | siapkan Minggu 1; bila tak bisa, sistem tetap jalan `--no-mpi` (job lokal) dan FR-04 dibuktikan di mesin lain/lab |
| Chord stabilization sulit di-debug | kembangkan dulu di `StaticRing` (tanpa jaringan), baru ke jaringan |
| Waktu demo terbatas | siapkan skrip demo: `launch_cluster start` → upload 5 berkas → `kill_node` → tunjukkan 503 + log → `restart-node` |

## Jangan
- Jangan menambah fitur baru demi mengejar "lebih keren" sebelum semua gate hijau.
- Jangan melonggarkan target kuantitatif agar gate lulus.
