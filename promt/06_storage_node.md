# 06 — STORAGE NODE (Tier 4: RpcServer + ChordNode + BlobStore)

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Backend Engineer.** Rangkai prompt 03 (BlobStore), 04 (RPC) dan 05 (Chord) menjadi **satu proses storage node** yang bisa dijalankan, di-kill, dan dijalankan ulang.

## Prasyarat
Prompt 03, 04, 05 sudah selesai & lulus test unit-nya.

## Entry point
```
.venv/bin/python -m distristore.storage --index 0                       # node pertama (bikin ring)
.venv/bin/python -m distristore.storage --index 1 --join 127.0.0.1:8001 # node lain
# (Windows: .venv\Scripts\python.exe -m distristore.storage ...)
```
Argumen: `--index i` (port = `DS_NODE_BASE_PORT + i`), `--port` (override), `--join host:port` (opsional), `--data-dir`, `--node-count N` (dipakai mode ID `even`). `__main__` **wajib memanggil `ensure_venv()` paling awal**.

## `storage/node_server.py` — `StorageNode`
Komposisi:
```python
class StorageNode:
    def __init__(self, cfg, index, join: NodeRef | None, node_count: int | None): ...
    # membuat: BlobStore(data_dir/node_<port>), DedupTable(journal), RpcServer, ChordNode
    def start(self); def stop(self); def wait_ready(self, timeout) -> bool
```
Registry handler (method id → fungsi):

| Method | Handler | Catatan |
|---|---|---|
| `PING` | `{node_id}` | |
| `FIND_SUCCESSOR`, `GET_PREDECESSOR`, `NOTIFY`, `GET_SUCCESSOR_LIST` | didelegasikan ke `ChordNode` | |
| `STORE_FILE` | validasi arg (tipe, `file_id` 40 hex, `len(payload) ≤ DS_MAX_UPLOAD_BYTES`, `0 ≤ key < 2^m`, `key == int(file_id,16) % 2^m` → jika tidak `BAD_REQUEST`) lalu `BlobStore.put(...)` | **at_most_once**; kembalikan `{stored:true,size}` |
| `RETRIEVE_FILE` | `BlobStore.get` → `{filename, sha256, size, payload}` | `NotFound`→`NOT_FOUND` |
| `LIST_FILES` | `BlobStore.list()` → list dict ringkas | |

Aturan:
- Node **tidak** memeriksa apakah ia "berhak" atas `K` saat `STORE_FILE` (tidak ada handoff; ring bisa berubah). Cukup log WARNING bila `K ∉ (pred, self]` dan lanjut simpan.
- Respons `STORE_FILE` ber-seq sama harus **idempoten** lewat dedup (sudah ditangani `RpcServer`).
- Log terstruktur ke `logs/node_<port>.log` + stdout: format `ts level node=<id> msg`. Setiap `STORE_FILE`/`RETRIEVE_FILE` mencatat `file_id[:8]`, ukuran, durasi.
- `wait_ready()`: `True` bila server listen **dan** successor sudah bukan `None` serta fingers terisi ≥ 1 putaran penuh (untuk ring ≥ 2 node: successor ≠ self).

## Siklus hidup
1. Start: `ensure_venv()` → load config → `BlobStore.recover()` → replay dedup journal → start `RpcServer` → `ChordNode.join(...)` → start thread stabilizer → log `node.ready`.
2. SIGTERM/SIGINT: stop stabilizer, `RpcServer.stop(grace=3)`, flush journal, exit 0.
3. **SIGKILL (uji fault):** tidak ada cleanup; start ulang dengan `--index` sama harus: pulih dari disk, `--join` ke node hidup, melayani berkas lamanya (data persisten).
4. Port bentrok → pesan jelas + exit code 3.

## Deliverables
- `distristore/storage/{__init__,node_server,__main__}.py` (+ `store.py` dari prompt 03).
- `tests/integration/test_storage_node.py`: jalankan 1 node via subprocess (`sys.executable -m distristore.storage ...`), uji `STORE_FILE`/`RETRIEVE_FILE`/`LIST_FILES` memakai `RpcClient`.

## Acceptance Criteria
1. Upload→download via RPC langsung ke node: bytes identik; `LIST_FILES` memuat entri.
2. 5 `STORE_FILE` identik (client_id & seq sama) paralel → file ditulis 1× (mtime blob tidak berubah setelah panggilan pertama), respons berflag `REPLAYED`.
3. `STORE_FILE` dengan sha256 salah → `INTEGRITY_ERROR`; tidak ada file tersisa.
4. `STORE_FILE` dengan `key` tidak cocok `file_id` → `BAD_REQUEST`.
5. Kill -9 lalu start ulang → `RETRIEVE_FILE` berkas lama sukses; replay seq lama → `REPLAYED`.
6. Ring 4 node (subprocess): semua `wait_ready()` true ≤ 15 s; `FIND_SUCCESSOR` konsisten dari tiap node.
7. Tidak ada import terlarang (cek `scripts/check_no_http.py`).

## Jangan
- Jangan membuka port HTTP di storage node (termasuk health endpoint HTTP).
- Jangan menyimpan state ring di disk (ring dibentuk ulang dari `--join`).
- Jangan memakai nama berkas klien sebagai path.
