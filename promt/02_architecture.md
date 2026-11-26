# 02 — ARSITEKTUR SISTEM (Tier, Proses, Alur, Konkurensi)

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Software Architect.** Tugasmu: menghasilkan `docs/ARCHITECTURE.md` (diagram ASCII/Mermaid + penjelasan) dan memastikan seluruh implementasi mengikuti arsitektur ini. File ini juga menjadi **referensi mutlak** untuk prompt 04–10.

## 1. Arsitektur 4-Tier Hibrida

```
                         ┌──────────────────────────────────────────────┐
  Browser / curl  ─HTTP─▶│ TIER 1  Master Node (Flask :8080)            │
                         │  api.py → service.py                         │
                         │  LRUCache+Lease │ NodeRegistry │ JobManager  │
                         │  EventBus/SSE   │ Metrics      │ RPC Client  │
                         └───────┬───────────────────────┬──────────────┘
                                 │ RPC (TCP, DSRP)       │ RPC (TCP :9000)
                 TIER 2: pustaka rpc/ (client & server stub, marshal, dedup)
                                 │                       │
          ┌──────────────────────▼───────────┐   ┌───────▼──────────────────────────┐
          │ TIER 4  Chord Ring (P2P)         │   │ TIER 3  MPI Cluster (mpiexec -n 4)│
          │ Storage Node :8001 … :800N       │   │ rank0 Coordinator (RPC :9000)    │
          │  RpcServer + ChordNode + Blob    │   │ rank1..3 Worker (tanpa DB/HTTP)  │
          │  node↔node: FIND_SUCCESSOR dll.  │   │ Scatter/Gather + Isend/Irecv     │
          └──────────────────────────────────┘   └──────────────────────────────────┘
                           ▲  Worker MPI → RPC RETRIEVE_FILE ke Storage Node (verifikasi)
```

| Tier | Isi | Antarmuka | Tidak boleh |
|---|---|---|---|
| 1 Presentation/Gateway (Master) | Flask, LRU+Lease (in-memory), RPC client stub, koordinator job | HTTP :8080 (luar), RPC client (dalam) | menyimpan berkas; query ke DB SQL |
| 2 RPC Middleware | library `distristore/rpc` (bukan proses) | wire protocol DSRP | HTTP/JSON/pickle |
| 3 Processing Cluster | rank 0 koordinator + worker | MPI murni; rank0 menerima RPC :9000 | HTTP, database |
| 4 Storage & Overlay | RpcServer, ChordNode (Finger Table), BlobStore | RPC | DB relasional/SQL |

## 2. Daftar Proses saat Runtime

| Proses | Perintah (selalu pakai interpreter `.venv`) | Port |
|---|---|---|
| Storage node ke-i | `python -m distristore.storage --index i [--join host:port]` | `8001+i` |
| MPI cluster | `mpiexec -n 4 python -m distristore.mpi` | RPC koordinator `9000` |
| Master | `python -m distristore.master` | `8080` |

Semuanya diluncurkan/dihentikan oleh `scripts/launch_cluster.py` (lihat 12). **Urutan start:** storage node 0 → node 1..N-1 (join ke node 0) → tunggu ring stabil → MPI cluster → Master.

## 3. Alur Utama (implementasi harus identik)

### 3.1 Upload — `POST /api/v1/files`
1. `api.py` validasi multipart (ada `file`, ukuran ≤ `DS_MAX_UPLOAD_BYTES`, nama tidak kosong) → 400/413.
2. `service.upload()` hitung `sha256`, `file_id = sha1(filename)`, `K = file_id mod 2^m`.
3. **Resolve lokasi:** cek `LRUCache.get(file_id)`; jika miss → `NodeRegistry.pick_entry()` lalu RPC `FIND_SUCCESSOR(K, [])` → node tujuan `S` + `hops`.
4. RPC `STORE_FILE(file_id, K, filename, sha256, payload)` ke `S` dengan seq baru (retry = seq sama).
5. Sukses → `LRUCache.put(file_id → S, lease 30 s)`, emit `file.stored`, balas **200** JSON.
6. Gagal (timeout/koneksi) → alur 3.3.

### 3.2 Download — `GET /api/v1/files/{file_id}`
1. Validasi `file_id` (40 hex) → 400.
2. `LRUCache.get()`: hit & lease valid → `resolve_source = cache-hit` (catat `resolve_ms`); expired → hapus, event `cache.lease_expired`, lanjut sebagai miss; miss → DHT lookup (`network-lookup`).
3. RPC `RETRIEVE_FILE(file_id)` ke `S`.
4. `NOT_FOUND` dari node padahal berasal dari cache → entri basi: invalidate lalu **ulang lookup satu kali**. Jika masih `NOT_FOUND` → 404.
5. Verifikasi SHA-256 payload vs metadata → mismatch = 502 `integrity_error`.
6. Stream biner + header `X-*` (kontrak §7).

### 3.3 Alur Kegagalan (Fault Tolerance)
1. Klien meminta berkas `K`; cache menunjuk node `S`.
2. Master memanggil `RETRIEVE_FILE` ke `S`. `S` mati (SIGKILL / partisi) → koneksi ditolak / tidak ada balasan.
3. `RpcClient` retry (seq sama) sampai `DS_RPC_RETRIES`; tiap kegagalan emit `rpc.retry`/`rpc.timeout`.
4. Setelah habis: lempar `RpcTimeout`/`RpcConnectionError` → `service` menandai node `down` di `NodeRegistry` (emit `node.down`), **`LRUCache.invalidate_node(S)`** (emit `cache.invalidate_node` dgn jumlah entri dibuang).
5. Balas **503** `{"error":"service_unavailable",...}`. Proses Master tetap hidup; request ke node lain tetap normal.
6. `NodeRegistry` health-check (PING tiap 3 s) menandai node `up` kembali bila pulih (emit `node.up`).

### 3.4 Job Batch (MPI) — `POST /api/v1/jobs`
Master kumpulkan daftar berkas (agregasi `LIST_FILES`) → jika `len(files) < DS_MPI_MIN_FILES` **atau** koordinator down → jalankan lokal di thread (`mode: local`, event `job.local`); selain itu `JOB_SUBMIT` ke koordinator :9000 (`mode: mpi`, event `job.dispatched_mpi`). Respons **202 langsung** dengan `job_id`; status dipoll lewat `GET /jobs/{id}`.

## 4. Model Konkurensi

- **Master:** Flask `threaded=True` (server dev cukup untuk tugas kuliah); satu thread SSE per subscriber; thread latar: health-checker node, poller status job, sweeper lease.
- **Storage node:** `RpcServer` memakai `ThreadPoolExecutor` (default 32 worker) + 1 thread accept; thread latar Chord: `stabilize`, `fix_fingers`, `check_predecessor` (periode `DS_STABILIZE_INTERVAL_S`).
- **MPI:** hanya **satu thread** (job executor) yang memanggil API MPI; thread RPC server rank 0 hanya menyentuh `queue.Queue`/dict yang dilindungi lock.
- Aturan emas: **tidak memegang lock saat I/O jaringan**; urutan akuisisi lock bila terpaksa >1: `registry → cache → metrics`.

## 5. Shutdown & Recovery
- SIGTERM/SIGINT: tutup listener, selesaikan request in-flight (maks 3 s), flush journal dedup, keluar kode 0.
- SIGKILL (dipakai uji kegagalan): data di disk tetap valid karena penulisan **atomic** (lihat 03); saat node dijalankan ulang dengan port sama, ia **join kembali** ring dan melayani berkas lamanya.

## Deliverables
1. `docs/ARCHITECTURE.md`: diagram tier (Mermaid `flowchart` + ASCII di atas), tabel proses, 4 alur (3.1–3.4) sebagai Mermaid `sequenceDiagram`, model konkurensi.
2. `docs/DECISIONS.md`: salin §10 `00_global_contract.md` + tambahan keputusan yang kamu ambil (maks 1 baris alasan).

## Acceptance Criteria
- Setiap alur memuat nama method RPC, kode status HTTP, dan nama event yang **persis** sama dengan kontrak.
- Tidak ada komponen/tier baru di luar 4 tier ini.

## Jangan
- Jangan mengusulkan Redis/SQLite/PostgreSQL/Docker/Kubernetes.
- Jangan menjadikan Flask sebagai rank MPI.
