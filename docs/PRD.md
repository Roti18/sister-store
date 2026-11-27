# PRD DistriStore (ringkas)

**Masalah.** Arsitektur monolitik (satu DB, satu server) punya single point of failure, batas skala vertikal, dan bottleneck resolusi terpusat.
**Visi.** Purwarupa penyimpanan objek terdistribusi dengan resolusi lokasi otonom via P2P (Chord), toleran terhadap kegagalan sebagian simpul, dan cepat.

## Tujuan
- **Fungsional:** unggah, cari (by ID), dan unduh berkas lewat REST; kompleksitas jaringan tersembunyi.
- **Kinerja:** lookup O(log N); resolusi ter-cache < 100 ms; degradasi anggun saat node mati.
- **Akademis:** RPC tingkat rendah, Chord DHT, MPI, Lease-based consistency.

## Persona
| Persona | Aktivitas | Kriteria sukses |
|---|---|---|
| End-User | unggah, query by ID, unduh | berkas kembali identik bit-per-bit; saat sistem mati menerima 503, bukan loading tanpa akhir |
| Dosen Penguji | load test, pantau latensi, kill storage node | log menunjukkan hop Chord, retry RPC, duplicate filtered, cache invalidation |
| Engineer Sistem Terdistribusi | pantau log MPI dan RPC | metrik kuantitatif: hit/miss ratio, jumlah hop |

## MoSCoW
- **Must:** Master-Worker; REST API; RPC murni tanpa HTTP internal; penempatan via Chord; Sequence ID + Duplicate Filtering (at-most-once); MPI untuk job batch; LRU Cache + Lease.
- **Should:** checksum end-to-end SHA-256.
- **Won't:** autentikasi berlapis, replikasi antar-simpul, pemulihan/sinkronisasi state otomatis.

## Functional Requirements
| ID | Fitur | Acceptance criteria |
|---|---|---|
| FR-01 | Marshalling pass-by-copying little-endian | tidak ada HTTP di modul antar-node; semua komunikasi lewat stub RPC di atas TCP |
| FR-02 | At-most-once + duplicate filtering | 5 `STORE_FILE` identik bersamaan (seq sama) menghasilkan 1 penulisan disk, sisanya replay |
| FR-03 | Finger Table | N node: hop <= ceil(log2 N); N = 16 -> hop <= 4 |
| FR-04 | Paralelisme non-blocking (MPI) | log memuat `Isend`/`Irecv`; Master tetap melayani request lain selama job |
| FR-05 | LRU (1000) + Lease (30 s) | berkas diam > 30 s -> cache miss + event `cache.lease_expired` |

## Kriteria kelulusan
1. Latensi resolusi ter-cache < 100 ms (p99 `X-Resolve-Time-Ms`).
2. 16 node -> maksimum 4 hop.
3. Error overwrite duplikat = 0%.
4. Kill 1 node: Master tidak crash, 503 dalam `(RETRIES+1) x TIMEOUT + margin`, cache node tsb dibuang, node lain tetap terlayani.

## Risiko
| ID | Risiko | Mitigasi |
|---|---|---|
| RSK-01 | finger table basi setelah node mati | stabilize/fix_fingers/check_predecessor, successor list, loop guard (`len(path) > 2m` -> `LOOP_DETECTED`) |
| RSK-02 | LRU tanpa batas -> OOM | kapasitas keras 1000 + eviction + sweeper |
| RSK-03 | overhead MPI untuk job kecil | ambang `DS_MPI_MIN_FILES`: job kecil lokal |

## Asumsi
Semua node di localhost pada port berbeda. Tanpa replikasi: node mati berarti berkas tidak tersedia (503).

## Tambahan 2026-11-27 (selaras panduan DistriSearch v2.0)
- **REST tambahan:** `GET /api/v1/search?q=`, `DELETE /api/v1/files/{id}`, `DELETE /api/v1/jobs/{id}`, Conditional GET (`ETag`, `If-Modified-Since`).
- **MPI:** `Bcast` (parameter job), `Scatter`/`Gather`, `Reduce` (jumlah berkas), `Isend`/`Irecv`. Studi kasus: verifikasi checksum dan indeks ukuran (pengganti PageRank, sengaja).
- **Penamaan:** berstruktur (path REST), flat (Chord), berbasis atribut tidak diimplementasikan (pengembangan lanjutan).
- **Deployment:** 1 node per laptop (`docs/MULTI_LAPTOP.md`).
