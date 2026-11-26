# Audit UI (web-design-guidelines, aturan bundel Vercel)

Berkas: `distristore/web/templates/index.html`, `static/style.css`, `static/app.js`. Tanggal: 2026-11-26.
Audit statis (belum dijalankan di browser terhadap backend; backend belum ada).

## Temuan yang sudah diperbaiki
- `...` diganti `…` di semua teks status/loading (`app.js`).
- Tidak ada `color-scheme: dark` dan `theme-color`: ditambahkan di `<html>`, CSS, dan `<meta>`.
- Tidak ada `touch-action: manipulation`: ditambahkan untuk button/input/tr.
- Input tanpa `name`; input File ID tanpa placeholder berpola: ditambahkan (placeholder diakhiri `…`).
- Angka tabel tidak rata: `font-variant-numeric: tabular-nums`.
- Heading tanpa `text-wrap: balance`: ditambahkan.
- Daftar event panjang: `content-visibility: auto` pada baris, plus batas 500 baris di DOM.

## Lulus
- Semua `<input>` punya `<label for>` atau label pembungkus; tombol ikon-saja tidak ada; tombol "salin" punya `aria-label`.
- Skip link, heading hierarkis (h1 > h2), `:focus-visible` terlihat, tidak ada `outline: none`.
- Status async memakai `role="status"` / `role="alert"`; monitor memakai `role="log"`.
- Tidak ada `transition: all`; `prefers-reduced-motion` dihormati; zoom tidak dikunci.
- Tidak ada `innerHTML`/`eval`; semua teks server lewat `textContent` (nama `<img src=x onerror=alert(1)>.txt` tampil sebagai teks).
- Tidak ada URL eksternal, font web, atau CDN (dicek dengan grep). Hanya `/static/*` dan `/api/v1/*` (same-origin).
- Status tidak hanya warna: teks (Online/Offline, up/down), bentuk (●/○), badge garis solid vs putus, verdict OK/GAGAL.
- Kondisi kosong, memuat, dan error dirancang; 503 punya panel merah; semua fetch punya timeout (2 s telemetri, 10 s unduh, 30 s upload).

## Diabaikan dengan alasan
- Aturan React/hydration, Title Case Inggris, `Intl.*` untuk jam monitor (format `HH:MM:SS.mmm` diwajibkan spesifikasi 10_frontend), `translate="no"`.
- Sinkronisasi URL/state dan modal konfirmasi: tidak ada aksi destruktif, di luar scope.

## Belum diverifikasi (butuh backend, lihat Acceptance Criteria 10_frontend.md)
Upload/unduh end-to-end, badge Cache Hit setelah unduh kedua, 503 saat node dimatikan, SSE < 1 s, batas 500 baris setelah 2000 event, tampilan 360 px dan 1280 px, console tanpa error.
