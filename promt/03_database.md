# 03 — DATABASE / PENYIMPANAN DATA (tanpa SQL)

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Data/Storage Engineer.** Rancang dan implementasikan **seluruh lapisan data** DistriStore. Proyek ini **sengaja tidak memakai database relasional/SQL** (inti tugasnya adalah namespace terdesentralisasi via Chord). "Database" di sini = 4 penyimpanan kecil berikut.

## Ringkasan 4 Penyimpanan

| # | Nama | Lokasi | Medium | Persisten? | Pemilik modul |
|---|---|---|---|---|---|
| A | Blob Store | tiap storage node | file system | ya | `storage/store.py` |
| B | Dedup Journal | tiap storage node | JSONL + dict memori | ya (replay saat start) | `rpc/dedup.py` |
| C | LRU Cache + Lease | Master | `OrderedDict` memori | tidak (volatil) | `master/lru_cache.py` |
| D | Job table, Event buffer, Metrics | Master / koordinator | memori | tidak | `master/jobs.py`, `common/events.py`, `master/metrics.py` |

Tidak ada: SQLite, MySQL, ORM, Redis. Dilarang meng-import `sqlite3`, `sqlalchemy`, `pymysql`, dll.

---

## A. Blob Store (per storage node)

**Tata letak** (per node, `base = $DS_DATA_DIR/node_<port>/`):
```
node_8001/
├── blobs/<file_id>.bin       # isi berkas mentah (bytes persis dari klien)
├── meta/<file_id>.json       # metadata sidecar
├── dedup/journal.jsonl       # lihat B
└── tmp/                      # area tulis sementara (dibersihkan saat start)
```
**`file_id` SELALU dipakai sebagai nama file di disk. Nama berkas dari klien TIDAK PERNAH dipakai sebagai path** (mencegah path traversal).

**Skema `meta/<file_id>.json`:**
```json
{
  "file_id": "40-hex sha1(filename)",
  "key": 12345,
  "filename": "laporan.pdf",
  "size": 102400,
  "sha256": "64-hex",
  "stored_at": "2026-11-26T09:00:00+07:00",
  "client_id": "uuid-hex",
  "seq": 17,
  "schema_version": 1
}
```
**Operasi `BlobStore`:**
- `put(file_id, key, filename, sha256, payload, client_id, seq) -> StoredInfo`
  1. validasi `len(file_id)==40` hex, `sha256(payload) == sha256` argumen, jika tidak → `IntegrityError`.
  2. tulis ke `tmp/<file_id>.<uuid>.part`, `flush()` + `os.fsync()`.
  3. `os.replace(tmp, blobs/<file_id>.bin)` (atomic di OS yang sama); tulis meta dengan pola tmp+fsync+`os.replace`. **Urutan: blob dulu, meta terakhir** (meta = "commit marker").
  4. fsync direktori jika platform mendukung (Linux/macOS; di Windows lewati).
- `get(file_id) -> (meta, bytes)`; `NotFound` jika blob **atau** meta tidak ada. Verifikasi ulang sha256 saat baca (deteksi bit-rot) → `IntegrityError`.
- `list() -> list[meta]` (baca semua `meta/*.json`; abaikan file korup, log WARNING).
- `exists(file_id)`.
- **Startup recovery:** hapus semua isi `tmp/`; hapus `blobs/*.bin` yatim (tanpa meta) — itu sisa crash di tengah `put`.
- Thread-safety: lock per `file_id` (dict of locks, dibersihkan), bukan lock global.
- Overwrite (nama sama) → atomic replace; pembaca bersamaan selalu melihat versi lama utuh atau baru utuh.

**Batas:** ukuran payload ≤ `DS_MAX_UPLOAD_BYTES`; lebih → `BAD_REQUEST`.

## B. Dedup Journal (At-most-once, FR-02)

Struktur memori: `dict[(client_id, seq)] -> Entry{state: INFLIGHT|DONE, status:int, body:bytes, finished_at:float}` + `OrderedDict` untuk batas `DS_DEDUP_MAX_ENTRIES` (10000) & TTL `DS_DEDUP_TTL_S` (600 s).
Journal `dedup/journal.jsonl` (append-only, 1 baris per entri DONE):
```json
{"c":"<client_id hex>","s":17,"m":3,"st":0,"b":"<base64 body respons>","t":1764150000.12}
```
- Tulis journal **setelah** eksekusi sukses dan **sebelum** mengirim respons (agar crash antara eksekusi & respons tetap aman saat retry).
- Saat start: replay journal, buang yang melewati TTL, rewrite ringkas jika file > 5 MiB.
- Body respons yang disimpan hanya untuk method `at_most_once` (kecil, tanpa payload berkas).
- Bukan DB: tidak ada query selain lookup kunci.

## C. LRU Cache + Lease (Master) — skema entri
```python
@dataclass(frozen=True)
class CacheEntry:
    file_id: str
    key: int
    node_id: int; host: str; port: int
    lease_expiry: float      # monotonic time absolut = put_time + DS_LEASE_TTL_S
    size: int; filename: str
```
- Struktur: `OrderedDict[file_id, CacheEntry]`, kapasitas keras `DS_LRU_CAPACITY` (1000). Detail perilaku di prompt **08**.
- Indeks sekunder `dict[node_id, set[file_id]]` agar `invalidate_node()` O(jumlah entri node).

## D. Struktur memori lain (Master)

**Job table** (`dict[job_id, Job]`, maksimal 200 job terakhir; yang lebih tua dibuang FIFO):
```python
@dataclass
class Job:
    job_id: str; type: Literal["verify_checksum","size_index"]
    mode: Literal["mpi","local"]; status: Literal["queued","running","done","failed"]
    total: int; done: int; result: dict|None; error: str|None
    created_at: float; finished_at: float|None
```
**Event buffer:** `collections.deque(maxlen=500)` + daftar `queue.Queue` subscriber (maks 100 item per subscriber; jika penuh, drop event terlama untuk subscriber tsb).
**Metrics:** counter atomik + reservoir 10 000 sampel `resolve_ms` (hitung p50/p95/p99).

## Indeks Metadata untuk UI (tanpa DB pusat)
`GET /api/v1/files` = Master memanggil `LIST_FILES` ke **semua node `up`** secara paralel (timeout pendek 1 s), menggabungkan hasil, menambahkan `node_id`. Node yang gagal dilaporkan di `nodes_failed`. Tidak ada tabel indeks permanen di Master.

## Deliverables
1. `distristore/storage/store.py` (`BlobStore`, `StoredInfo`, `NotFound`, `IntegrityError`).
2. Bagian persistensi `distristore/rpc/dedup.py` (`DedupTable` dengan journal) — koordinasikan dengan prompt 04.
3. Dataclass `CacheEntry`, `Job` di modul masing-masing.
4. `docs/DATA_MODEL.md`: salin skema + diagram tata letak direktori.
5. `scripts/reset_data.py`: hapus **hanya** isi `DS_DATA_DIR` dan `DS_LOG_DIR` setelah konfirmasi `--yes`; tolak jika path di luar root proyek.

## Acceptance Criteria (harus ada test-nya)
- `put` lalu `get` mengembalikan bytes identik; sha256 cocok.
- Simulasi crash: matikan proses di antara tulis blob dan tulis meta → restart → blob yatim dihapus, `list()` tidak memuat berkas setengah jadi.
- Dua `put` bersamaan nama sama → hasil akhir salah satu versi utuh (tidak tercampur).
- Nama berkas jahat (`../../etc/passwd`, `a/b\c`, unicode, 300 karakter) tidak pernah menjadi path; hanya `file_id`.
- Journal replay: restart node lalu kirim ulang `(client_id, seq)` lama → respons `REPLAYED`, blob tidak ditulis ulang (cek mtime).
- Payload korup (sha256 salah) → `IntegrityError`, tidak ada file tertinggal di `blobs/` maupun `tmp/`.

## Jangan
- Jangan memakai `pickle`/`shelve`/`sqlite3`.
- Jangan menyimpan nama asli berkas sebagai nama file di disk.
- Jangan menulis langsung ke path final (selalu tmp → replace).
