# 04 — RPC LAYER (Marshalling, Wire, At-most-once, Duplicate Filtering)

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Distributed Systems Engineer.** Implementasikan library RPC tingkat rendah di `distristore/rpc/` — ini **Tier 2** dan fondasi seluruh sistem. Memenuhi **FR-01** (marshalling pass-by-copying) dan **FR-02** (At-most-once + duplicate filtering). Jadwal: Fase A = Minggu 1-2 (marshal/wire/client/server), Fase B = Minggu 5-6 (dedup) — boleh dikerjakan sekaligus.

## Wajib baca dulu
`00_global_contract.md` §6 (wire protocol, method IDs, status code) dan §4 (konstanta). **Implementasikan format biner persis seperti di sana.**

## Modul & Spesifikasi

### `rpc/marshal.py`
- `encode(value) -> bytes`, `decode(buf, offset=0) -> (value, new_offset)`; tag & layout sesuai §6.3 (little-endian).
- Tipe yang didukung: `None, int(i64), float, bool, str, bytes, list/tuple, dict(str->value)`. Tipe lain → `MarshalError`.
- **bool diperiksa sebelum int** (karena `bool` subclass `int`).
- Batas keamanan decode: panjang string/bytes/list tidak boleh melebihi sisa buffer; kedalaman nest ≤ 16; jumlah elemen ≤ 1_000_000 → jika melanggar `MarshalError` (anti-DoS).
- Pass-by-copying: hasil decode adalah objek baru; tidak ada referensi/pointer/id objek yang dikirim.

### `rpc/wire.py`
- `HEADER = struct.Struct('<4sBBHHB16sQ')` (35 byte).
- `send_frame(sock, header_fields, body_bytes)` dan `recv_frame(sock) -> (header, body)`.
- `recv_exact(sock, n)` menangani pembacaan parsial (loop `recv` sampai n byte; EOF dini → `ConnectionClosed`).
- Validasi: magic, version, kind, `length ≤ MAX_FRAME`; pelanggaran → `ProtocolError` dan tutup koneksi.
- `hexdump(data, limit=32)` untuk log DEBUG (bukti "stream heksadesimal").

### `rpc/methods.py`
Registry: `Method(id, name, at_most_once: bool)` untuk 10 method §6.4. Enum `Status` (0..6).

### `rpc/errors.py`
`RpcError` (base) → `RpcTimeout`, `RpcConnectionError`, `RpcRemoteError(status, message)`, `ProtocolError`, `MarshalError`.

### `rpc/client.py` — `RpcClient`
```python
class RpcClient:
    def __init__(self, cfg: Config, client_id: bytes | None = None, events: EventBus | None = None): ...
    def call(self, host: str, port: int, method: Method, *args,
             timeout: float | None = None, retries: int | None = None) -> Any: ...
```
- `client_id` = `uuid4().bytes` dibuat sekali per instance. `seq` = counter u64 monoton (dilindungi lock) — **dialokasikan sekali per `call()`**, dipakai ulang di semua retry.
- Tiap percobaan: `socket.create_connection((host,port), timeout)`, `TCP_NODELAY`, kirim frame request, baca frame response, tutup. Cek `client_id`+`seq`+`method_id` pada respons cocok.
- Retry hanya untuk `socket.timeout`/`ConnectionError`/EOF; **tidak** retry untuk `RpcRemoteError` (itu jawaban sah). Jeda `DS_RPC_RETRY_BACKOFF_S`.
- Emit event: `rpc.call` (INFO tiap panggilan sukses; ringkas), `rpc.retry`, `rpc.timeout` (setelah habis), `rpc.duplicate_filtered` (bila respons berflag `REPLAYED`).
- Setelah habis percobaan: `RpcTimeout` (jika terakhir timeout) atau `RpcConnectionError` (jika ditolak/reset).
- Statistik: counter `calls, retries, timeouts, duplicates_filtered` (dibaca Metrics).
- Thread-safe (bisa dipakai banyak thread sekaligus; tidak berbagi socket).

### `rpc/server.py` — `RpcServer`
```python
class RpcServer:
    def __init__(self, host, port, handlers: dict[int, Callable[..., Any]], cfg, dedup: DedupTable | None, fault_hooks=None): ...
    def start(self) -> None   # thread accept
    def stop(self, grace: float = 3.0) -> None
```
- Socket listen `SO_REUSEADDR`, `backlog=128`; tiap koneksi diproses oleh `ThreadPoolExecutor(max_workers=32)`; satu request per koneksi (sesuai client).
- Dispatch: `method_id` tidak dikenal → respons `UNKNOWN_METHOD`. Eksepsi domain dipetakan: `NotFound→NOT_FOUND`, `IntegrityError→INTEGRITY_ERROR`, `ValueError/MarshalError→BAD_REQUEST`, `LoopDetected→LOOP_DETECTED`, lainnya → `INTERNAL_ERROR` (log traceback, **server tidak boleh mati**).
- **At-most-once** (method dengan `at_most_once=True`), algoritma:
  ```
  key = (client_id, seq)
  state = dedup.begin(key)         # atomik
  if state is DONE:      kirim respons tersimpan, flags |= REPLAYED; return
  if state is INFLIGHT:  tunggu event selesai (timeout = 2×rpc_timeout); kirim hasil, flags |= REPLAYED
  if state is NEW:       jalankan handler → dedup.finish(key, status, body) [tulis journal] → kirim respons
  ```
  Jika handler melempar eksepsi, simpan **status error** juga sebagai hasil final (retry tidak boleh mengeksekusi ulang operasi yang gagal separuh jalan).
- `fault_hooks` (hanya untuk test): `drop_response_once: set[(client_id,seq)]` → eksekusi handler normal, simpan dedup, **jangan kirim respons** (tutup socket) — mensimulasikan respons hilang agar client retry.
- Log DEBUG: hex dump 32 byte pertama body masuk/keluar; log INFO ringkas per request (method, client_id[:8], seq, status, durasi ms, replayed).

### `rpc/dedup.py` — `DedupTable`
API: `begin(key) -> (state, entry|None)`, `finish(key, status, body)`, `wait(key, timeout)`, `size()`, persistensi journal sesuai prompt **03 §B**. Batas `DS_DEDUP_MAX_ENTRIES`, TTL `DS_DEDUP_TTL_S`; eviction oleh `OrderedDict` (FIFO terlama). Thread-safe (satu `Lock` + `threading.Event` per entri INFLIGHT).

## Acceptance Criteria → harus ada test (nama file test di prompt 11)
1. **Round-trip marshal** untuk semua tipe, termasuk nested, bytes 1 MiB, unicode, int ±2^63; `encode(1)` byte-nya persis `01 01 00 00 00 00 00 00 00` (tag + i64 LE) → bukti little-endian.
2. Fuzz decode: 10 000 buffer acak/terpotong → hanya `MarshalError`, tidak ada crash/hang/alokasi besar.
3. `recv_exact` benar pada pengiriman 1 byte per `send` (partial read).
4. Frame > `MAX_FRAME` ditolak tanpa alokasi besar.
5. **FR-02:** 5 thread memanggil `STORE_FILE` dengan `(client_id, seq)` **identik** bersamaan → handler tereksekusi **tepat 1×** (counter di handler = 1), 4 respons berflag `REPLAYED`, semua isi respons sama.
6. **Respons hilang:** `drop_response_once` → client timeout lalu retry (seq sama) → sukses, handler tetap 1×.
7. Timeout: server yang tidur 5 s → client `RpcTimeout` dalam ≈ `(retries+1) × timeout` (± 0.5 s).
8. Node mati (port tertutup) → `RpcConnectionError` cepat, setelah retry.
9. Restart server dengan journal → `(client_id, seq)` lama tetap `REPLAYED` (FR-02 tahan crash).
10. `scripts/check_no_http.py` lulus: tidak ada import `http`, `urllib`, `requests`, `flask`, `aiohttp` di `distristore/{rpc,chord,storage,mpi}` (**FR-01**).
11. Throughput sanity: ≥ 500 RPC `PING`/detik di localhost (satu client, banyak thread).

## Jangan
- Jangan pakai `pickle`, `json`, `xmlrpc`, `grpc`, `socketserver.HTTPServer`.
- Jangan membagi koneksi antar-thread tanpa kunci; jangan menyimpan koneksi persisten (MVP: 1 koneksi per call).
- Jangan retry dengan seq baru.
- Jangan mengeksekusi handler dua kali untuk kunci dedup yang sama dalam kondisi apa pun.
