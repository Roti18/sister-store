# 01 — PRD: Product Requirements (Konteks Produk)

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
Kamu adalah **Product Manager + Technical Writer**. Tugasmu: menjadikan PRD DistriStore sebagai dokumen kerja resmi di repo dan menyediakan **matriks keterlacakan** (requirement → modul → test).

## Konteks Produk (ringkas, sudah tervalidasi dari PRD v5.0)

**Masalah:** arsitektur monolitik (1 DB, 1 server) punya single point of failure, batas skala vertikal, dan bottleneck resolusi terpusat.
**Visi:** purwarupa penyimpanan objek terdistribusi dengan resolusi lokasi otonom via P2P (Chord), toleran terhadap kegagalan sebagian simpul, dan cepat.

**Tiga tujuan:**
- *Fungsional:* upload, cari (by ID), download berkas lewat REST; kompleksitas jaringan tersembunyi.
- *Kinerja:* lookup `O(log N)`, resolusi ter-cache **< 100 ms**, degradasi anggun saat node mati.
- *Akademis:* implementasi tingkat rendah RPC, Chord DHT, MPI, Lease-based consistency.

**Persona**
| Persona | Aktivitas | Kriteria sukses |
|---|---|---|
| End-User | upload berkas, query by ID, download | berkas kembali **identik bit-per-bit**; saat sistem mati dapat respons gagal deterministik (503), **bukan loading tanpa akhir** |
| Dosen Penguji / Evaluator | load test, pantau latensi, **kill salah satu storage node** | log menunjukkan algoritma sesuai PRD (hop Chord, retry RPC, duplicate filtered, cache invalidation) |
| Distributed System Engineer | pantau log MPI & RPC | punya metrik kuantitatif: cache hit/miss ratio, jumlah hop DHT |

## Prioritas MoSCoW
- **Must:** Master-Worker; REST API; RPC murni (tanpa HTTP internal); penempatan via Chord DHT; Sequence ID + Duplicate Filtering (At-most-once); MPI untuk job batch; LRU Cache + Lease.
- **Should:** checksum end-to-end (SHA-256) untuk deteksi korupsi bita.
- **Won't:** autentikasi berlapis, replikasi antar-simpul, pemulihan/sinkronisasi state otomatis.

## Functional Requirements + Acceptance Criteria (terukur)

| ID | Fitur | Mekanisme | Acceptance Criteria | Modul | Prompt |
|---|---|---|---|---|---|
| FR-01 | Serialisasi RPC (*Parameter Marshalling*, pass-by-copying) | stub menyalin data ke byte-stream little-endian; tidak ada transfer pointer | Analisis log/kode membuktikan **tidak ada HTTP (layer 7)** di modul antar-node; seluruh komunikasi lewat stub RPC di atas TCP | `rpc/marshal.py`, `rpc/wire.py` | 04 |
| FR-02 | At-most-once + Duplicate Filtering | `(client_id, seq)` + tabel dedup di node tujuan | 5 pemanggilan `STORE_FILE` identik bersamaan (seq sama) → **hanya 1 penulisan disk**, sisanya replay respons tanpa merusak data | `rpc/dedup.py`, `rpc/server.py` | 04 |
| FR-03 | Percepatan lookup (Finger Table) | `FT[i] = succ(p + 2^(i-1))` | Pada simulasi N node, **hop ≤ ⌈log2 N⌉**; untuk N = 16 → **hop ≤ 4** | `chord/*` | 05 |
| FR-04 | Paralelisme non-blocking (MPI) | `Scatter/Gather` + `Isend/Irecv` | Log memperlihatkan pemakaian `MPI_Isend`/`MPI_Irecv`; selama job berjalan Master **tetap melayani** request web lain | `mpi/*` | 09 |
| FR-05 | Cache eviction & Lease | LRU kapasitas 1000, TTL 30 s | Akses berkas yang **diam > 30 detik** → **Cache Miss** + event `cache.lease_expired` di terminal observabilitas | `master/lru_cache.py` | 08 |

## Kriteria Kelulusan Akademis (Release Criteria)
1. **Latensi resolusi < 100 ms** untuk lookup yang di-cache (diukur `X-Resolve-Time-Ms`, p99).
2. **Pertumbuhan logaritmik:** 16 node → maksimum **4 hop**.
3. **Keandalan filtrasi duplikat 100%:** error overwrite duplikat = **0%**; integritas state node tidak terdegradasi.
4. **Fault tolerance:** kill 1 storage node → Master tidak crash, respons **503** dalam batas waktu `(RETRIES+1) × TIMEOUT + margin`, entri cache node tsb dibuang, node lain tetap terlayani.

## Risiko Teknis (Risk Register) → Mitigasi di Kode
| ID | Risiko | Mitigasi wajib |
|---|---|---|
| RSK-01 | Finger table basi setelah node mati → lookup berputar/timeout | thread `stabilize`/`fix_fingers`/`check_predecessor` periodik, successor list, **loop guard** `len(path) > 2m → LOOP_DETECTED` |
| RSK-02 | LRU tanpa batas → OOM | kapasitas keras 1000 + eviction LRU + sweeper entri kedaluwarsa |
| RSK-03 | Overhead MPI > manfaat untuk job kecil | ambang `DS_MPI_MIN_FILES`: job kecil dieksekusi **lokal** |

## Asumsi
- Semua node disimulasikan di `localhost` pada port berbeda (latensi dasar < 10 ms).
- Tidak ada replikasi: data tetap di disk node selama/sesudah node hidup; node mati → file tsb tidak tersedia (503), bukan di-regenerasi.

---

## Deliverables yang kamu buat
1. `docs/PRD.md` — versi ringkas PRD di atas, rapi, bahasa Indonesia akademis.
2. `docs/TRACEABILITY.md` — tabel: `Requirement ID → modul → file test → status (TODO/DONE)`. Isi baris untuk FR-01..05, 4 kriteria kelulusan, RSK-01..03. Kolom file test merujuk ke nama test di `11_testing_fault_injection.md`.
3. `README.md` (root) — deskripsi proyek, cara setup `.venv`, cara menjalankan cluster (rujuk script di `12_setup_venv_devops.md`), peta dokumen.

## Acceptance Criteria untuk pekerjaan ini
- Setiap FR/RSK/kriteria punya ≥ 1 baris traceability dengan modul dan test.
- README memuat perintah setup `.venv` untuk Linux/macOS **dan** Windows dan **tidak** memuat satu pun perintah `pip install` tanpa venv.

## Jangan
- Jangan mengubah angka target (100 ms, 16 node/4 hop, 30 s TTL, 1000 kapasitas).
- Jangan menulis kode aplikasi di tahap ini.
