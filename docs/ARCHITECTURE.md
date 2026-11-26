# Arsitektur DistriStore (4-tier hibrida)

```mermaid
flowchart TD
  B[Browser / curl] -->|HTTP :8080| M[TIER 1 Master Flask<br/>api -> service, LRU+Lease, NodeRegistry, JobManager, EventBus/SSE]
  M -->|RPC DSRP/TCP| S[TIER 4 Chord Ring<br/>Storage Node :8001..800N<br/>RpcServer + ChordNode + BlobStore]
  M -->|RPC TCP :9000| C[TIER 3 MPI rank 0 Coordinator]
  C -->|MPI Isend/Scatter/Gather| W[rank 1..3 Worker]
  W -->|RPC RETRIEVE_FILE| S
  S <-->|FIND_SUCCESSOR, NOTIFY...| S
```
Tier 2 = pustaka `distristore/rpc` (marshal, wire, dedup, client, server), bukan proses.

| Proses | Perintah | Port |
|---|---|---|
| Storage node ke-i | `python -m distristore.storage --index i [--join host:port]` | 8001+i |
| MPI | `mpiexec -n 4 python -m distristore.mpi` | RPC 9000 |
| Master | `python -m distristore.master` | 8080 |

Urutan start: node 0, node 1..N-1 (join), tunggu ring stabil, MPI, Master (`scripts/launch_cluster.py`).

## 3.1 Upload `POST /api/v1/files` (200 / 400 / 413 / 503)
```mermaid
sequenceDiagram
  Browser->>Master: POST multipart
  Master->>Master: sha256, file_id=sha1(nama), K
  Master->>Master: cache.get(file_id) (miss -> cache.miss)
  Master->>Node: FIND_SUCCESSOR(K, []) (dht.lookup, dht.hop)
  Node-->>Master: {node, hops, path}
  Master->>Owner: STORE_FILE(file_id,K,nama,sha256,payload) seq baru, retry seq sama
  Owner-->>Master: {stored, size}
  Master->>Master: cache.put (lease 30 s), event file.stored
  Master-->>Browser: 200 JSON
```
## 3.2 Download `GET /api/v1/files/{id}` (200 / 400 / 404 / 502 / 503)
```mermaid
sequenceDiagram
  Browser->>Master: GET
  alt cache hit & lease valid
    Master->>Master: source=cache-hit (cache.hit)
  else miss / expired (cache.lease_expired)
    Master->>Node: FIND_SUCCESSOR -> network-lookup
  end
  Master->>Owner: RETRIEVE_FILE(file_id)
  Owner-->>Master: {filename, sha256, payload}
  Master->>Master: verifikasi sha256 (mismatch = 502)
  Master-->>Browser: 200 + header X-*  (file.retrieved)
```
NOT_FOUND dari entri cache -> invalidate lalu lookup ulang satu kali, lalu 404.

## 3.3 Kegagalan node
```mermaid
sequenceDiagram
  Master->>Owner: RETRIEVE_FILE (Owner mati)
  Master->>Owner: retry seq sama (rpc.retry) x DS_RPC_RETRIES
  Master->>Master: rpc.timeout -> registry.mark_down (node.down)
  Master->>Master: cache.invalidate_node (cache.invalidate_node)
  Master-->>Browser: 503 service_unavailable
  Note over Master: health check PING 3 s -> node.up saat pulih
```
## 3.4 Job batch `POST /api/v1/jobs` (202 / 400 / 503)
Master mengumpulkan berkas (`LIST_FILES`). Jika `< DS_MPI_MIN_FILES` atau koordinator tidak merespons PING: thread lokal (`job.local`). Selain itu `JOB_SUBMIT` ke :9000 (`job.dispatched_mpi`); rank 0 `Isend` kontrol, `Scatter` chunk, polling `Irecv` progress, `Gather` hasil; Master memoll `JOB_STATUS` (`job.progress`, `job.done`).

## Konkurensi
- Master: Flask `threaded=True`; thread latar: health check, job poller, sweeper lease (10 s).
- Storage node: `RpcServer` ThreadPool 32 + thread accept; thread Chord: stabilize, fix_fingers, check_predecessor.
- MPI: hanya thread utama rank 0 yang memanggil API MPI; thread RPC hanya menyentuh `queue.Queue`/dict berkunci.
- Tidak ada lock saat I/O jaringan. Urutan lock bila perlu >1: registry, cache, metrics.

## Shutdown & recovery
SIGTERM/SIGINT: stop stabilizer, tutup listener, flush journal, exit 0. SIGKILL: data tetap valid (tulis atomic); restart dengan index sama join ulang dan melayani berkas lama.
