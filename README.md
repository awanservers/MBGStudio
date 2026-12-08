# MBGStudio v0.1.0

Aplikasi Windows ringan untuk membuat **video musik dari 1 gambar**,
pakai ffmpeg. Musiknya yang panjang, gambarnya yang diam — MBGStudio
mengubah gambar itu jadi video bergerak yang panjangnya mengikuti
musik.

## Konsep

1. Pilih **1 gambar** master (misal foto / cover lagu).
2. Gambar itu di-render jadi **video loop 60 detik**: gambar bergerak
   pelan (zoom masuk-keluar / ping-pong) + overlay **debu** beterbangan
   + **spectrum** audio yang bergerak mengikuti musik.
3. Video 60 detik itu **di-duplikat (loop)** sepanjang total durasi
   musik — 10 menit musik = 10x loop, 1 jam = 60x loop.
4. **Musik full di-mux terpisah** (playlist utuh, Acak atau Urut):
   musik TIDAK ikut di-loop, jadi lagu kedua tidak ketimpa 1 menit
   pertama yang diulang-ulang.

Yang di-loop hanya **video (tanpa audio)**; duplikatnya memakai
stream copy (`-c:v copy`) sehingga hampir tanpa waktu render tambahan
dan tanpa penurunan kualitas.

## Angka terukur (tes lokal)

Render loop 1 menit 720p (gambar gradien + spectrum SAJA, libx264
veryfast CRF 23): **49 detik**, file **1,31 MB**, bitrate **174 kbps**.
Duplikat 10x via concat `-c copy`: **0,4 detik**, hasil 10 menit
**13,07 MB** (bitrate sama).
Render loop 60 detik dengan **SEMUA efek** (debu + zoom ping-pong +
spectrum) + mux musik 65 detik, 720p Cepat: **78 detik total** di VM,
hasil 65,07 detik, **2,48 MB**, bitrate **305 kbps** (~137 MB/jam).
Jadi export 1 jam musik ≈ 1,5–2 menit di VM; di laptop i3 gen 11
kemungkinan lebih lambat — belum diukur di hardware user.
Perkiraan ukuran 1 jam: **~78 MB/jam** (spectrum saja, gambar tes)
sampai **~137 MB/jam** (semua efek); foto asli + debu kemungkinan
150-300 MB/jam — tetap jauh lebih kecil dari QuadVid, ~829 MB
untuk 21:33.

## Wizard (5 halaman)

1. **Gambar Master** — pilih 1 gambar + info (resolusi, ukuran).
2. **Musik** — tambah file musik, pilihan **Acak / Urut**, tabel
   playlist + total durasi.
3. **Efek** — overlay (Tanpa / Debu), spectrum on/off, zoom on/off.
4. **Lokasi Simpan** — folder output (default kosong, user pilih
   sendiri), ringkasan (resolusi, kecepatan, total durasi, perkiraan
   ukuran file).
5. **Proses** — progress, persen, kecepatan, log export.

## Export

- Resolusi: **720p (1280x720)** atau **FHD (1920x1080)**, 30fps.
- Kecepatan export:
  - **Cepat (disarankan)** — H.264 (libx264) preset veryfast, CRF 23.
  - **Kecil** — H.265 (libx265) preset veryfast, CRF 24. File lebih
    kecil, render lebih lambat di CPU.
- Audio: AAC 128k, playlist utuh.

## Catatan jujur

- **Spectrum bersifat dekoratif**: spectrum di-render dari 1 menit
  pertama musik, lalu ikut ter-loop tiap menit. Spectrum tidak
  mengikuti musik setelah menit pertama — spectrum akurat full-durasi
  butuh render full (bukan loop), itu mode terpisah nanti.
- **Warm-up 10 detik**: spectrum mulai dari kosong dan butuh ~10 detik
  untuk penuh, jadi render loop dibuat 70 detik lalu 10 detik awalnya
  dibuang (trim) — supaya frame pertama loop sudah penuh dan
  sambungan tiap menit halus (tidak ada lompatan spectrum).
- **Zoom harus ping-pong** (masuk 30 detik, keluar 30 detik) supaya
  akhir loop = awal loop; zoom searah bikin lompatan kelihatan di
  sambungan.
- **Daun jatuh ditunda ke v0.1.1** (butuh aset/animasi daun); v0.1.0
  hanya overlay Tanpa / Debu.

## Menjalankan

```bash
pip install -r requirements.txt
python main.py
```

Butuh ffmpeg + ffprobe di PATH (di Windows ikut dibundel di exe).

## Tes

```bash
pip install pytest Pillow
python -m pytest tests/ -v -m "not ffmpeg"   # logika + smoke test GUI
python -m pytest tests/ -v -m ffmpeg          # end-to-end (butuh ffmpeg)
```

Tes end-to-end memakai loop pendek (5 detik, warm-up 2 detik) supaya
cepat — bukan render 60 detik penuh.

## Build Windows (GitHub Actions)

Repo GitHub: `awanservers/MBGStudio`
(https://github.com/awanservers/MBGStudio).

Push tag `v0.1.0` → workflow build exe `MBGStudio-v0.1.0.exe`
(PyInstaller --onefile --windowed, ffmpeg dibundel).

## Changelog singkat

- **v0.1.0** — Rilis pertama: wizard 5 halaman (gambar, musik
  Acak/Urut, efek, lokasi simpan, proses), render loop 60 detik
  (zoom ping-pong + debu + spectrum dekoratif dengan warm-up 10
  detik), duplikat loop via stream copy, musik full di-mux terpisah,
  preset Cepat H.264 / Kecil H.265, progress live (persen naik
  bertahap selama render), tombol Batalkan Export + konfirmasi tutup
  saat export berjalan (pola dari QuadVid v0.1.3/v0.1.4 — ffmpeg
  tidak jadi proses yatim saat app ditutup).
