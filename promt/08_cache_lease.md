# 08 — LRU CACHE + LEASE-BASED CONSISTENCY

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Performance Engineer.** Implementasikan `distristore/master/lru_cache.py`. Memenuhi **FR-05**, kriteria **latensi < 100 ms**, dan mitigasi **RSK-02**. Jadwal: Minggu 7-8.

## Yang di-cache
Hanya **hasil resolusi lokasi**: `file_id → (node, lease)`. **Bukan isi berkas.** Tujuannya melewati lookup Chord (jaringan) pada akses berulang. (Skema entri di prompt 03 §C.)

## Antarmuka (`CachePort` Protocol — dipakai `FileService`)
```python
class LRUCache(CachePort):
    def __init__(self, capacity: int, lease_ttl_s: float, clock: Callable[[], float] = time.monotonic,
                 events: EventBus | None = None): ...
    def get(self, file_id: str) -> CacheEntry | None
    def put(self, file_id: str, key: int, node: NodeRef, filename: str, size: int) -> None
    def invalidate(self, file_id: str) -> bool
    def invalidate_node(self, node_id: int) -> int          # jumlah entri dibuang
    def sweep_expired(self) -> int
    def stats(self) -> CacheStats                            # hits, misses, evictions, lease_expired, invalidations, size, capacity, hit_ratio
    def __len__(self) -> int
```
`NullCache` (selalu miss) disediakan agar prompt 07 bisa berjalan sebelum 08.

## Semantik (WAJIB)
1. **Struktur:** `OrderedDict` (kunci terbaru di akhir). Satu `threading.Lock` untuk seluruh struktur (operasi O(1), tidak ada I/O di dalam lock).
2. **`get`:**
   - tidak ada → `misses += 1`, emit `cache.miss`, return `None`.
   - ada tapi `clock() >= lease_expiry` → **hapus**, `lease_expired += 1`, `misses += 1`, emit `cache.lease_expired` (data: `file_id[:8]`, umur entri), return `None`.
   - ada & lease valid → `move_to_end`, `hits += 1`, emit `cache.hit`, return entri.
3. **Lease absolut:** `lease_expiry = clock() + lease_ttl_s` dihitung saat `put`. **Hit TIDAK memperpanjang lease** (agar lokasi selalu divalidasi ulang ≤ 30 s; mencegah rute basi).
4. **`put`:** upsert (perbarui lease & pindah ke akhir). Jika `len > capacity` → buang entri paling lama (`popitem(last=False)`), `evictions += 1`, emit `cache.evict_lru` (data: `file_id` korban). **Kapasitas tidak pernah terlampaui** (RSK-02), bahkan di bawah akses paralel.
5. **`invalidate_node(node_id)`:** buang semua entri milik node (pakai indeks sekunder `dict[node_id,set[file_id]]`), `invalidations += n`, emit `cache.invalidate_node` (data: `node_id`, `count`). Indeks sekunder harus selalu konsisten dengan `OrderedDict` (juga saat eviction/expiry/upsert yang pindah node).
6. **`sweep_expired`:** dipanggil thread latar tiap 10 s (dijalankan oleh `app.py`); membuang semua entri kedaluwarsa agar memori tidak menahan data basi.
7. Waktu memakai `time.monotonic` (tahan perubahan jam sistem); `clock` dapat disuntik agar test bisa memajukan waktu tanpa `sleep`.
8. Konfigurasi dari `Config` (`DS_LRU_CAPACITY=1000`, `DS_LEASE_TTL_S=30`); untuk test cepat boleh dioverride lewat env.

## Integrasi dengan `FileService`
- `resolve()` memanggil `cache.get` lebih dulu; `source = "cache-hit"` hanya bila `get` mengembalikan entri.
- Kegagalan node → `invalidate_node` (alur 02 §3.3). `NOT_FOUND` dari node untuk entri hit → `invalidate(file_id)` lalu lookup ulang.
- Metrik `resolve_ms` dicatat per resolusi (keduanya: hit & miss) agar p50/p95/p99 bisa dibandingkan.

## Acceptance Criteria → test
1. LRU murni: kapasitas 3; put a,b,c; `get(a)`; put d → yang terbuang **b** (bukan a). `len == 3`.
2. Kapasitas 1000: put 1001 entri → `len == 1000`, `evictions == 1`, entri pertama hilang.
3. **FR-05 (FakeClock):** put; majukan 29.9 s → hit; majukan hingga 30.0 s → `get` = `None`, `lease_expired == 1`, event `cache.lease_expired` terpancar. Hit pada 29.9 s **tidak** memperpanjang lease.
4. **FR-05 (waktu nyata, marker `slow`):** TTL asli 30 s — unggah berkas, diamkan 31 s, GET → header `X-Resolve-Source: network-lookup` dan event `cache.lease_expired` muncul di SSE.
5. `invalidate_node`: 3 entri node A + 2 node B → panggil A → tersisa 2; indeks sekunder konsisten (assert internal).
6. Upsert yang memindahkan `file_id` dari node A ke B → indeks sekunder benar.
7. Stress: 16 thread × 20 000 operasi acak (get/put/invalidate) → tidak ada exception, `len ≤ capacity`, indeks konsisten.
8. **Latensi:** 100 000 `get` hit → p99 < 1 ms (jauh di bawah ambang 100 ms). Pada integrasi: 200 GET berulang satu berkas → `X-Resolve-Time-Ms` p99 < **100 ms** dan `hit_ratio` ≥ 0.9 setelah warm-up.
9. Hit ratio dilaporkan di `/api/v1/metrics` dan konsisten dengan counter.

## Jangan
- Jangan men-cache isi berkas.
- Jangan memperpanjang lease saat hit.
- Jangan memakai `functools.lru_cache`/library cache pihak ketiga (harus implementasi sendiri — tujuan akademis).
- Jangan menjalankan I/O/RPC di dalam lock.
