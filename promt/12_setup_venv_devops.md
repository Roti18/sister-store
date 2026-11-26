# 12 — SETUP `.venv`, DEPENDENCY, LAUNCHER & OPERASI

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**DevOps / Build Engineer.** **KERJAKAN PROMPT INI PERTAMA** — sebelum menulis kode aplikasi apa pun. Hasilnya: lingkungan `.venv` yang benar, struktur repo, dan skrip untuk menjalankan seluruh cluster dengan satu perintah. Jadwal: Minggu 1.

## Permintaan utama pemilik proyek
> "Semua install di `.venv`, jangan langsung install (global)."

Karena itu seluruh bagian ini menegakkan aturan §2 `00_global_contract.md`.

## Langkah 1 — Pemeriksaan awal (tanpa mengubah apa pun)
- `python --version` ≥ 3.11 (jika kurang → berhenti & laporkan).
- Cari `mpiexec`/`mpirun` (`shutil.which`). Jika tidak ada → **jangan install**; catat sebagai "MPI sistem belum ada" dan tampilkan perintah untuk pemilik: Ubuntu/Debian `sudo apt install openmpi-bin libopenmpi-dev`; macOS `brew install open-mpi`; Windows: unduh & install **MS-MPI** (runtime + SDK). Lanjutkan semua pekerjaan non-MPI.
- Pastikan folder proyek memakai nama root `distristore/` dan buat struktur dari §3 kontrak (folder kosong + `__init__.py`).

## Langkah 2 — Buat `.venv` dan pasang dependency (hanya di venv)
```
# Linux/macOS
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
PIP_REQUIRE_VIRTUALENV=1 .venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt

# Windows (PowerShell)
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
$env:PIP_REQUIRE_VIRTUALENV="1"; .venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
```
Aktivasi opsional (`source .venv/bin/activate` / `.venv\Scripts\Activate.ps1`), tetapi **semua script otomatis memakai `sys.executable`** sehingga tidak bergantung pada aktivasi.

**`requirements.txt`** (runtime): `Flask>=3.0,<4`, `mpi4py>=3.1`.
**`requirements-dev.txt`**: `pytest>=8`, `pytest-timeout`, `pytest-cov`, `requests`.
Setelah instalasi sukses, jalankan `pip freeze` **di venv** dan tulis versi yang terpasang ke `requirements.lock.txt` (referensi reproduksi). Jika `mpi4py` gagal build karena MPI sistem tidak ada → tandai & lanjut (instalasi bagian lain tidak boleh gagal total): install `requirements.txt` per baris dengan penanganan error, laporkan paket yang gagal.

## Langkah 3 — `scripts/setup_env.py` (satu perintah setup, idempoten)
Dijalankan dengan **interpreter sistem sekali saja** (satu-satunya skrip yang boleh jalan di luar venv, karena tugasnya membuat venv):
`python scripts/setup_env.py [--no-dev] [--recreate]`
1. Jika `.venv` belum ada → `venv.create(".venv", with_pip=True)`.
2. Tentukan `venv_python` (`.venv/bin/python` atau `.venv\Scripts\python.exe`).
3. Jalankan `venv_python -m pip install ...` dengan env `PIP_REQUIRE_VIRTUALENV=1` (**tidak pernah** `sys.executable` milik sistem untuk pip).
4. Verifikasi: `venv_python -c "import sys,flask; assert sys.prefix!=sys.base_prefix"`; coba `import mpi4py` (jika gagal → peringatan, bukan error fatal).
5. Cetak ringkasan: lokasi venv, versi paket, status MPI, dan perintah "langkah berikutnya".
Skrip lain tidak boleh melakukan instalasi apa pun.

## Langkah 4 — `distristore/common/venv_guard.py`
```python
def ensure_venv() -> None:
    """Keluar (exit code 2) bila interpreter bukan dari virtualenv."""
    if sys.prefix == sys.base_prefix:
        sys.stderr.write("[DistriStore] Dijalankan di luar .venv. Jalankan: python scripts/setup_env.py, "
                         "lalu pakai .venv/bin/python (Windows: .venv\\Scripts\\python.exe).\n")
        sys.exit(2)
```
Dipanggil sebagai pernyataan pertama di: `storage/__main__.py`, `master/__main__.py`, `mpi/__main__.py`, dan semua `scripts/*.py` **kecuali** `setup_env.py`. **Tidak ada variabel env untuk mem-bypass.** Test: menjalankan modul dengan interpreter sistem → exit code 2.

## Langkah 5 — `scripts/launch_cluster.py`
`python scripts/launch_cluster.py start [--nodes 4] [--no-mpi] [--id-mode hash|even]`
`... stop` · `... status` · `... restart-node --index i`
- Urutan start: node 0 → tunggu `PING` → node 1..N-1 dengan `--join 127.0.0.1:8001` (jeda 0.3 s) → tunggu ring stabil (setiap node `GET_SUCCESSOR_LIST`, rantai successor melingkari N node, timeout 30 s) → MPI (`[mpiexec, "-n", str(1+workers), sys.executable, "-m", "distristore.mpi"]`; tambahkan `--oversubscribe` bila OpenMPI & core < proses; lewati dengan peringatan jika `mpiexec` tak ada) → Master.
- Semua child dijalankan dengan `sys.executable` (venv). stdout/stderr → `logs/<nama>.log`. PID disimpan di `data/cluster.pids` (JSON: nama, pid, port, perintah).
- `stop`: SIGTERM semua (Windows: `terminate()`), tunggu 5 s, lalu kill sisa. `status`: tabel nama/pid/port/hidup + hasil `PING`.
- Cetak URL akhir: `http://127.0.0.1:8080/`.
- `scripts/kill_node.py --index i [--signal KILL]`: baca PID file, hentikan satu node tanpa menyentuh yang lain (dipakai uji fault & demo ke dosen).

## Langkah 6 — File repo
- `.gitignore`: `.venv/`, `__pycache__/`, `*.pyc`, `data/`, `logs/`, `reports/*.json`, `.pytest_cache/`, `.coverage`, `.env`.
- `.env.example`: semua variabel `DS_*` dari §4 kontrak beserta komentar (tidak ada rahasia).
- `README.md`: bagian Quickstart (setup venv → `launch_cluster start` → buka browser → `pytest`), bagian "Demo kill node", bagian troubleshooting (MPI tidak ada, port bentrok, bukan di venv).
- `pyproject.toml`: metadata + konfigurasi pytest (lihat prompt 11).

## Acceptance Criteria
1. Pada mesin bersih: `python scripts/setup_env.py` → `.venv` terbentuk; `.venv/bin/python -c "import flask"` sukses; `python -c "import flask"` dengan Python sistem **tetap gagal** (bukti tidak ada instalasi global). Cek `pip list` sistem tidak berubah.
2. `python -m distristore.storage --index 0` dengan **Python sistem** → exit code 2 + pesan jelas.
3. `.venv/bin/python scripts/launch_cluster.py start --nodes 4` → UI terbuka di `:8080`, `status` menunjukkan semua proses hidup; `stop` mematikan semuanya (tidak ada proses yatim; port bebas).
4. `kill_node.py --index 2` mematikan hanya node 2; `restart-node --index 2` mengembalikannya ke ring.
5. Tidak ada perintah `pip install` yang berjalan di luar `.venv` di seluruh repo (grep `pip install` hanya muncul di README/docstring dengan awalan interpreter venv atau `PIP_REQUIRE_VIRTUALENV`).
6. Tanpa MPI sistem: `start --no-mpi` tetap sukses; job batch otomatis `mode: local`.

## Jangan
- Jangan menjalankan `sudo` atau menginstal paket sistem (apt/brew/choco) tanpa persetujuan eksplisit pemilik.
- Jangan `pip install` ke Python sistem, `--user`, atau `--break-system-packages`.
- Jangan membuat Dockerfile/compose (di luar scope).
