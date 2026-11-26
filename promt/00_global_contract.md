# 00 — GLOBAL CONTRACT (Single Source of Truth)

> **Wajib dibaca di AWAL setiap sesi.** Semua file prompt lain (`01_…` sampai `13_…`) tunduk pada file ini.
> Kalau ada konflik antara file prompt lain dan file ini, **file ini yang menang**.

---

## 1. Ringkasan Proyek

**DistriStore** adalah purwarupa *Distributed File Storage System* untuk mata kuliah Sistem Terdistribusi (Teknik Informatika, Semester 5). Tujuannya BUKAN aplikasi komersial, tapi **demonstrasi implementasi konsep inti sistem terdistribusi**:

| Konsep | Implementasi di proyek ini |
|---|---|
| Arsitektur hibrida | Master-Worker (eksternal) + P2P terstruktur (storage nodes) |
| Komunikasi internal | **RPC buatan sendiri di atas TCP socket** (bukan HTTP), pass-by-copying, semantik **At-most-once** + duplicate filtering |
| Penamaan & lokasi | **Chord DHT** (flat naming, SHA-1, Finger Table, kompleksitas O(log N)) |
| Komputasi paralel | **MPI** (mpi4py): `Scatter`/`Gather` + `Isend`/`Irecv` non-blocking |
| Optimasi latensi | **LRU Cache** (kapasitas 1000) + **Lease-based consistency** (TTL 30 detik) |
| Toleransi kegagalan | Timeout watchdog → cache invalidation → HTTP 503 tanpa crash |

**Stack:** Python 3.11+ , **Flask** (hanya untuk REST gateway + halaman web di Master), `socket`/`threading` stdlib (RPC & Chord), `mpi4py` (MPI), `pytest` (test).

**Out of scope (JANGAN dikerjakan):** autentikasi/otorisasi, enkripsi, replikasi antar-node, dashboard grafis canggih, data handoff saat node join, rebalancing.

---

## 2. ATURAN `.venv` (WAJIB, TANPA PENGECUALIAN)

Pemilik proyek meminta: **semua instalasi Python harus di dalam `.venv`, tidak boleh langsung (global).**

1. Buat venv di root proyek: `python -m venv .venv` (nama folder harus persis `.venv`).
2. **Dilarang keras:** `pip install …` tanpa venv, `pip install --user`, `sudo pip`, `pip install --break-system-packages`, `python -m pip install` memakai interpreter sistem, `pipx`/`conda` global untuk dependency proyek.
3. Selalu pakai interpreter venv secara eksplisit di script/otomasi:
   - Linux/macOS: `.venv/bin/python -m pip install -r requirements.txt`
   - Windows: `.venv\Scripts\python.exe -m pip install -r requirements.txt`
   - Di dalam kode Python: `[sys.executable, "-m", "pip", ...]` dan semua child process (`subprocess`, `mpiexec`) dijalankan dengan `sys.executable` (yang sudah venv).
4. Saat menjalankan `pip` lewat script, set env `PIP_REQUIRE_VIRTUALENV=1` agar pip menolak install di luar venv.
5. Proyek harus punya **venv guard**: `distristore/common/venv_guard.py` dengan fungsi `ensure_venv()` (cek `sys.prefix != sys.base_prefix`). Dipanggil di awal SETIAP entry point (`storage`, `master`, `mpi`, dan semua `scripts/*.py`). Jika tidak di venv → cetak pesan jelas + `sys.exit(2)`. **Tidak ada flag bypass.**
6. `.venv/` masuk `.gitignore`. Jangan pernah commit isinya.
7. Satu-satunya hal di luar venv: **library MPI tingkat sistem** (OpenMPI / MS-MPI) yang dibutuhkan `mpi4py` untuk build. Itu bukan paket Python. Agent **dilarang menginstalnya diam-diam**: cukup deteksi (`shutil.which("mpiexec")`), lalu **laporkan ke pemilik** perintah yang perlu dijalankan (mis. `sudo apt install openmpi-bin libopenmpi-dev` di Ubuntu, `brew install open-mpi` di macOS, install **MS-MPI** di Windows).
8. Setelah selesai, verifikasi: `python -c "import sys; print(sys.prefix != sys.base_prefix)"` harus `True` dari interpreter yang dipakai.

---

## 3. Struktur Folder Proyek (final, jangan diubah sembarangan)

```
distristore/                       <- root repo
├── .venv/                         # JANGAN di-commit
├── .gitignore
├── .env.example
├── README.md
├── pyproject.toml                 # konfigurasi pytest (+ markers) & metadata
├── requirements.txt               # runtime: Flask, mpi4py
├── requirements-dev.txt           # pytest, pytest-timeout, pytest-cov, requests
├── distristore/
│   ├── __init__.py
│   ├── common/
│   │   ├── config.py              # dataclass Config, baca env DS_*
│   │   ├── ids.py                 # SHA-1, file_id, key K, node_id
│   │   ├── events.py              # EventBus (ring buffer + subscriber queue)
│   │   ├── logging_setup.py
│   │   └── venv_guard.py          # ensure_venv()
│   ├── rpc/
│   │   ├── marshal.py             # encode/decode tipe data (little-endian)
│   │   ├── wire.py                # framing + header
│   │   ├── methods.py             # registry Method IDs + flag at_most_once
│   │   ├── errors.py              # RpcTimeout, RpcConnectionError, RpcRemoteError
│   │   ├── dedup.py               # DedupTable (+ journal)
│   │   ├── client.py              # RpcClient (stub sisi pemanggil)
│   │   └── server.py              # RpcServer (stub sisi penerima)
│   ├── chord/
│   │   ├── ring.py                # aritmatika lingkaran, in_range, simulasi ring statis
│   │   ├── finger_table.py
│   │   └── node.py                # ChordNode + stabilizer threads
│   ├── storage/
│   │   ├── store.py               # BlobStore (file system)
│   │   ├── node_server.py         # merangkai RpcServer + ChordNode + BlobStore
│   │   └── __main__.py            # python -m distristore.storage
│   ├── master/
│   │   ├── app.py                 # Flask app factory create_app()
│   │   ├── api.py                 # blueprint HTTP (tipis, tanpa logika bisnis)
│   │   ├── service.py             # logika bisnis (tanpa import Flask)
│   │   ├── lru_cache.py           # LRUCache + Lease
│   │   ├── node_registry.py       # daftar node, health check, pilih entry node
│   │   ├── jobs.py                # JobManager (lokal & delegasi MPI)
│   │   ├── coordinator_client.py  # klien RPC ke koordinator MPI (port 9000)
│   │   ├── metrics.py
│   │   ├── sse.py
│   │   └── __main__.py            # python -m distristore.master
│   ├── mpi/
│   │   ├── coordinator.py         # rank 0
│   │   ├── worker.py              # rank >= 1
│   │   ├── tasks.py               # fungsi murni verifikasi (dipakai MPI & lokal)
│   │   └── __main__.py            # dijalankan lewat mpiexec
│   └── web/
│       ├── templates/index.html
│       └── static/{app.js,style.css}
├── scripts/
│   ├── setup_env.py               # buat .venv + install (lihat 12)
│   ├── launch_cluster.py          # start|stop|status
│   ├── kill_node.py
│   ├── reset_data.py
│   ├── load_test.py
│   ├── check_no_http.py           # static check: tidak ada HTTP di modul internal
│   └── collect_evidence.py        # hasilkan reports/evidence.md untuk laporan
├── tests/{unit,integration,fault}/
├── data/                          # runtime, di-gitignore
├── logs/                          # runtime, di-gitignore
└── reports/                       # hasil evidence
```

---

## 4. Konstanta & Konfigurasi (env var, default)

Semua dibaca lewat `distristore/common/config.py` (satu dataclass `Config`, immutable). **Tidak boleh ada angka ajaib tersebar di kode.**

| Env var | Default | Arti |
|---|---|---|
| `DS_HOST` | `127.0.0.1` | host semua komponen (simulasi localhost) |
| `DS_GATEWAY_PORT` | `8080` | Flask Master (REST + web UI) |
| `DS_COORD_PORT` | `9000` | koordinator MPI (rank 0) menerima RPC dari Master |
| `DS_NODE_BASE_PORT` | `8001` | storage node ke-i memakai `BASE + i` (i mulai 0) |
| `DS_NODE_COUNT` | `4` | jumlah storage node mode dev (test ring pakai 16) |
| `DS_NODE_ID_MODE` | `hash` | `hash`: `node_id = SHA1("host:port") mod 2^m`; `even`: `node_id = i * (2^m / N)` (dipakai test 16 node) |
| `DS_M_BITS` | `16` | ukuran ruang ID Chord = `2^16 = 65536` |
| `DS_SUCCESSOR_LIST_SIZE` | `3` | |
| `DS_STABILIZE_INTERVAL_S` | `1.0` | interval stabilize / fix_fingers / check_predecessor |
| `DS_RPC_TIMEOUT_S` | `2.0` | timeout per percobaan (connect + baca respons) |
| `DS_RPC_RETRIES` | `2` | retry setelah percobaan pertama (total 3 percobaan, **seq sama**) |
| `DS_RPC_RETRY_BACKOFF_S` | `0.1` | jeda antar retry |
| `DS_LRU_CAPACITY` | `1000` | |
| `DS_LEASE_TTL_S` | `30` | masa sewa entri cache (absolut dari waktu `put`, TIDAK diperpanjang saat hit) |
| `DS_MAX_UPLOAD_BYTES` | `10485760` | 10 MiB |
| `DS_MPI_MIN_FILES` | `8` | job dengan berkas < nilai ini dijalankan lokal (RSK-03) |
| `DS_MPI_WORKERS` | `3` | jumlah worker rank (total proses `mpiexec -n 4`) |
| `DS_DEDUP_MAX_ENTRIES` | `10000` | |
| `DS_DEDUP_TTL_S` | `600` | |
| `DS_DATA_DIR` | `./data` | |
| `DS_LOG_DIR` | `./logs` | |
| `DS_LOG_LEVEL` | `INFO` | |

Port 9001, 9002, … yang disebut di PRD untuk worker MPI hanya **informasi simulasi**: MPI memakai transport sendiri, **jangan bind port tersebut manual**.

---

## 5. Identifier & Hashing

```python
m = Config.m_bits                       # 16
SPACE = 2 ** m

file_id  = sha1(filename_utf8).hexdigest()          # 40 hex char, ini yang dipakai di URL /files/{id}
K        = int(file_id, 16) % SPACE                  # kunci Chord
node_id  = int(sha1(f"{host}:{port}").hexdigest(), 16) % SPACE     # mode "hash"
node_id  = i * (SPACE // N)                                         # mode "even"
```

- Berkas dengan **nama sama → `file_id` sama → menimpa** (overwrite sah, via request baru dengan seq baru).
- Simpul `S` bertanggung jawab atas `K` jika `K ∈ (pred(S), S]` pada lingkaran = **successor(K)** = node pertama dengan `id ≥ K` (melingkar).
- Finger table (1-indexed, sesuai PRD): `FT_p[i] = succ((p + 2^(i-1)) mod 2^m)`, `i = 1..m`.
- Interval melingkar: `in_range(x, a, b, inclusive_right)`; jika `a == b` dianggap **seluruh lingkaran** (kasus ring 1 node).

---

## 6. RPC Wire Protocol (kontrak biner — ikuti persis)

**Semua integer little-endian.** Tidak ada HTTP/JSON/pickle di jalur RPC.

### 6.1 Framing
`[uint32 LE: panjang_payload][payload]`. `MAX_FRAME = 16 MiB + 64 KiB` (lebih dari itu → tolak & tutup koneksi).

### 6.2 Header payload (35 byte) — `struct.Struct('<4sBBHHB16sQ')`

| Field | Tipe | Isi |
|---|---|---|
| magic | 4s | `b"DSRP"` |
| version | u8 | `1` |
| kind | u8 | `1` REQUEST, `2` RESPONSE |
| method_id | u16 | lihat 6.4 |
| status | u16 | `0` di request; kode status di response |
| flags | u8 | bit0 = `REPLAYED` (respons berasal dari tabel dedup, bukan eksekusi baru) |
| client_id | 16s | UUID bytes pemanggil (dibuat sekali per proses client) |
| seq | u64 | nomor urut per `client_id`, naik monoton; **retry memakai seq yang sama** |

Setelah header: **body** hasil marshalling.

### 6.3 Marshalling (pass-by-copying, tidak ada pointer/referensi)
Tag `u8` lalu data: `0 NONE`, `1 INT (i64)`, `2 FLOAT (f64)`, `3 BOOL (u8)`, `4 STR (u32 len + UTF-8)`, `5 BYTES (u32 len + raw)`, `6 LIST (u32 n + item…)`, `7 DICT (u32 n + (STR key, value)…)`.
Body request = satu `LIST` berisi argumen posisional. Body response = satu nilai (biasanya `DICT`); untuk status ≠ 0 body = `STR` pesan error.
Untuk keperluan inspeksi/debug, payload BYTES **dicatat di log sebagai hex dump** (maks 32 byte pertama) — ini wujud "stream heksadesimal" di PRD.

### 6.4 Method IDs

| ID | Nama | Argumen | Hasil | at_most_once |
|---|---|---|---|---|
| 1 | `PING` | `[]` | `{node_id}` | tidak |
| 2 | `FIND_SUCCESSOR` | `[key:int, path:list[int]]` | `{node_id, host, port, hops, path}` | tidak |
| 3 | `STORE_FILE` | `[file_id, key, filename, sha256, payload:bytes]` | `{stored:true, size}` | **YA** |
| 4 | `RETRIEVE_FILE` | `[file_id]` | `{filename, sha256, size, payload}` | tidak |
| 5 | `GET_PREDECESSOR` | `[]` | `{node_id,host,port}` atau `None` | tidak |
| 6 | `NOTIFY` | `[node_id, host, port]` | `True` | tidak (idempoten) |
| 7 | `LIST_FILES` | `[]` | `list[{file_id, key, filename, size, sha256}]` | tidak |
| 8 | `GET_SUCCESSOR_LIST` | `[]` | `list[{node_id,host,port}]` | tidak |
| 9 | `JOB_SUBMIT` | `[job_id, job_type, files:list[dict]]` | `{accepted:true}` | **YA** |
| 10 | `JOB_STATUS` | `[job_id]` | `{job_id,status,progress,result,error}` | tidak |

`hops = len(path) - 1` (jumlah forward antar-node; hop dari Master ke entry node **tidak** dihitung). `path` berisi `node_id` node-node yang menangani request, berurutan.

### 6.5 Status code RPC
`0 OK`, `1 NOT_FOUND`, `2 BAD_REQUEST`, `3 INTEGRITY_ERROR`, `4 INTERNAL_ERROR`, `5 UNKNOWN_METHOD`, `6 LOOP_DETECTED`.
Eksepsi sisi client: `RpcTimeout`, `RpcConnectionError` (keduanya = **node dianggap gagal**), `RpcRemoteError(status, message)`.

### 6.6 Aturan semantik
- Client: tiap `call()` membuat koneksi TCP baru (`TCP_NODELAY`), timeout `DS_RPC_TIMEOUT_S`, retry `DS_RPC_RETRIES` kali dengan **seq yang sama**.
- Server: untuk method `at_most_once`, kunci dedup = `(client_id, seq)`. Jika sudah pernah selesai → kembalikan respons tersimpan dengan flag `REPLAYED`, **tanpa eksekusi ulang**. Jika sedang dieksekusi (in-flight) → request kedua **menunggu** hasil yang pertama (coalescing).
- Modul `distristore/rpc|chord|storage|mpi` **dilarang** meng-import: `http`, `urllib`, `requests`, `flask`, `aiohttp`, `socketserver.*HTTP*`. Dicek oleh `scripts/check_no_http.py` (pengecualian: `distristore/master/*` dan `distristore/web/*` boleh Flask).

---

## 7. Kontrak REST API Master (port 8080, JSON, stateless)

| Method & Path | Fungsi | Sukses | Gagal |
|---|---|---|---|
| `GET /` | halaman web UI | 200 HTML | |
| `POST /api/v1/files` | upload (`multipart/form-data`, field `file`) | **200** `{file_id, key, filename, size, sha256, node:{id,host,port}, hops, resolve_source, resolve_ms}` | 400, 413, **503** |
| `GET /api/v1/files/{file_id}` | unduh biner | 200 + header di bawah | 404, 502, **503** |
| `GET /api/v1/files` | indeks metadata (agregasi `LIST_FILES` semua node, tanpa DB pusat) | 200 `{files:[…], nodes_queried, nodes_failed}` | |
| `POST /api/v1/jobs` | delegasi job; body `{"type":"verify_checksum"\|"size_index"}` | **202** `{job_id, mode:"mpi"\|"local"}` | 400, 503 |
| `GET /api/v1/jobs/{job_id}` | status job | 200 `{job_id,type,mode,status,progress,result,error}` | 404 |
| `GET /api/v1/telemetry` | header UI | 200 `{master:"up", nodes:[{id,port,up}], nodes_up, cache:{size,capacity}, coordinator:"up"\|"down"}` | |
| `GET /api/v1/metrics` | metrik kuantitatif | 200 `{cache:{hits,misses,hit_ratio,evictions,lease_expired,invalidations}, dht:{lookups,avg_hops,max_hops}, resolve_ms:{p50,p95,p99,count}, rpc:{calls,retries,timeouts,duplicates_filtered}}` | |
| `GET /api/v1/events` | SSE stream event | `text/event-stream` | |

Header respons unduh: `Content-Disposition`, `X-Resolve-Source: cache-hit|network-lookup`, `X-Resolve-Time-Ms`, `X-DHT-Hops`, `X-Checksum-SHA256`, `X-Served-By-Node: <node_id>`.
Format error seragam: `{"error": "<kode>", "detail": "<pesan>", "node": <id|null>}` dengan kode: `bad_request`, `too_large`, `not_found`, `integrity_error`, `service_unavailable`.
Master **tidak boleh crash** karena kegagalan node; semua eksepsi RPC dipetakan ke 503 (timeout/koneksi) atau 502 (integrity).

---

## 8. Event (SSE & log) — nama baku

`rpc.call`, `rpc.retry`, `rpc.timeout`, `rpc.duplicate_filtered`, `dht.lookup`, `dht.hop`, `cache.hit`, `cache.miss`, `cache.evict_lru`, `cache.lease_expired`, `cache.invalidate_node`, `node.down`, `node.up`, `file.stored`, `file.retrieved`, `job.submitted`, `job.dispatched_mpi`, `job.local`, `job.progress`, `job.done`, `job.failed`.
Bentuk: `{"seq":int,"ts":"ISO-8601","type":str,"msg":str,"data":dict}`. Ring buffer 500 event; SSE mengirim replay 50 terakhir saat konek.

---

## 9. Kualitas Kode (berlaku untuk semua prompt)

- Python 3.11+, type hints penuh, `logging` (bukan `print`) kecuali di `scripts/`.
- Thread-safety eksplisit: kunci (`threading.RLock`) hanya di struktur data; **jangan memegang lock saat melakukan I/O jaringan**.
- Tidak ada `except:` kosong; log + petakan eksepsi dengan benar.
- Test `pytest`; target coverage ≥ 80% untuk `rpc/`, `chord/`, `master/lru_cache.py`.
- Setiap file yang dibuat diberi docstring modul singkat (peran + referensi FR/RSK terkait).
- Jangan menambah dependency di luar `requirements*.txt` tanpa alasan tertulis.

---

## 10. Keputusan Desain yang Diambil (dokumen PRD ambigu/kurang)

1. **Gateway + Master = satu proses Flask** (modul `api.py` tipis, `service.py` berisi logika). PRD menyebut keduanya terpisah secara logis; cukup dipisah di level modul.
2. **Tanpa DB pusat untuk indeks metadata:** metadata ada di sidecar JSON pada storage node; UI mengagregasi lewat `LIST_FILES`.
3. **"Stream heksadesimal"** diwujudkan sebagai format biner little-endian + hex dump pada log (hex murni akan menggandakan ukuran data tanpa manfaat).
4. **Uji "5 panggilan identik bersamaan"** (FR-02) diterapkan pada **`STORE_FILE`** (operasi yang menulis ke disk). `RETRIEVE_FILE` bersifat idempoten dan tidak difilter.
5. **Koordinator MPI = rank 0** yang membuka socket RPC di port 9000; Flask tidak menjadi rank MPI. Ini menjaga Master tidak terblokir (FR-04).
6. **Topologi uji 16 node memakai ID merata** (`DS_NODE_ID_MODE=even`) agar batas hop ≤ 4 deterministik.
7. **Data handoff saat node join tidak diimplementasikan** (out of scope). Bentuk ring dulu sampai stabil, baru upload.
8. **Lease absolut:** TTL dihitung dari waktu `put`, hit tidak memperpanjang.
