# Model data (tanpa SQL)

| Penyimpanan | Lokasi | Medium | Persisten |
|---|---|---|---|
| Blob Store | tiap storage node | file system | ya |
| Dedup Journal | tiap storage node | JSONL + dict | ya (replay saat start) |
| LRU Cache + Lease | Master | OrderedDict | tidak |
| Job table, Event buffer, Metrics | Master / koordinator | memori | tidak |

```
data/node_<port>/
├── blobs/<file_id>.bin      isi berkas mentah
├── meta/<file_id>.json      metadata (commit marker, ditulis terakhir)
├── dedup/journal.jsonl      {"c","s","m","st","b","t"} per entri DONE
└── tmp/                     area tulis sementara (dibersihkan saat start)
```

`file_id = sha1(nama NFC)` selalu jadi nama file di disk. Nama dari klien tidak pernah dipakai sebagai path.

`meta/<file_id>.json`: `file_id, key, filename, size, sha256, stored_at, client_id, seq, schema_version`.

Urutan tulis: tmp -> fsync -> `os.replace` blob, lalu meta. Blob tanpa meta (sisa crash) dihapus saat `recover()`.

`CacheEntry(file_id, key, node_id, host, port, lease_expiry, size, filename)`; `Job(job_id, type, mode, status, total, done, result, error, created_at, finished_at)`.
