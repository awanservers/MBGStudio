"""Pembaca progress ffmpeg yang mengalir (MBGStudio — disalin dari QuadVid v0.1.3).

Latar belakang — bug yang diperbaiki di sini (terbukti dari data mentah):
1. `out_time_ms` di ffmpeg 8/9 ternyata berisi MIKRODETIK, bukan
   milidetik: pada video tes 20 detik, blok progress terakhir berisi
   `out_time=00:00:19.933333 out_time_us=19933333 out_time_ms=19933333`
   (ketiganya sama: 19,93 detik). Rumus lama `done_ms / 1000 / total`
   menganggap nilai itu milidetik, jadi persen langsung melonjak ke 99
   dalam ~2 detik — persen yang tampil jadi tidak ada artinya.
   Perbaikan: pakai `out_time_us` (jelas mikrodetik) sebagai sumber
   utama, fallback ke `out_time` (HH:MM:SS.xx, tidak ambigu), lalu
   `out_time_ms` yang diperlakukan sebagai mikrodetik (sesuai data).
2. `for line in proc.stdout:` + stderr PIPE yang tidak dibaca selama
   loop adalah pola klasik macet/buffering di pipe Windows: baris
   -progress bisa tertahan lama sebelum sampai ke GUI, dan pipe stderr
   yang penuh bisa menghentikan ffmpeg. Perbaikan: baca stdout dengan
   `readline()` dalam while loop (Popen bufsize=1), dan kuras stderr
   di thread terpisah.

Modul ini murni stdlib (tanpa Qt) supaya bisa dites tanpa GUI:
tesnya menjalankan ffmpeg beneran dan memastikan persen naik
bertahap SEBELUM proses selesai, bukan loncat 0 -> 100.
"""
from __future__ import annotations

import re
import subprocess
import threading

_OUT_TIME_RE = re.compile(r"^(\d+):(\d+):(\d+(?:\.\d+)?)$")


def parse_out_time_seconds(block: dict) -> float | None:
    """Detik output dari satu blok progress ffmpeg.

    Urutan: out_time_us (mikrodetik, paling jelas) -> out_time
    (HH:MM:SS.xx) -> out_time_ms (diperlakukan sebagai mikrodetik,
    karena di ffmpeg 8/9 nilainya sama persis dengan out_time_us).
    Kembalikan None kalau blok belum punya waktu output (misal
    out_time_us=N/A di awal encode).
    """
    raw_us = block.get("out_time_us")
    if raw_us not in (None, "", "N/A"):
        try:
            return int(raw_us) / 1_000_000
        except ValueError:
            pass
    raw_time = block.get("out_time")
    if raw_time not in (None, "", "N/A"):
        match = _OUT_TIME_RE.match(str(raw_time).strip())
        if match:
            hours, minutes, seconds = match.groups()
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    raw_ms = block.get("out_time_ms")
    if raw_ms not in (None, "", "N/A"):
        try:
            # Terbukti dari data mentah: nilai ini mikrodetik, bukan ms.
            return int(raw_ms) / 1_000_000
        except ValueError:
            pass
    return None


def parse_speed_value(raw: str | None) -> float | None:
    """'1.23x' -> 1.23, 'N/A'/kosong -> None."""
    if raw is None:
        return None
    text = str(raw).strip().rstrip("x")
    if not text or text == "N/A":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def pct_from_seconds(done_seconds: float | None, total_seconds: float) -> int:
    """Persen 0..99 dari detik output vs total durasi hasil."""
    if done_seconds is None or total_seconds is None or total_seconds <= 0:
        return 0
    if done_seconds < 0:
        return 0
    return min(99, int(done_seconds / total_seconds * 100))


# Kata kunci baris error ffmpeg (v0.1.5). Dipakai untuk mencari
# penyebab ASLI kegagalan di stderr, karena baris terakhir stderr
# biasanya hanya ringkasan (misal x265 [info] + "Conversion failed!")
# yang tidak menjelaskan apa-apa — itu yang terjadi di export Sungai
# yang gagal di v0.1.3 (kode 4294967284, penyebabnya tidak kelihatan).
_ERROR_KEYWORDS = (
    "error", "failed", "invalid", "no space", "permission denied",
    "out of memory", "cannot", "unable", "not found", "no such",
    "unsupported", "killed", "device", "initialization",
)


def extract_error_lines(stderr_text: str | None, max_lines: int = 8) -> list[str]:
    """Ambil baris-baris error dari stderr ffmpeg (maks. max_lines).

    Baris progress/stats ("frame= ... time= ... bitrate= ...") dan
    ringkasan x265 [info] dilewati — keduanya bukan penyebab.
    Baris "Conversion failed!" yang generik juga dilewati kalau ada
    baris error yang lebih spesifik; kalau tidak ada baris spesifik
    sama sekali, kembalikan [] (pemanggil memakai fallback tail).
    Hasil di-dedupe dengan urutan tetap dipertahankan.
    """
    if not stderr_text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for raw in stderr_text.splitlines():
        line = raw.strip()
        if not line or line in seen:
            continue
        low = line.lower()
        # Bukan baris error: progress stats dan ringkasan encoder.
        if "time=" in low and "bitrate=" in low:
            continue
        if "[info]" in low:
            continue
        if low.startswith("conversion failed"):
            continue
        if not any(word in low for word in _ERROR_KEYWORDS):
            continue
        seen.add(line)
        found.append(line)
        if len(found) >= max_lines:
            break
    return found


def format_ffmpeg_error(returncode: int | None, stderr_text: str | None) -> str:
    """Pesan gagal yang informatif untuk dialog + log.

    Format: "ffmpeg gagal (kode X):" lalu baris-baris error yang
    ditemukan (paling informatif di atas). Kalau tidak ada baris
    error yang spesifik, fallback ke 500 karakter terakhir stderr
    (perilaku lama) supaya dialog tidak kosong.
    """
    lines = extract_error_lines(stderr_text)
    if lines:
        detail = "\n".join(lines)
    else:
        tail = (stderr_text or "").strip()[-500:]
        detail = tail if tail else "(tidak ada pesan error dari ffmpeg)"
    return f"ffmpeg gagal (kode {returncode}):\n{detail}"[:1500]


def run_ffmpeg_with_progress(
    cmd: list[str],
    total_seconds: float,
    on_progress=None,
    on_speed=None,
    no_window_kwargs: dict | None = None,
    on_proc=None,
) -> tuple[int, str]:
    """Jalankan ffmpeg, baca -progress line-by-line sampai selesai.

    - stdout dibaca dengan readline() (bufsize=1) supaya tiap blok
      progress langsung diproses saat ffmpeg mengeluarkannya.
    - stderr dikuras di thread terpisah supaya pipenya tidak penuh
      dan ffmpeg tidak macet; 4000 karakter terakhir disimpan untuk
      pesan error.
    - on_progress(pct, done_seconds) dipanggil tiap kali persen
      berubah; on_speed(value) tiap kali ada nilai speed numerik.
    - on_proc(proc) dipanggil tepat setelah Popen, supaya pemanggil
      (ExportWorker.stop) bisa terminate prosesnya dari luar.
    - Return (returncode, stderr_lengkap). v0.1.5: stderr LENGKAP
      (bukan cuma 4000 karakter terakhir) supaya penyebab gagal
      bisa dicari (extract_error_lines) dan disimpan ke file log.
      Ukurannya aman: dengan -nostats, stderr hanya berisi info
      awal + peringatan + ringkasan akhir, bukan stats tiap detik.
    """
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        **(no_window_kwargs or {}),
    )
    if on_proc is not None:
        on_proc(proc)
    stderr_lines: list[str] = []

    def _drain_stderr():
        try:
            assert proc.stderr is not None
            for line in proc.stderr:
                stderr_lines.append(line)
        except Exception:
            pass

    drain_thread = threading.Thread(target=_drain_stderr, daemon=True)
    drain_thread.start()
    last_pct = -1
    try:
        assert proc.stdout is not None
        block: dict[str, str] = {}
        while True:
            line = proc.stdout.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                block[key.strip()] = value.strip()
            if line.startswith("progress="):
                done = parse_out_time_seconds(block)
                if done is not None:
                    pct = pct_from_seconds(done, total_seconds)
                    if pct != last_pct:
                        last_pct = pct
                        if on_progress is not None:
                            on_progress(pct, done)
                speed = parse_speed_value(block.get("speed"))
                if speed is not None and on_speed is not None:
                    on_speed(speed)
                block = {}
        # Blok terakhir tanpa baris progress= (misal EOF mendadak):
        # tetap proses kalau ada waktu output di dalamnya.
        if block:
            done = parse_out_time_seconds(block)
            if done is not None:
                pct = pct_from_seconds(done, total_seconds)
                if pct != last_pct and on_progress is not None:
                    on_progress(pct, done)
        proc.wait()
    finally:
        drain_thread.join(timeout=5)
    # v0.1.5: kembalikan stderr LENGKAP untuk diagnosis (lihat docstring).
    return proc.returncode, "".join(stderr_lines)
