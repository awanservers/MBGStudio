"""Tes pembaca progress ffmpeg untuk MBGStudio.

Adaptasi dari QuadVid v0.1.3 (pola yang sama dipakai ulang):
- `out_time_ms` di ffmpeg 8/9 ternyata berisi MIKRODETIK (nilainya sama
  persis dengan `out_time_us`), jadi rumus lama salah 1000x dan persen
  langsung melonjak ke 99. Perbaikan: pakai `out_time_us` dulu,
  fallback `out_time` (HH:MM:SS.xx), lalu `out_time_ms` yang
  diperlakukan sebagai mikrodetik.
- `for line in proc.stdout:` + stderr PIPE yang tidak dibaca = pola
  klasik macet/buffering di pipe Windows. Perbaikan: `readline()`
  (bufsize=1) + kuras stderr di thread terpisah.

Tes live (marker ffmpeg) me-render loop pendek beneran lewat helper
yang sama dengan GUI dan memastikan persen naik bertahap SEBELUM
proses selesai — bukan loncat 0 -> 100.
"""
import shutil
import subprocess
import time

import pytest

from app.ffmpeg_utils import find_ffmpeg
from app.mbg import build_loop_command, build_spectrum_audio
from app.progress import (
    extract_error_lines,
    format_ffmpeg_error,
    parse_out_time_seconds,
    parse_speed_value,
    pct_from_seconds,
    run_ffmpeg_with_progress,
)


def test_parse_out_time_seconds():
    # out_time_us: mikrodetik, sumber utama.
    assert parse_out_time_seconds({"out_time_us": "5000000"}) == pytest.approx(5.0)
    assert parse_out_time_seconds({"out_time_us": "33333"}) == pytest.approx(0.033333)
    # out_time HH:MM:SS.xx, tidak ambigu.
    assert parse_out_time_seconds({"out_time": "00:01:30.50"}) == pytest.approx(90.5)
    assert parse_out_time_seconds({"out_time": "01:00:00.00"}) == pytest.approx(3600.0)
    # out_time_ms di ffmpeg 8/9 berisi MIKRODETIK (terbukti data mentah
    # QuadVid: nilainya sama persis dengan out_time_us), jadi 5000000
    # -> 5 detik, BUKAN 5000 detik seperti rumus lama.
    assert parse_out_time_seconds({"out_time_ms": "5000000"}) == pytest.approx(5.0)
    assert parse_out_time_seconds({"out_time_ms": "19933333"}) == pytest.approx(19.933333)
    # Blok awal encode: belum ada waktu output.
    assert parse_out_time_seconds({"out_time_us": "N/A", "out_time_ms": "N/A"}) is None
    assert parse_out_time_seconds({}) is None


def test_pct_from_seconds():
    assert pct_from_seconds(5.0, 20.0) == 25
    assert pct_from_seconds(0.0, 20.0) == 0
    assert pct_from_seconds(10.0, 20.0) == 50
    # Dibatasi 99 selama export (100 hanya saat selesai).
    assert pct_from_seconds(20.0, 20.0) == 99
    assert pct_from_seconds(25.0, 20.0) == 99
    assert pct_from_seconds(None, 20.0) == 0
    assert pct_from_seconds(5.0, 0) == 0


def test_parse_speed_value():
    assert parse_speed_value("1.23x") == pytest.approx(1.23)
    assert parse_speed_value("0.42x") == pytest.approx(0.42)
    assert parse_speed_value("N/A") is None
    assert parse_speed_value(None) is None


_STDERR_STATS = """frame=  100 fps= 15 time=00:00:03.20 bitrate= 500.0kbits/s speed=0.5x
x265 [info]: frame I: 9, Avg QP:23.67 kb/s: 37619.65
Conversion failed!
"""


def test_extract_error_lines_lewati_ringkasan():
    """Baris stats + ringkasan [info] + 'Conversion failed!' generik
    BUKAN penyebab — kalau stderr hanya berisi itu, hasilnya kosong
    (pemanggil memakai fallback tail)."""
    assert extract_error_lines(_STDERR_STATS) == []


def test_extract_error_lines_tampilkan_baris_error_asli():
    stderr = (
        "[hevc_qsv @ 0x1] Error creating a MFX session: -9.\n"
        + _STDERR_STATS
        + "[out#0/mp4 @ 0x2] Error writing trailer: No space left on device\n"
    )
    lines = extract_error_lines(stderr)
    assert any("MFX session" in line for line in lines)
    assert any("No space left on device" in line for line in lines)
    assert not any("frame I:" in line for line in lines)
    assert not any("Conversion failed" in line for line in lines)
    assert len(lines) <= 8


def test_format_ffmpeg_error_dengan_baris_error():
    stderr = "Error opening output: Permission denied\n" + _STDERR_STATS
    msg = format_ffmpeg_error(1, stderr)
    assert msg.startswith("ffmpeg gagal (kode 1):")
    assert "Permission denied" in msg
    assert "frame I:" not in msg


def test_format_ffmpeg_error_tanpa_baris_error_pakai_tail():
    msg = format_ffmpeg_error(4294967284, _STDERR_STATS)
    assert "4294967284" in msg
    assert "Conversion failed!" in msg


def _buat_gambar(path):
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "gradients=size=1280x720:duration=1",
            "-frames:v", "1", str(path),
        ],
        check=True, capture_output=True,
    )


def _buat_audio(path, durasi):
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={durasi}",
            str(path),
        ],
        check=True, capture_output=True,
    )


@pytest.mark.ffmpeg
def test_progress_naik_bertahap_sebelum_selesai(tmp_path):
    """Inti pola QuadVid v0.1.3: persen harus bergerak SELAMA render.

    Loop pendek (5 detik, warm-up 2 detik, spectrum + zoom on) di-render
    lewat build_loop_command + run_ffmpeg_with_progress — helper yang
    sama dengan GUI. Kumpulkan (waktu, pct), lalu assert: ada pct di
    antara 1..98 SEBELUM proses selesai, dan urutannya tidak turun.
    Kalau helper masih memakai pola lama (buffering / rumus ms yang
    salah), tes ini gagal: pct loncat 0 -> 99 dalam sekejap atau baru
    muncul di akhir.
    """
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    gambar = tmp_path / "gambar.png"
    _buat_gambar(gambar)
    audio = tmp_path / "musik.wav"
    _buat_audio(audio, 7)  # loop 5 + warm-up 2
    spectrum_audio = build_spectrum_audio(
        find_ffmpeg(), [audio], tmp_path, seconds=7,
    )
    out = tmp_path / "loop.mp4"
    cmd = build_loop_command(
        find_ffmpeg(), gambar, spectrum_audio, None, out,
        resolution="720p", speed="cepat", spectrum=True, zoom=True,
        loop_seconds=5, warmup_seconds=2,
    )
    cmd = cmd[:-1] + ["-progress", "pipe:1", "-nostats", cmd[-1]]
    events: list[tuple[float, int]] = []
    speeds: list[float] = []
    t0 = time.monotonic()
    returncode, _stderr = run_ffmpeg_with_progress(
        cmd, 5,
        on_progress=lambda pct, _done: events.append((time.monotonic() - t0, pct)),
        on_speed=lambda value: speeds.append(value),
    )
    assert returncode == 0
    assert out.exists() and out.stat().st_size > 0
    assert events, "tidak ada callback progress sama sekali"
    pcts = [pct for _t, pct in events]
    # Persen tidak turun.
    assert pcts == sorted(pcts), f"persen turun: {events}"
    # Ada persen menengah (1..98) — bukan cuma 0 lalu 99 di akhir.
    menengah = [pct for pct in pcts if 0 < pct < 99]
    assert menengah, f"tidak ada persen menengah, hanya: {pcts}"
    # Persen menengah pertama harus muncul selagi proses berjalan,
    # bukan di detik terakhir.
    durasi = events[-1][0]
    assert durasi > 1.0, f"render terlalu cepat untuk diuji: {durasi}"
    assert any(t < durasi - 0.5 for t, pct in events if 0 < pct < 99), (
        f"persen menengah baru muncul di akhir: {events}"
    )
    # Speed juga terbaca (bukan N/A terus).
    assert speeds, "tidak ada nilai speed yang terbaca"
    print("\nTabel progress (t detik -> pct):")
    for t, pct in events:
        print(f"  {t:6.2f}s -> {pct}%")
