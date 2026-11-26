# Keputusan desain

Dari `00_global_contract.md` §10:
1. Gateway + Master = satu proses Flask (`api.py` tipis, logika di `service.py`).
2. Tanpa DB pusat untuk indeks: metadata di sidecar JSON node, UI mengagregasi `LIST_FILES`.
3. "Stream heksadesimal" = format biner little-endian + hex dump di log DEBUG.
4. Uji "5 panggilan identik" diterapkan pada `STORE_FILE`.
5. Koordinator MPI = rank 0 (RPC :9000); Flask bukan rank MPI.
6. Topologi uji 16 node memakai ID merata (`DS_NODE_ID_MODE=even`).
7. Data handoff saat join tidak diimplementasikan.
8. Lease absolut: TTL dari `put`, hit tidak memperpanjang.

Tambahan implementasi:
- Windows: `SO_REUSEADDR` tidak dipakai di RpcServer (di Windows mengizinkan bind ganda, port bentrok tak terdeteksi).
- Chord `join` memakai `FIND_SUCCESSOR(id+1)`, agar node yang restart dengan id lama tidak dijawab dirinya sendiri.
- Panggilan RPC internal Chord memakai `retries=0` (jalur gagal cepat); retry hanya di panggilan Master.
- `rpc.call` tidak dicatat untuk `PING` (health check berisik); `rpc.duplicate_filtered` dicatat saat respons berflag REPLAYED.
- Upload dibatasi dua lapis: `MAX_CONTENT_LENGTH` (batas kasar) dan cek panjang aktual di `service` (batas tepat 10 MiB, 413).
- Event SSE dikirim dengan `event: <type>` dan `id: <seq>`; UI mendaftar listener per tipe dan men-dedup lewat `seq`.
- Skrip `collect_evidence.py` menandai tes yang di-skip sebagai "TIDAK TERUJI", bukan lulus.
