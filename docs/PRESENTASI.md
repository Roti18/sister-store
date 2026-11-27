# DistriStore: Naskah Presentasi

Dokumen ini ditulis seperti presenter yang menjelaskan sistem dari atas ke bawah. Angka kinerja berasal dari run nyata di mesin pengembang (Windows 11, 4 node + Master, localhost); bukan perkiraan. Yang belum terbukti ditandai jelas.

## 1. Apa itu DistriStore
Penyimpanan berkas terdistribusi. Pengguna unggah, cari, dan unduh berkas lewat satu REST API. Di belakangnya, berkas disebar ke beberapa **storage node** yang membentuk cincin **Chord**. Semua komunikasi antar-proses memakai **RPC buatan sendiri di atas TCP**, tanpa HTTP internal.

```
Browser --HTTP--> Master (Flask) --RPC/TCP--> Storage Node 1..N (cincin Chord)
                     |  LRU+Lease, registry, SSE         ^ FIND_SUCCESSOR / NOTIFY antar-node
                     +--RPC :9000--> MPI rank 0 --> worker 1..3  (job batch)
```

## 2. Komponen satu per satu

| Bagian | Fungsinya | Letak |
|---|---|---|
| **RPC (DSRP)** | Protokol sendiri: header 35 byte, panjang u32, marshalling little-endian (pass-by-copying), timeout + retry | `distristore/rpc/` |
| **At-most-once** | Pasangan `(client_id, seq)` dicatat di DedupTable + journal; panggilan duplikat dijawab ulang (flag REPLAYED), tidak dieksekusi dua kali | `rpc/dedup.py` |
| **Chord DHT** | Menentukan node pemilik berkas: SHA-1 (m=16), finger table, stabilize / fix_fingers / check_predecessor, successor list, loop guard | `distristore/chord/` |
| **Storage node** | Menyimpan blob atomik (tmp, fsync, `os.replace`), metadata sebagai penanda commit, cek SHA-256 | `distristore/storage/` |
| **Master** | REST API, cari lokasi lewat Chord, cache, deteksi node mati (PING tiap 3 detik), balas 503 bila node mati | `distristore/master/` |
| **Cache LRU + Lease** | Kapasitas 1000, lease absolut 30 detik (hit tidak memperpanjang), invalidasi saat node mati | `master/lru_cache.py` |
| **MPI** | Job batch: coordinator rank 0 membagi pekerjaan ke worker (Isend/Irecv, scatter/gather). Job kecil (< 8 berkas) jalan lokal | `distristore/mpi/` |
| **Observability** | EventBus, SSE ke UI, metrik hit/miss, hop, latensi | `common/events.py`, `master/sse.py` |
| **UI** | Satu halaman vanilla JS: telemetri, panel berkas, monitor langsung | `distristore/web/` |

## 3. Alur satu request
- **Upload:** Master hitung SHA-256 dan `file_id`, tanya Chord siapa pemiliknya (`FIND_SUCCESSOR`), kirim `STORE_FILE` ke node itu (retry memakai seq yang sama), simpan di cache dengan lease 30 detik.
- **Download:** cache hit dan lease masih berlaku: langsung dijawab. Miss atau lease habis: lookup Chord, `RETRIEVE_FILE`, verifikasi SHA-256 (tidak cocok = 502).
- **Header respons:** `X-Resolve-Time-Ms`, sumber (`cache-hit` atau `network-lookup`), jumlah hop.

## 4. Kinerja (hasil nyata)
Load test: 16 koneksi paralel, berkas 64 KB, 15 detik, 4 node, tanpa MPI.

| Metrik | Hasil |
|---|---|
| Throughput | sekitar 315 - 366 request/detik (HTTP penuh, payload 64 KB) |
| Latensi end-to-end | p50 sekitar 47 - 50 ms, p95 sekitar 60 - 70 ms, p99 sekitar 70 - 87 ms |
| Resolusi cache hit | p50 0,05 ms, p99 0,15 ms (target kriteria 1: < 100 ms, **terpenuhi**) |
| Resolusi via jaringan (lookup Chord) | p50 sekitar 11,6 ms, p99 sekitar 41 ms |
| Hit ratio cache | 0,98 - 0,99 |
| Error | 0 respons 4xx/5xx pada semua run load test |
| Hop Chord | rata-rata 0,41, maksimum 3 pada 4 node |

Catatan jujur: p50 sekitar 47 ms didominasi HTTP dan pengiriman 64 KB lewat Flask development server, bukan RPC. Angka resolusi (kolom cache hit dan lookup) yang menunjukkan kinerja DHT dan cache itu sendiri.

## 5. Perilaku antar node
- **Penempatan:** key = SHA-1(nama) mod 2^16. Node pemilik = successor key itu di cincin. Pada 16 node (ID merata) hop maksimum 4 (kriteria 2, diuji di `test_static_ring_16_nodes_max_4_hops`).
- **Node mati:** Master mengulang RPC dengan seq sama (`rpc.retry`), lalu `rpc.timeout`, `node.down`, cache node itu dibuang (`cache.invalidate_node`), pengguna menerima **503** (bukan loading tanpa akhir). Berkas di node lain tetap dilayani (200).
- **Cincin pulih:** node tetangga memakai successor list dan stabilize; setelah 1 dari 8 node dimatikan, cincin pulih dalam 10 detik dan lookup tidak lagi menunjuk node mati.
- **Duplikat:** 5 `STORE_FILE` identik bersamaan menghasilkan 1 penulisan disk, sisanya dijawab ulang.

## 6. Demo (urutan saran, 3 terminal)
1. Terminal 1: `.venv\Scripts\python.exe scripts\launch_cluster.py start --nodes 4 --no-mpi`, buka http://127.0.0.1:8080/
2. Unggah beberapa berkas di UI; unduh dua kali, perhatikan sumber berubah dari `network-lookup` ke `cache-hit`.
3. Terminal 2: `.venv\Scripts\python.exe scripts\kill_node.py --index 2`; unduh berkas milik node 2: panel 503 muncul, chip node merah, monitor memperlihatkan `rpc.retry`, `rpc.timeout`, `node.down`.
4. Terminal 3: `.venv\Scripts\python.exe scripts\launch_cluster.py restart-node --index 2`; berkas bisa diunduh lagi.
5. Beban: `.venv\Scripts\python.exe scripts\load_test.py --duration 15`.

## 7. Bukti pengujian
- `pytest`: 129 lulus, 2 di-skip (tes MPI, `mpiexec` tidak ada), 0 gagal. Mencakup unit, integrasi, dan fault (node mati, cincin pulih, loop guard).
- Tes kegagalan ikut ada: header rusak, data terpotong, method tidak dikenal, timeout, node mati, berkas tidak ditemukan, `file_id` jelek, journal rusak.

## 8. Batasan (jujur)
- **MPI belum terbukti.** Kode coordinator/worker belum pernah dijalankan karena MS-MPI belum terpasang. Job batch otomatis berjalan mode lokal.
- Tanpa replikasi: node mati berarti berkas di node itu tidak tersedia (503). Ini sesuai ruang lingkup (replikasi, autentikasi, enkripsi masuk "Won't").
- Tanpa handoff data saat node baru bergabung.
- Load test di Windows berulang cepat bisa menghabiskan port sementara (error 10048 di sisi klien); beri jeda 1 - 2 menit antar-run.
- UI belum diperiksa di browser terhadap backend nyata (daftar di `docs/UI_AUDIT.md`).
- Angka di atas dari satu mesin, localhost, dan tidak menggambarkan jaringan nyata.
