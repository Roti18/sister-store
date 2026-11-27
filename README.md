# DistriStore

Purwarupa Distributed File Storage (Sistem Terdistribusi, Semester 5): RPC buatan sendiri di atas TCP, Chord DHT, MPI, LRU Cache + Lease.
Spesifikasi lengkap ada di `promt/` (mulai dari `00_global_contract.md`).

## Ringkasan dan kinerja
Naskah presentasi lengkap (komponen, alur, angka kinerja nyata, demo kill node, batasan): [`docs/PRESENTASI.md`](docs/PRESENTASI.md).
Hasil tes terakhir: 129 lulus, 2 di-skip (MPI, `mpiexec` tidak ada), 0 gagal. Cache hit p99 sekitar 0,15 ms; sekitar 315 - 366 req/s pada load test lokal.

## Quickstart
Semua instalasi Python hanya di `.venv` (dijaga `venv_guard`).

```powershell
python scripts/setup_env.py                                        # buat .venv + install (sekali)
.venv\Scripts\python.exe scripts/launch_cluster.py start --nodes 4  # tambah --no-mpi bila tanpa MPI
# buka http://127.0.0.1:8080/
.venv\Scripts\python.exe -m pytest                                  # semua tes (tanpa slow: -m "not slow")
.venv\Scripts\python.exe scripts/launch_cluster.py stop
```
Linux/macOS: ganti `.venv\Scripts\python.exe` dengan `.venv/bin/python`.

## Banyak laptop
Panduan lengkap: [`docs/MULTI_LAPTOP.md`](docs/MULTI_LAPTOP.md). Satu node per laptop dengan `DS_HOST` (IP LAN) + `--join`; Master memakai `DS_NODES`.

## REST API
`POST/GET/DELETE /api/v1/files[/{id}]` (GET mendukung ETag/`If-None-Match`), `GET /api/v1/files`, `GET /api/v1/search?q=`, `POST/GET/DELETE /api/v1/jobs[/{id}]` (GET mendukung `If-Modified-Since`), `/telemetry`, `/metrics`, `/events` (SSE).

## Demo kill node
```
.venv\Scripts\python.exe scripts/kill_node.py --index 2
```
Unduh berkas milik node 2: UI menampilkan panel 503 (<= ~8 s), chip node berubah merah, monitor menampilkan `rpc.retry`, `rpc.timeout`, `node.down`, `cache.invalidate_node`. Pulihkan: `launch_cluster.py restart-node --index 2`.

## Skrip
`launch_cluster.py` (start|stop|status|restart-node), `kill_node.py`, `reset_data.py --yes`, `load_test.py`, `check_no_http.py`, `collect_evidence.py` (menulis `reports/evidence.md`).

## Troubleshooting
- **MPI tidak ada:** install MS-MPI (Windows) / `sudo apt install openmpi-bin libopenmpi-dev` (Ubuntu) / `brew install open-mpi` (macOS). Tanpa MPI, job batch otomatis `mode: local`.
- **Port bentrok:** node keluar dengan kode 3; ubah `DS_NODE_BASE_PORT` / `DS_GATEWAY_PORT` (lihat `.env.example`).
- **"Dijalankan di luar .venv" (kode 2):** pakai interpreter `.venv`, bukan Python sistem.

## Skill agent (project-level)
Lihat `docs/SKILLS.md`, `docs/UI_DIRECTION.md`, `docs/UI_AUDIT.md`.
