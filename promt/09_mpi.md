# 09 — MPI CLUSTER: Koordinator, Worker, Job Batch Asinkron

> **Aturan wajib semua prompt:**
> 1. Semua dependency Python dipasang **HANYA di `.venv`** proyek (lihat §2 `00_global_contract.md`). Jangan pernah `pip install` global / `--user` / `sudo pip`.
> 2. Patuhi nilai & nama di `00_global_contract.md` (port, konstanta, modul, kode error). Jika konflik, file itu menang.
> 3. Komunikasi internal antar-node **tidak boleh HTTP**.
> 4. Jangan menambah fitur di luar scope (auth, replikasi, enkripsi, dashboard fancy).

---

## Peran
**Parallel Computing Engineer.** Implementasikan Tier 3 dengan **mpi4py**. Memenuhi **FR-04** dan mitigasi **RSK-03**. Jadwal: Minggu 5-6.

## Prasyarat & catatan instalasi
- `mpi4py` dipasang **di dalam `.venv`** lewat `requirements.txt` (`python -m pip` milik venv). Pembangunan `mpi4py` butuh **library MPI sistem**; itu satu-satunya hal di luar venv → **deteksi dan laporkan, jangan install diam-diam** (lihat §2 butir 7 kontrak).
- Jalankan lewat `mpiexec` dengan interpreter venv: `mpiexec -n 4 <sys.executable> -m distristore.mpi`. Di OpenMPI mesin dengan core sedikit tambahkan `--oversubscribe` (deteksi OpenMPI via `mpiexec --version`).
- Prompt 04 (RPC) harus selesai (koordinator memakai `RpcServer`, worker memakai `RpcClient`).

## Desain (keputusan arsitektur — ikuti)

```
Master (Flask, BUKAN rank MPI) ──RPC JOB_SUBMIT/JOB_STATUS (TCP :9000)──▶ rank 0 Coordinator
                                                                              │ Isend (control, tag=JOB)
                                       Scatter(chunks) ───────────────────────┼──▶ rank 1..W Worker
                                       Irecv(progress, tag=PROGRESS) ◀────────┘     (RPC RETRIEVE_FILE ke storage node,
                                       Gather(results)  ◀──────────────────────        hitung SHA-256, bandingkan)
```
Alasan: Flask tidak ikut komunikator MPI → Master tidak pernah terblokir oleh MPI (FR-04). Rank 0 yang menjadi jembatan RPC↔MPI.

### Job type
| type | Kerja per berkas di worker | Hasil agregat |
|---|---|---|
| `verify_checksum` | `RETRIEVE_FILE` ke node pemilik via `RpcClient`, hitung SHA-256 payload, bandingkan dengan `sha256` metadata | `{checked, ok, mismatched:[file_id…], unreachable:[file_id…]}` |
| `size_index` | ambil `size` dari entri (tanpa unduh) lalu jumlahkan per node | `{total_files, total_bytes, per_node:{node_id:{files,bytes}}}` |

Input `JOB_SUBMIT`: `[job_id, job_type, files]`, tiap `files[i] = {file_id, filename, size, sha256, node_id, host, port}` (Master menyusunnya dari `LIST_FILES`).

## Modul

### `mpi/tasks.py` (murni, tanpa MPI — dipakai MPI **dan** eksekusi lokal)
`process_chunk(job_type, entries, rpc_client, progress_cb=None) -> dict` + `merge_results(job_type, list[dict]) -> dict`. Karena murni, eksekusi lokal (`mode: local`) memakai kode yang sama persis.

### `mpi/coordinator.py` — rank 0
- `MPI.Init` dengan thread level default mpi4py; **hanya satu thread (job executor) yang boleh memanggil API MPI.** Thread RPC hanya menyentuh `queue.Queue` & dict job (dengan lock).
- Start `RpcServer` pada `DS_COORD_PORT` (handler `JOB_SUBMIT` [at_most_once], `JOB_STATUS`, `PING`).
- Job executor (FIFO, satu job pada satu waktu — koleksi MPI harus dipanggil urut oleh semua rank):
  1. Bagi `files` menjadi `W` chunk ukuran seimbang (round-robin atau blok). `chunks = [[]] + chunk_1..chunk_W` (rank 0 **tidak** ikut bekerja agar tetap responsif).
  2. **`Isend`** pesan kontrol `("JOB", job_id, job_type)` ke tiap worker (`tag=TAG_JOB`), tunggu `Waitall` pada request tsb.
  3. `comm.scatter(chunks, root=0)` mendistribusikan chunk.
  4. Selama worker bekerja: `Irecv` dari `MPI.ANY_SOURCE` (`tag=TAG_PROGRESS`) di-poll dengan `Request.Test()` + `sleep(0.05)` — **tidak ada panggilan blocking panjang**; update `done/total` pada job.
  5. `comm.gather(local_result=None, root=0)` ambil hasil tiap worker → `merge_results` → job `done`.
  6. Eksepsi → job `failed` dengan `error`; executor tetap hidup untuk job berikut.
- Shutdown (SIGTERM / saat Master mengirim `STOP`): `Isend(("STOP",))` ke semua worker, tutup RPC server, `MPI.Finalize`.
- **Logging (bukti FR-04):** setiap pemanggilan MPI dicatat INFO, mis. `MPI Isend -> rank 2 tag=JOB job=ab12`, `MPI Irecv <- ANY tag=PROGRESS`, `MPI Scatter root=0 chunks=[34,33,33]`, `MPI Gather root=0`.

### `mpi/worker.py` — rank ≥ 1
Loop: `Irecv(tag=TAG_JOB)` → `req.wait()`; `STOP` → keluar; `JOB` → `chunk = comm.scatter(None, root=0)` → `tasks.process_chunk(...)` dengan `progress_cb` yang melakukan `comm.isend((done,total), dest=0, tag=TAG_PROGRESS)` tiap ~10 berkas atau 0.5 s → `comm.gather(result, root=0)`. Worker **tanpa DB, tanpa HTTP, tanpa Flask**; punya `RpcClient` sendiri.

### `mpi/__main__.py`
`ensure_venv()` → `rank = MPI.COMM_WORLD.Get_rank()` → rank 0 → `coordinator.run()`, lainnya → `worker.run()`. Jika `size < 2` → keluar dengan pesan jelas.

### `master/jobs.py` — `JobManager` (sisi Master)
- `submit(type) -> Job`: kumpulkan berkas (`FileService.list_files`); **jika** `len(files) < DS_MPI_MIN_FILES` **atau** koordinator tidak merespons `PING` (0.5 s) → **mode `local`**: jalankan `tasks.process_chunk` di thread daemon (emit `job.local`; RSK-03). Selain itu → `mode mpi`: `JOB_SUBMIT` via `coordinator_client.py` (emit `job.dispatched_mpi`).
- Thread poller memanggil `JOB_STATUS` tiap 0.5 s untuk job mpi yang belum selesai, menyalin `status/progress/result` ke Job table dan emit `job.progress`/`job.done`/`job.failed`.
- `POST /jobs` harus kembali **< 100 ms** (tidak menunggu job).

## Acceptance Criteria → test (marker `mpi`; `skip` dengan alasan jelas bila `mpiexec`/`mpi4py` tidak ada)
1. `tasks.process_chunk` murni: berkas utuh → `ok`; sha256 sengaja salah → `mismatched`; node mati → `unreachable`.
2. `merge_results` benar untuk 1, 3, dan 0 chunk kosong.
3. **Fungsional MPI:** cluster `-n 4`, 30 berkas → `verify_checksum` selesai, `checked == 30`, hasil sama dengan eksekusi lokal untuk data yang sama.
4. **Non-blocking (FR-04):** jalankan job dengan beban buatan (worker `delay_ms` per berkas lewat env uji `DS_TEST_WORKER_DELAY_MS`) → selama job `running`, 20 request `GET /api/v1/files` & `GET /telemetry` tetap **200 dan < 300 ms** masing-masing.
5. `POST /jobs` mengembalikan 202 < 100 ms dengan `mode:"mpi"` (≥ 8 berkas) dan `mode:"local"` (< 8 berkas) — **RSK-03**.
6. Log koordinator memuat `Isend`, `Irecv`, `Scatter`, `Gather` (test grep pada `logs/mpi_rank0.log`); test statis memastikan source `mpi/` memanggil `isend/Isend`, `irecv/Irecv`, `scatter`, `gather`.
7. Koordinator dimatikan → `POST /jobs` otomatis `mode:"local"` dan sukses (degradasi anggun).
8. Dua job berurutan cepat → keduanya selesai berurutan tanpa deadlock.

## Jangan
- Jangan menjadikan proses Flask sebagai rank MPI (`MPI_Comm_spawn` dari Flask dilarang).
- Jangan memanggil MPI dari lebih dari satu thread.
- Jangan memakai `multiprocessing`/`concurrent.futures.ProcessPool` sebagai pengganti MPI.
- Jangan bind port 9001+ manual.
- Jangan menginstal Open MPI/MS-MPI otomatis (laporkan saja).
