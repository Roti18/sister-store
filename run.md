# Cara Menjalankan DistriStore

Semua perintah dijalankan dari folder project, dengan PowerShell. Python hanya dipakai dari `.venv` (dijaga `venv_guard`; kalau salah akan keluar dengan kode 2).

## 1. Persiapan (sekali)
```powershell
python scripts/setup_env.py
```
Membuat `.venv` dan memasang dependensi. Untuk Linux/macOS, ganti `.venv\Scripts\python.exe` dengan `.venv/bin/python`.

## 2. Mode A: satu laptop (paling mudah)
```powershell
.venv\Scripts\python.exe scripts\launch_cluster.py start --nodes 4 --no-mpi
```
Buka http://127.0.0.1:8080/

| Perintah | Fungsi |
|---|---|
| `launch_cluster.py status` | Lihat proses dan ping tiap node |
| `launch_cluster.py stop` | Hentikan semua |
| `kill_node.py --index 2` | Matikan node 2 (demo fault tolerance) |
| `launch_cluster.py restart-node --index 2` | Hidupkan node 2 lagi |
| `load_test.py --duration 15` | Uji beban (beri jeda 1-2 menit antar-run) |
| `reset_data.py --yes` | Hapus semua data |

Semua di atas dijalankan sebagai `.venv\Scripts\python.exe scripts\<nama>.py ...`.

## 3. Mode B: banyak laptop (demo sebenarnya)
Contoh: A = Master (192.168.1.10), B/C/D = Storage Node (192.168.1.11/12/13). Satu jaringan yang sama (hotspot HP paling aman).

**Di tiap laptop, sekali:** salin folder project, jalankan langkah 1, lalu buka firewall (PowerShell Administrator):
```powershell
New-NetFirewallRule -DisplayName DistriStore -Direction Inbound -Protocol TCP -LocalPort 8001,8080,9000 -Action Allow
```
Cek IP dengan `ipconfig` (IPv4 Wi-Fi). IP bisa berubah, cek ulang sebelum demo.

**Urutan menyalakan:**

Laptop B (node pertama):
```powershell
$env:DS_HOST="192.168.1.11"
.venv\Scripts\python.exe -m distristore.storage --index 0 --node-count 3
```
Laptop C dan D (bergabung ke B; ganti IP di `DS_HOST`):
```powershell
$env:DS_HOST="192.168.1.12"
.venv\Scripts\python.exe -m distristore.storage --index 0 --node-count 3 --join 192.168.1.11:8001
```
Laptop A (Master):
```powershell
$env:DS_HOST="192.168.1.10"
$env:DS_NODES="192.168.1.11:8001,192.168.1.12:8001,192.168.1.13:8001"
.venv\Scripts\python.exe -m distristore.master
```
Buka http://192.168.1.10:8080/ dan tunggu semua chip node hijau (sekitar 5 detik).

Tes koneksi bila node tidak terlihat: `Test-NetConnection 192.168.1.11 -Port 8001`.

Detail dan troubleshooting: [`docs/MULTI_LAPTOP.md`](docs/MULTI_LAPTOP.md).

## 4. MPI (opsional)
Pasang MS-MPI (Windows) lebih dulu. Di laptop Master:
```powershell
mpiexec -n 4 .venv\Scripts\python.exe -m distristore.mpi
```
Atau di Mode A hilangkan `--no-mpi` (otomatis dipakai bila `mpiexec` ada). Tanpa MPI, job batch otomatis `mode: local`. Job memakai MPI bila jumlah berkas >= 8.

## 5. Contoh pemakaian API
```powershell
curl.exe -F "file=@laporan.pdf" http://127.0.0.1:8080/api/v1/files          # upload, catat file_id
curl.exe -OJ http://127.0.0.1:8080/api/v1/files/<file_id>                   # download
curl.exe "http://127.0.0.1:8080/api/v1/search?q=laporan"                     # cari
curl.exe -X DELETE http://127.0.0.1:8080/api/v1/files/<file_id>              # hapus
curl.exe -X POST -H "Content-Type: application/json" -d '{\"type\":\"verify_checksum\"}' http://127.0.0.1:8080/api/v1/jobs
curl.exe http://127.0.0.1:8080/api/v1/jobs/<job_id>                          # status job
```

## 6. Tes
```powershell
.venv\Scripts\python.exe -m pytest -m "not slow"     # semua tes (tanpa yang lambat)
.venv\Scripts\python.exe -m pytest -m mpi            # tes MPI (butuh mpiexec)
```

## 7. Urutan demo yang disarankan
1. Nyalakan cluster, tunggu chip node hijau.
2. Upload beberapa berkas, lihat node pemilik yang berbeda di tabel indeks.
3. Download dua kali: `network-lookup`, lalu `cache-hit`.
4. Matikan satu node (Ctrl+C di laptopnya, atau `kill_node.py` di Mode A): download berkas miliknya menghasilkan 503, node lain tetap 200.
5. Nyalakan node itu lagi, berkas bisa diunduh kembali.

## Masalah umum
| Gejala | Penyebab / solusi |
|---|---|
| "Dijalankan di luar .venv" (kode 2) | Pakai `.venv\Scripts\python.exe`, bukan Python sistem |
| Node keluar dengan kode 3 | Port bentrok; ubah `DS_NODE_BASE_PORT` / `DS_GATEWAY_PORT` |
| Node tidak terlihat Master | Firewall, IP salah di `DS_NODES`, atau Wi-Fi memblokir antar-klien |
| Node mengiklankan 127.0.0.1 | Lupa mengisi `DS_HOST` |
| Cincin tidak terbentuk | `--join` harus menunjuk node yang sudah hidup |
| Error 10048 saat load test | Port sementara Windows habis; beri jeda 1-2 menit |
