# Arah desain UI (DistriStore)

1. Tujuan: terminal observabilitas untuk penguji. Bukan landing page. Satu elemen utama per modul.
2. Palet (5 + status): latar `#11151a`, permukaan `#1a2028`, garis `#34414f`, teks `#d7dee6`, teks redup `#9aa7b4`, aksen amber `#f0b24b`. Status: ok `#5fd08a`, warn `#e5c07b`, err `#ff7b72`. Warna keluarga event (rpc biru, dht ungu, job cyan) hanya di monitor, selalu disertai label teks.
3. Font: tumpukan monospace sistem (`ui-monospace, Cascadia Mono, Consolas, Menlo`). Tanpa web font. Tiga ukuran saja: 13px, 15px, 18px.
4. Spasi: 4/8/12/16/24 px. Satu radius (4px). Tanpa bayangan, gradient, glassmorphism, emoji.
5. Komponen: satu gaya tombol (utama = isi amber, lainnya = garis). Status = teks + bentuk garis (cache-hit garis solid, network-lookup garis putus), bukan hanya warna.
6. Keadaan: kosong, memuat, dan error dirancang eksplisit. 503 menampilkan panel error jelas dan semua fetch punya timeout.
7. Aksesibilitas: fokus terlihat, label terhubung ke input, kontras >= 4.5:1, semua kontrol bisa dengan keyboard, target >= 24px.
8. Responsif: satu kolom di 360px, dua kolom (berkas | monitor) mulai 960px.
