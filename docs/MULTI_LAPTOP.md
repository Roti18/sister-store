# Menjalankan DistriStore di banyak laptop

Contoh: 1 laptop Master + 3 laptop Storage Node, satu jaringan (hotspot HP paling aman; Wi-Fi kampus sering memblokir antar-klien).

| Laptop | IP contoh | Menjalankan |
|---|---|---|
| A (Master) | 192.168.1.10 | Web UI :8080, (opsional) MPI |
| B (Node 1) | 192.168.1.11 | Storage Node :8001 |
| C (Node 2) | 192.168.1.12 | Storage Node :8001 |
| D (Node 3) | 192.168.1.13 | Storage Node :8001 |

## 0. Persiapan di tiap laptop
1. Salin folder project, lalu `python scripts/setup_env.py` (membuat `.venv`).
2. Cek IP: `ipconfig` (cari IPv4 Wi-Fi).
3. Buka firewall (PowerShell **Administrator**):
   `New-NetFirewallRule -DisplayName DistriStore -Direction Inbound -Protocol TCP -LocalPort 8001,8080,9000 -Action Allow`
4. Tes koneksi dari laptop lain: `Test-NetConnection 192.168.1.11 -Port 8001` (setelah node jalan).

## 1. Variabel penting
| Variabel | Arti |
|---|---|
| `DS_HOST` | Alamat yang **diiklankan** ke node/klien lain = IP LAN laptop ini |
| `DS_BIND_HOST` | Alamat listen. Kosong = sama dengan `DS_HOST`. Isi `0.0.0.0` bila ingin menerima dari semua antarmuka |
| `DS_NODES` | (hanya Master) daftar node: `ip:port,ip:port,...` |
| `DS_NODE_BASE_PORT` | Port node (default 8001) |

## 2. Urutan menyalakan (PowerShell, dari folder project)
**Laptop B (node pertama, bootstrap):**
```powershell
$env:DS_HOST="192.168.1.11"
.venv\Scripts\python.exe -m distristore.storage --index 0 --node-count 3
```
**Laptop C dan D (bergabung ke B):**
```powershell
$env:DS_HOST="192.168.1.12"   # D: 192.168.1.13
.venv\Scripts\python.exe -m distristore.storage --index 0 --node-count 3 --join 192.168.1.11:8001
```
**Laptop A (Master):**
```powershell
$env:DS_HOST="192.168.1.10"
$env:DS_NODES="192.168.1.11:8001,192.168.1.12:8001,192.168.1.13:8001"
.venv\Scripts\python.exe -m distristore.master
```
Buka `http://192.168.1.10:8080/` (atau `http://127.0.0.1:8080/` di laptop A). Tunggu chip node hijau (cincin stabil sekitar 5 detik).

> `--index 0` di tiap laptop hanya memilih port (8001 + index); karena IP berbeda, port boleh sama. `--node-count` hanya dipakai mode ID `even`.

## 3. Urutan demo
1. Upload beberapa berkas; lihat di panel indeks node pemilik berbeda-beda. Buka folder `data\node_8001\blobs` di laptop pemilik untuk membuktikan berkas benar-benar ada di sana.
2. Download dua kali: `network-lookup` lalu `cache-hit`.
3. Tutup program node (Ctrl+C) atau cabut Wi-Fi satu laptop, download berkas miliknya: retry, timeout, **503**, chip merah, Master tetap hidup; berkas node lain tetap 200.
4. Nyalakan node itu lagi dengan perintah join yang sama.
5. `DELETE /api/v1/files/{id}` dan `GET /api/v1/search?q=...` dari browser/`curl`.

## 4. MPI (opsional, hanya di laptop Master)
Pasang MS-MPI (Windows) lalu di laptop A:
```powershell
$env:DS_HOST="192.168.1.10"; $env:DS_NODES="..."
mpiexec -n 4 .venv\Scripts\python.exe -m distristore.mpi
```
Worker MPI berjalan lokal di laptop A (rank 1-3) dan mengambil berkas dari node lewat RPC. MPI lintas laptop tidak didukung di MVP. Tanpa MPI, job batch otomatis `mode: local`.

## 5. Masalah umum
- **Node tidak terlihat oleh Master**: firewall, IP salah di `DS_NODES`, atau Wi-Fi memblokir antar-klien.
- **Node mengiklankan 127.0.0.1**: lupa `DS_HOST`.
- **Cincin tidak terbentuk**: `--join` harus menunjuk node yang sudah hidup.
- Simulasi tanpa laptop: `tests/integration/test_multihost_loopback.py` memakai 127.0.0.2/3/4 dengan port sama.
