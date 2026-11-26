# 10 — FRONTEND: Single Page UI Minimalis (observabilitas-first)

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Frontend Engineer (vanilla).** Bangun satu halaman web di `distristore/web/` yang dilayani Flask di `GET /`. Visual **sengaja minimalis**; tujuannya memaksimalkan **observabilitas backend** (PRD §2.2). Jadwal: Minggu 3-4 (panel dasar), Minggu 7-8 (monitor lengkap).

## Batasan teknis
- HTML/CSS/JS **murni** (tanpa React/Vue/Tailwind/bundler/npm/CDN → harus jalan offline). Tiga file: `templates/index.html`, `static/style.css`, `static/app.js`.
- Semua teks dari server disisipkan dengan `textContent` (**bukan** `innerHTML`) → cegah XSS dari nama berkas.
- Hanya memakai endpoint kontrak §7 `00_global_contract.md`. Same-origin (tanpa CORS).
- Responsif sederhana (≥ 360 px), kontras cukup, elemen interaktif bisa diakses keyboard, label `<label for>` pada input.

## Tata letak: 3 modul

### 1. Modul Telemetri (Header) — polling `GET /api/v1/telemetry` tiap 2 s
- Status koneksi Master: `● Online` / `● Offline` (offline bila fetch gagal/timeout 2 s).
- **Ping (ms):** RTT fetch telemetry diukur di klien (`performance.now()`), tampil dengan 1 desimal.
- Node: `Nodes up: 3/4` + chip tiap node (id, port, hijau/merah) — dari `nodes[]`.
- Cache: `Cache: 412/1000` + bar tipis; `Hit ratio` dari `/metrics` (poll 5 s).
- Koordinator MPI: `MPI: up/down`.

### 2. Modul Interaksi Berkas (Main Client Panel)
- **Unggah:** `<input type=file>` + tombol Upload; cek ukuran di klien (≤ 10 MiB) sebelum kirim; progress sederhana (XHR `upload.onprogress` atau indikator "mengirim…"); setelah sukses tampilkan kartu hasil: `file_id`, `key (K)`, node pemilik (id:port), `hops`, `resolve_source`, `resolve_ms`.
- **Cari/Unduh by ID:** input `file_id` (40 hex, validasi di klien) + tombol Download → `fetch`; baca header `X-Resolve-Source` dan tampilkan **badge**: 🟢 `Cache Hit` atau 🔵 `Network Lookup`, plus `X-Resolve-Time-Ms`, `X-DHT-Hops`, `X-Served-By-Node`; unduh lewat `Blob` + `<a download>` (nama dari `Content-Disposition`). Setelah unduh, **bandingkan SHA-256 klien** (`crypto.subtle.digest`) dengan `X-Checksum-SHA256` dan tampilkan ✔/✘ (end-to-end validation).
- **Respons gagal deterministik:** 503 → panel merah "Layanan tidak tersedia (node X tidak merespons)" — **tidak ada spinner tak berujung**; semua `fetch` pakai `AbortController` timeout 10 s.
- **Indeks Metadata:** tabel dari `GET /api/v1/files` (kolom: Nama, File ID (8 char pertama + tombol salin penuh), Key K, Node pemilik (`id` / `:port`), Ukuran). Tombol Refresh + auto-refresh setelah upload. Klik baris → isi input ID. Tampilkan `nodes_failed` bila ada ("2 node tidak merespons").
- **Batch Jobs (kecil):** tombol "Verifikasi checksum semua berkas" & "Hitung indeks ukuran" → `POST /jobs`, poll `GET /jobs/{id}` tiap 1 s sampai `done/failed`; tampilkan `mode (mpi/local)`, progress bar, hasil JSON ringkas.

### 3. Modul Observabilitas (Live Monitor)
- `EventSource('/api/v1/events')`, auto-reconnect (jeda 1→5 s) dan indikator "stream terputus".
- Viewport bergaya terminal (monospace, latar gelap): satu baris per event `HH:MM:SS.mmm  [type]  msg`. Warna per keluarga: `rpc.*` biru, `dht.*` ungu, `cache.*` hijau/kuning (`lease_expired`/`evict_lru` kuning), `node.down`/`rpc.timeout` merah, `job.*` cyan, `file.*` putih.
- Maksimum 500 baris di DOM (buang yang terlama); auto-scroll yang berhenti saat pengguna scroll ke atas; tombol **Pause**, **Clear**, filter checkbox per keluarga (`rpc`, `dht`, `cache`, `node`, `job`, `file`).
- Event `rpc.duplicate_filtered` diberi penanda tebal supaya mudah ditunjukkan ke penguji.

## Struktur `app.js`
Modul fungsi terpisah (tanpa framework): `telemetry`, `files`, `jobs`, `monitor`, `util` (`fmtBytes`, `sha256Hex`, `fetchJson(url, opts, timeoutMs)`). Satu titik `init()`; tidak ada variabel global selain namespace `DS`.

## Deliverables
`distristore/web/templates/index.html`, `static/style.css`, `static/app.js`; route `GET /` di `api.py` (render template).

## Acceptance Criteria
1. Upload via UI → kartu hasil muncul; berkas tampil di tabel; klik baris mengisi input; unduh menghasilkan berkas **identik** dan ✔ checksum.
2. Unduh kedua kalinya dalam < 30 s → badge **Cache Hit**; setelah > 30 s idle → **Network Lookup** dan monitor menampilkan `cache.lease_expired`.
3. `kill -9` node pemilik → unduh menampilkan pesan 503 dalam ≤ ~8 s; chip node berubah merah ≤ 5 s; monitor menampilkan `rpc.retry`/`rpc.timeout`/`node.down`/`cache.invalidate_node`; halaman tetap berfungsi.
4. Monitor menerima event dalam < 1 s setelah aksi; tidak lebih dari 500 baris DOM setelah 2 000 event (uji manual/skrip).
5. Nama berkas `<img src=x onerror=alert(1)>.txt` tampil sebagai teks, tidak mengeksekusi script.
6. Tidak ada request ke domain eksternal (cek tab Network); tidak ada error di console.

## Jangan
- Jangan memakai framework JS, ikon CDN, Google Fonts.
- Jangan membuat dashboard grafik canggih (di luar scope).
- Jangan menyimpan token/data sensitif di `localStorage`.
