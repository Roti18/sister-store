# 05 — CHORD DHT (Flat Naming, Finger Table, Stabilization)

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Distributed Systems Engineer.** Implementasikan Chord murni di `distristore/chord/` dan `distristore/common/ids.py`. Memenuhi **FR-03** (hop ≤ log2 N) dan mitigasi **RSK-01**. Jadwal: Minggu 3-4.

## Wajib baca dulu
`00_global_contract.md` §5 (hashing, successor, finger table) dan §6.4 (`FIND_SUCCESSOR`, `GET_PREDECESSOR`, `NOTIFY`, `GET_SUCCESSOR_LIST`). Kerjakan **setelah** prompt 04 (RPC) selesai dan lulus test-nya.

## Modul

### `common/ids.py`
`sha1_int(data: bytes) -> int`, `file_id_for(filename: str) -> str`, `key_for(file_id: str, m: int) -> int`, `node_id_for(host, port, m) -> int`, `even_node_id(i, n, m) -> int`. Normalisasi nama berkas: `unicodedata.normalize("NFC", name).strip()` sebelum hash; nama kosong → `ValueError`.

### `chord/ring.py` (murni, tanpa jaringan)
- `in_range(x, a, b, inclusive_right=True, m=...)` pada lingkaran modulo `2^m`:
  - `a < b`: `a < x <= b` (atau `< b` bila `inclusive_right=False`)
  - `a > b` (melingkar): `x > a or x <= b`
  - `a == b`: **seluruh lingkaran** → `True` (kecuali `x == a` bila `inclusive_right=False`).
- `class StaticRing(node_ids, m)`: simulasi **offline** — hitung successor, finger table setiap node, dan `lookup(start_id, key) -> (node_id, path)` memakai algoritma yang sama dengan node nyata. Dipakai test cepat & `collect_evidence.py` (tanpa socket).

### `chord/finger_table.py`
`FingerTable(m, owner_id)` dengan `entries[1..m]`, `start(i) = (owner + 2^(i-1)) mod 2^m`, `closest_preceding(key, self_id) -> NodeRef | None` (cari dari `i=m` turun ke 1; ambil finger `f` dengan `f ∈ (self, key)` **eksklusif**, yang hidup). Dataclass `NodeRef(node_id, host, port)`.

### `chord/node.py` — `ChordNode`
State: `self_ref`, `predecessor: NodeRef|None`, `successor_list: list[NodeRef]` (panjang `DS_SUCCESSOR_LIST_SIZE`; `successor = successor_list[0]`), `fingers`, `lock` (RLock hanya untuk struktur data), `rpc: RpcClient`.

**`find_successor(key, path) -> dict`** (dipanggil oleh handler RPC `FIND_SUCCESSOR` dan lokal):
```
path = path + [self.id]
if len(path) > 2*m: raise LoopDetected                 # RSK-01 loop guard
if in_range(key, self.id, successor.id, inclusive_right=True):
    return {node_id: successor.id, host, port, hops: len(path)-1, path}
nxt = closest_preceding_finger(key)                    # dari finger table (snapshot di bawah lock)
if nxt is None or nxt.id == self.id:
    nxt = successor                                    # fallback
try:    return rpc.call(nxt.host, nxt.port, FIND_SUCCESSOR, key, path)   # rekursif
except (RpcTimeout, RpcConnectionError):
    tandai nxt mati (hapus dari fingers & successor_list), coba kandidat berikutnya
    (finger lebih kecil → successor_list berikutnya); jika habis → raise NoRoute
```
`hops = len(path) - 1` = jumlah forward antar-node (hop dari Master ke entry node tidak dihitung).

**Join:** `join(bootstrap: NodeRef | None)` — `None` → ring baru (`successor=self`, `predecessor=None`). Selain itu: `FIND_SUCCESSOR(self.id)` ke bootstrap → set successor. Data handoff **tidak** dilakukan (out of scope).

**Background thread** (periode `DS_STABILIZE_INTERVAL_S`, masing-masing `try/except` + log, tidak boleh mati):
- `stabilize()`: `x = successor.GET_PREDECESSOR()`; jika `x ∈ (self, successor)` → `successor = x`; lalu `successor.NOTIFY(self)`. Jika successor tidak merespons → geser ke `successor_list[1]` dst. (ini penyembuhan saat node mati). Perbarui `successor_list` dari `successor.GET_SUCCESSOR_LIST()` (prepend successor).
- `notify(n)`: jika `predecessor is None or n ∈ (predecessor, self)` → `predecessor = n`.
- `fix_fingers()`: round-robin satu finger per tick (`next_i`), `fingers[i] = find_successor(start(i))`. Saat startup lakukan **fill cepat** semua finger bila ring kecil.
- `check_predecessor()`: `PING` predecessor; gagal → `predecessor = None`.

Handler RPC yang disediakan `ChordNode`: `PING`, `FIND_SUCCESSOR`, `GET_PREDECESSOR`, `NOTIFY`, `GET_SUCCESSOR_LIST`.

## Perilaku kritis & edge case
- Ring 1 node: `successor = self`; `find_successor(k)` selalu `self` (`in_range` seluruh lingkaran).
- `key == node_id` suatu node: dilayani node tsb (successor(K) dengan `id ≥ K`). Algoritma standar tetap benar; jangan dimodifikasi.
- Jangan memegang `self.lock` saat memanggil RPC: ambil snapshot (`with lock: s = list(...)`), lepas lock, baru RPC.
- Setelah node mati: dalam ≤ `3 × interval` detik `successor_list`/predecessor tetangga pulih (uji di integration).
- Pesan log (INFO) per hop: `dht.hop node=<id> key=<K> -> next=<id>`; ringkasan lookup di Master: `dht.lookup key=… node=… hops=… path=[…]`.
- Konkurensi: `find_successor` boleh dipanggil paralel oleh banyak thread RPC.

## Acceptance Criteria → test
1. `in_range` — tabel kasus (≥ 20) termasuk wrap-around, `a==b`, batas inklusif/eksklusif.
2. `StaticRing` N=16, `even` ID, m=16: untuk 5 000 kunci acak **ditambah** semua `id`, `id-1`, `id+1` setiap node, dari **setiap start node**, `hops ≤ 4` (**FR-03 / kriteria kelulusan**). Cetak histogram hop.
3. N ∈ {1, 2, 3, 5, 8, 16, 32, 64}: `max_hops ≤ ceil(log2 N)` untuk mode `even`; untuk mode `hash` (acak) rata-rata ≤ `log2 N` (laporkan, tidak harus ketat).
4. **Linear vs logaritmik:** bandingkan hop dengan pencarian linear (jumlah node) pada N=16 → tulis di evidence.
5. Integrasi jaringan 8 node (proses nyata atau thread): lookup 200 kunci sama hasilnya dengan `StaticRing`.
6. Kill 1 dari 8 node → ≤ 10 s ring pulih; lookup semua kunci tetap berhasil (menunjuk node pengganti); tidak ada loop tak berujung (`LOOP_DETECTED` tidak muncul pada kondisi normal).
7. Loop guard: inject finger rusak (test) → `LOOP_DETECTED`, bukan hang.

## Jangan
- Jangan memakai tabel pencarian pusat atau dict global untuk memetakan key→node.
- Jangan iterasi linear atas seluruh node untuk lookup (itu melanggar FR-03).
- Jangan mengubah rumus finger table: `FT[i] = succ((p + 2^(i-1)) mod 2^m)`, `i = 1..m`.
