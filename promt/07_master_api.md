# 07 — MASTER NODE: Flask REST API + Service Layer + SSE

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Backend Engineer (Flask).** Bangun Tier 1: gerbang REST + logika orkestrasi di Master. **Flask hanya dipakai di sini** (dan untuk melayani halaman web). Jadwal: Minggu 3-4 (REST + resolusi), cache di Minggu 7-8 (sementara pakai `NullCache` dengan antarmuka yang sama).

## Prasyarat
Prompt 03–06 selesai. Prompt 08 (cache) boleh menyusul: definisikan `CachePort` (Protocol) dan sediakan `NullCache` dulu.

## Arsitektur modul (pisahkan HTTP dari logika)

| File | Isi | Boleh import Flask? |
|---|---|---|
| `master/app.py` | `create_app(cfg=None) -> Flask`; merakit semua objek (EventBus, Metrics, RpcClient, NodeRegistry, LRUCache, JobManager) di `app.extensions["ds"]`; mendaftar blueprint & error handler; start thread latar | ya |
| `master/api.py` | Blueprint `/api/v1/*` + `GET /`; **hanya** parsing request → panggil `service` → serialisasi respons | ya |
| `master/service.py` | `FileService`: `upload()`, `download()`, `list_files()`, `resolve()` — **tanpa import Flask** | **tidak** |
| `master/node_registry.py` | daftar seed node dari config, status up/down, `pick_entry()`, health checker | tidak |
| `master/sse.py` | generator SSE dari `EventBus` | ya |
| `master/metrics.py` | counter + reservoir latensi | tidak |
| `master/__main__.py` | `ensure_venv()`, `create_app().run(host, port=DS_GATEWAY_PORT, threaded=True)` | ya |

## Kontrak endpoint
Ikuti **tabel §7 di `00_global_contract.md`** persis (path, kode status, bentuk JSON, header `X-*`). Detail tambahan:

### `POST /api/v1/files`
- `multipart/form-data`, field `file`. Tolak: tidak ada field → 400; nama kosong → 400; `Content-Length` atau panjang aktual > `DS_MAX_UPLOAD_BYTES` → 413 (set `app.config["MAX_CONTENT_LENGTH"]`).
- Nama berkas: ambil dari upload, normalisasi NFC + strip; **jangan** dipakai sebagai path. Simpan apa adanya (tampilan) di metadata.
- Langkah service (lihat 02 §3.1). Respons 200 contoh:
```json
{"file_id":"3f2a…(40 hex)","key":40211,"filename":"laporan.pdf","size":102400,
 "sha256":"…","node":{"id":40960,"host":"127.0.0.1","port":8003},
 "hops":2,"resolve_source":"network-lookup","resolve_ms":4.7}
```
### `GET /api/v1/files/{file_id}`
- Validasi regex `^[0-9a-f]{40}$` (huruf besar → 400). Stream bytes `application/octet-stream` + header kontrak. Nama unduhan dari metadata (`Content-Disposition: attachment; filename*=UTF-8''…`).
### `GET /api/v1/files`
- Agregasi `LIST_FILES` paralel (`ThreadPoolExecutor`, timeout 1 s/node), urut by `filename`. Sertakan `node_id`, `port` tiap berkas.
### `POST /api/v1/jobs` / `GET /api/v1/jobs/{id}`
- Validasi `type ∈ {verify_checksum,size_index}`. Delegasi ke `JobManager` (prompt 09). Balas **202** dan **tidak menunggu** job selesai.
### `GET /api/v1/telemetry`, `GET /api/v1/metrics`
- Sesuai kontrak; murah (< 5 ms), tanpa I/O jaringan sinkron (pakai state terakhir `NodeRegistry`).
### `GET /api/v1/events` (SSE)
- `Content-Type: text/event-stream`, header `Cache-Control: no-cache`, `X-Accel-Buffering: no`. Kirim replay 50 event terakhir, lalu stream; heartbeat komentar `: ping` tiap 15 s; baris `id: <seq>`, `event: <type>`, `data: <json>`. Cleanup subscriber saat koneksi putus (`GeneratorExit`).

## Logika `FileService` (inti)
```python
def resolve(self, file_id, key) -> Resolution:   # (node, hops, source, ms)
    t0 = perf_counter()
    entry = cache.get(file_id)                    # hit → source="cache-hit"
    if entry: ...
    else: node, hops, path = self._dht_lookup(key)   # source="network-lookup"
    ms = (perf_counter()-t0)*1000 ; metrics.observe_resolve(ms, source, hops)
```
- `_dht_lookup`: loop atas kandidat entry node dari `registry.entry_candidates()` (urut: up dulu); `RpcClient.call(FIND_SUCCESSOR, key, [])`; jika entry node gagal → tandai down, coba kandidat berikut; semua gagal → `ServiceUnavailable`. Emit `dht.lookup` (+ `dht.hop` per elemen `path`).
- Panggilan ke node tujuan gagal (`RpcTimeout/RpcConnectionError`) → **alur 02 §3.3**: `registry.mark_down(node)`, `cache.invalidate_node(node)`, emit `node.down`, lempar `ServiceUnavailable(node_id)` → HTTP 503.
- `RpcRemoteError(NOT_FOUND)` pada hit cache → `cache.invalidate(file_id)` → ulang resolve sekali; masih `NOT_FOUND` → `NotFound` → 404.
- `INTEGRITY_ERROR` / sha256 mismatch → `IntegrityFailure` → 502.
- Upload sukses → `cache.put`, emit `file.stored`; download sukses → emit `file.retrieved`.

## Penanganan error global
- `@app.errorhandler(Exception)` → JSON error seragam (500 `internal_error`), log traceback; **tidak pernah** membuat proses keluar.
- Pemetaan: `BadRequest→400`, `TooLarge→413`, `NotFound→404`, `IntegrityFailure→502`, `ServiceUnavailable→503`.
- Waktu terburuk respons 503 ≈ `(DS_RPC_RETRIES+1) × DS_RPC_TIMEOUT_S` + overhead (≤ ~7 s default). Tidak boleh ada request yang menggantung lebih lama.

## `NodeRegistry`
- Seed: `DS_NODE_COUNT` node `127.0.0.1:{BASE+i}`. Thread health: `PING` tiap 3 s (timeout 0.5 s, **tanpa retry**), update `up/down`, emit `node.down`/`node.up` hanya saat status **berubah**.
- `pick_entry()`: round-robin di antara node `up`; jika tidak ada → `None`.
- Thread-safe; `snapshot()` untuk telemetry.

## Deliverables
`distristore/master/{app,api,service,node_registry,sse,metrics,__main__}.py` + `common/events.py` (+ `lru_cache.py` interface; implementasi di 08, `jobs.py` di 09).
Tes: `tests/integration/test_api.py` (cluster 4 node via fixture, `requests`).

## Acceptance Criteria
1. Upload → 200; download → bytes **identik** (cek SHA-256), header `X-Resolve-Source`, `X-DHT-Hops`, `X-Checksum-SHA256` ada.
2. Upload nama sama dua kali → file_id sama, isi terbaru yang terunduh.
3. File besar 10 MiB lolos; 10 MiB + 1 byte → 413; field hilang → 400; id tidak valid → 400; id tak dikenal → 404.
4. Setelah `kill -9` node pemilik berkas: GET → **503** dalam ≤ 8 s, proses Master hidup, GET berkas lain (node lain) tetap 200, `/telemetry` menandai node down, event `node.down` & `cache.invalidate_node` muncul di SSE.
5. 50 request paralel (upload+download) tidak menghasilkan 5xx pada kondisi sehat.
6. SSE mengirim event saat upload (`dht.lookup`, `rpc.call`, `file.stored`) dalam < 1 s.
7. `service.py` tidak meng-import Flask (test AST).
8. Tidak ada import HTTP client di `service.py`/`node_registry.py` (komunikasi internal hanya `RpcClient`).

## Jangan
- Jangan menjalankan logika bisnis di handler Flask.
- Jangan menyimpan indeks berkas permanen di Master.
- Jangan memakai `requests`/`urllib` untuk memanggil storage node atau koordinator.
- Jangan menambah autentikasi, rate limiting, CORS.
