"""Tes logika MBGStudio (tanpa ffmpeg, tanpa GUI).

Kontrak API yang dites di sini berasal dari subagent core (app/mbg.py,
app/ffmpeg_utils.py): LOOP_SECONDS=60, WARMUP_SECONDS=10, FPS=30,
RESOLUTIONS, SPEED_PRESETS, OVERLAYS, calc_loop_count,
calc_total_duration, order_tracks, write_concat_list,
build_audio_command, build_loop_command, build_mux_command.
"""
import pytest

from app.ffmpeg_utils import (
    check_output_disk_space,
    estimate_output_bytes,
    format_bytes_id,
    format_time,
)
from app.mbg import (
    FPS,
    LOOP_SECONDS,
    OVERLAYS,
    RESOLUTIONS,
    SPEED_PRESETS,
    WARMUP_SECONDS,
    build_audio_command,
    build_loop_command,
    build_mux_command,
    calc_loop_count,
    calc_total_duration,
    order_tracks,
    write_concat_list,
)


# ---------------------------------------------------------------- konstanta
def test_konstanta_loop():
    assert LOOP_SECONDS == 60
    assert WARMUP_SECONDS == 10
    assert FPS == 30


def test_resolutions():
    assert RESOLUTIONS["720p"]["width"] == 1280
    assert RESOLUTIONS["720p"]["height"] == 720
    assert RESOLUTIONS["1080p"]["width"] == 1920
    assert RESOLUTIONS["1080p"]["height"] == 1080
    assert "label" in RESOLUTIONS["720p"]
    assert "label" in RESOLUTIONS["1080p"]


def test_speed_presets():
    assert SPEED_PRESETS["cepat"]["codec"] == "libx264"
    assert SPEED_PRESETS["cepat"]["preset"] == "veryfast"
    assert SPEED_PRESETS["cepat"]["crf"] == 23
    assert SPEED_PRESETS["kecil"]["codec"] == "libx265"
    assert SPEED_PRESETS["kecil"]["preset"] == "veryfast"
    assert SPEED_PRESETS["kecil"]["crf"] == 24


def test_overlays():
    assert "tanpa" in OVERLAYS
    assert "debu" in OVERLAYS


# ------------------------------------------------------------ calc_loop_count
def test_calc_loop_count():
    assert calc_loop_count(60) == 1
    assert calc_loop_count(61) == 2
    assert calc_loop_count(120) == 2
    assert calc_loop_count(125) == 3
    # Durasi nol / negatif tetap butuh 1 loop (tidak ada hasil 0 loop).
    assert calc_loop_count(0) == 1
    assert calc_loop_count(-30) == 1


def test_calc_loop_count_loop_pendek():
    assert calc_loop_count(10, loop_seconds=5) == 2
    assert calc_loop_count(11, loop_seconds=5) == 3


# ---------------------------------------------------------- calc_total_duration
def _tracks(*durations):
    return [
        {"path": f"lagu{i + 1}.mp3", "duration": d}
        for i, d in enumerate(durations)
    ]


def test_calc_total_duration():
    assert calc_total_duration(_tracks(180, 240)) == pytest.approx(420.0)
    assert calc_total_duration(_tracks(60)) == pytest.approx(60.0)
    assert calc_total_duration([]) == pytest.approx(0.0)


# ---------------------------------------------------------------- order_tracks
def test_order_tracks_urut_identik():
    tracks = _tracks(180, 240, 200)
    assert order_tracks(tracks, "urut") == tracks


def test_order_tracks_acak_seed_sama_hasil_sama():
    tracks = _tracks(180, 240, 200, 150, 300)
    a = order_tracks(tracks, "acak", seed=42)
    b = order_tracks(tracks, "acak", seed=42)
    assert a == b
    # Himpunan lagu sama, urutan (umumnya) berubah.
    assert sorted(t["path"] for t in a) == sorted(t["path"] for t in tracks)
    assert a != tracks


def test_order_tracks_acak_seed_beda_umumnya_beda():
    tracks = _tracks(180, 240, 200, 150, 300, 210, 190, 260)
    a = order_tracks(tracks, "acak", seed=1)
    b = order_tracks(tracks, "acak", seed=2)
    assert a != b
    assert sorted(t["path"] for t in a) == sorted(t["path"] for t in b)


def test_order_tracks_mode_salah():
    with pytest.raises(ValueError):
        order_tracks(_tracks(180), "campur")


def test_order_tracks_tidak_mengubah_asli():
    tracks = _tracks(180, 240, 200)
    order_tracks(tracks, "acak", seed=7)
    assert [t["path"] for t in tracks] == ["lagu1.mp3", "lagu2.mp3", "lagu3.mp3"]


# --------------------------------------------------------- build_loop_command
def _loop_cmd(**over):
    kw = dict(
        ffmpeg="ffmpeg",
        image_path="gambar.png",
        spectrum_audio_path="spectrum.wav",
        dust_path=None,
        output_path="loop.mp4",
    )
    kw.update(over)
    return build_loop_command(**kw)


def test_build_loop_command_cepat_720p():
    cmd = _loop_cmd()
    text = " ".join(str(c) for c in cmd)
    assert cmd[0] == "ffmpeg"
    assert "showwaves" in text  # spectrum nyala default (v0.1.1: waveform cyan)
    assert "showfreqs" not in text  # spec strip/showfreqs dibatalkan 2026-12-08
    assert "showspectrum" not in text  # v0.1.0 (dua pita merah-ungu) dihapus
    assert "zoompan" in text  # zoom nyala default
    assert "trim=start=10" in text  # warm-up 10 detik dibuang
    assert "-an" in cmd  # video-only, tanpa audio
    assert "libx264" in cmd  # preset cepat
    assert "veryfast" in cmd
    # Layout v0.1.1 (koreksi): gambar FULL frame 1280x720 — tidak ada
    # area gambar 1280x540 + strip 1280x180 (vstack) lagi.
    assert "1280x720" in text  # zoompan mengeluarkan full frame
    assert "1280x540" not in text
    assert "1280x180" not in text
    assert "vstack" not in text
    assert cmd[-1] == "loop.mp4"


def test_build_loop_command_kecil_1080p():
    cmd = _loop_cmd(resolution="1080p", speed="kecil")
    text = " ".join(str(c) for c in cmd)
    assert "libx265" in cmd
    assert "24" in cmd  # CRF 24 preset kecil
    assert "1920x1080" in text  # gambar full frame FHD
    assert "1920x810" not in text
    assert "1920x270" not in text


def test_build_loop_command_tanpa_spectrum():
    cmd = _loop_cmd(spectrum=False)
    text = " ".join(str(c) for c in cmd)
    assert "showwaves" not in text
    assert "showfreqs" not in text
    assert "showspectrum" not in text
    assert "vstack" not in text  # tanpa spectrum: gambar full frame


def test_build_loop_command_waveform_cyan_pojok_kiri_bawah():
    """v0.1.1 (koreksi 2026-12-08 dari frame referensi user):
    spectrum = showwaves waveform cyan KECIL di pojok kiri bawah
    (bukan showspectrum intensity dua pita, bukan strip showfreqs
    di bawah). Gambar full frame — tidak ada gblur/vstack.
    """
    cmd = _loop_cmd()
    text = " ".join(str(c) for c in cmd)
    assert "showwaves" in text
    assert "mode=line" in text
    assert "split_channels=0" in text
    assert "colors=cyan" in text
    # draw=full: waveform terisi penuh (garis 1px hampir hilang di
    # atas gambar terang setelah kompresi yuv420p/x264).
    assert "draw=full" in text
    # 720p: waveform 384x90 (30% lebar, H/8), pojok kiri bawah.
    assert "showwaves=s=384x90" in text
    assert "overlay=64:590" in text  # x=5% lebar, y=H-90-40
    # Latar hitam showwaves di-key out (tanpa ini pojoknya jadi
    # kotak hitam menutupi gambar).
    assert "colorkey=black" in text
    assert "gblur" not in text  # tidak ada blurred-fill sisi
    assert "vstack" not in text  # tidak ada strip spectrum bawah
    # FHD: waveform 576x135, pojok x=96, y=1080-135-40=905.
    cmd_fhd = _loop_cmd(resolution="1080p")
    text_fhd = " ".join(str(c) for c in cmd_fhd)
    assert "showwaves=s=576x135" in text_fhd
    assert "overlay=96:905" in text_fhd


def test_build_loop_command_tanpa_zoom():
    cmd = _loop_cmd(zoom=False)
    text = " ".join(str(c) for c in cmd)
    assert "zoompan" not in text


def test_build_loop_command_tanpa_debu_tidak_ada_blend():
    cmd = _loop_cmd(dust_path=None)
    text = " ".join(str(c) for c in cmd)
    assert "blend" not in text
    assert "overlay=0:0" not in text  # overlay 0:0 cuma untuk debu
    # Gambar full frame tetap di-render (zoompan ada), waveform
    # tetap di-overlay di pojok kiri bawah.
    assert "zoompan" in text
    assert "overlay=64:590" in text


def test_build_loop_command_dengan_debu_ada_overlay_alpha():
    # PERUBAHAN 2026-12-08 (perbaikan bug magenta): debu TIDAK lagi
    # di-blend screen — blend (di YUV maupun setelah format=rgb24)
    # menggeser warna SELURUH frame jadi magenta. Debu sekarang
    # video qtrle ber-alpha yang di-overlay biasa; "blend" tidak
    # boleh muncul lagi di perintah.
    cmd = _loop_cmd(dust_path="debu.mov")
    text = " ".join(str(c) for c in cmd)
    assert "overlay=0:0" in text
    assert "blend" not in text
    assert "debu.mov" in text


def test_build_loop_command_tanpa_warmup_tidak_ada_trim():
    # Core selalu me-trim spectrum ke [warmup, warmup+loop]; dengan
    # warmup=0 itu jadi trim=start=0 — no-op, bukan trim yang membuang
    # apa-apa. Yang dicek: awal trim == warmup (0), bukan tidak ada
    # filter trim sama sekali.
    cmd = _loop_cmd(warmup_seconds=0)
    text = " ".join(str(c) for c in cmd)
    assert "trim=start=0" in text
    assert "trim=start=10" not in text


# -------------------------------------------------------- build_audio_command
def test_build_audio_command(tmp_path):
    list_path = tmp_path / "audio.txt"
    list_path.write_text("file 'a.mp3'\nfile 'b.mp3'\n", encoding="utf-8")
    cmd = build_audio_command("ffmpeg", list_path, tmp_path / "full.m4a")
    assert cmd[0] == "ffmpeg"
    assert "concat" in cmd  # demuxer concat
    assert "aac" in cmd
    assert "128k" in cmd
    assert str(tmp_path / "full.m4a") in [str(c) for c in cmd]


def test_build_audio_command_duration_limit():
    cmd = build_audio_command(
        "ffmpeg", "daftar.txt", "full.m4a", duration_limit=3600,
    )
    assert "-t" in cmd
    idx = cmd.index("-t")
    assert cmd[idx + 1] in ("3600", "3600.0")


def test_build_audio_command_tanpa_limit_tidak_ada_t():
    cmd = build_audio_command("ffmpeg", "daftar.txt", "full.m4a")
    assert "-t" not in cmd


# ---------------------------------------------------------- build_mux_command
def test_build_mux_command():
    cmd = build_mux_command(
        "ffmpeg", "loop.mp4", "full.m4a", "hasil.mp4",
        total_seconds=180, loop_count=3,
    )
    assert cmd[0] == "ffmpeg"
    assert "-stream_loop" in cmd
    idx = cmd.index("-stream_loop")
    assert cmd[idx + 1] == "2"  # loop_count 3 -> -stream_loop 2
    assert "-c:v" in cmd and "copy" in cmd  # video stream copy
    assert "-c:a" in cmd
    assert "-t" in cmd  # dipotong pas durasi musik
    assert cmd[-1] == "hasil.mp4"


def test_build_mux_command_satu_loop_tidak_stream_loop():
    cmd = build_mux_command(
        "ffmpeg", "loop.mp4", "full.m4a", "hasil.mp4",
        total_seconds=60, loop_count=1,
    )
    # 1 loop = tidak perlu -stream_loop (atau nilainya 0).
    assert "-stream_loop" not in cmd or cmd[cmd.index("-stream_loop") + 1] == "0"


# ------------------------------------------------------------ write_concat_list
def test_write_concat_list(tmp_path):
    paths = [tmp_path / "lagu 1.mp3", tmp_path / "lagu2.mp3"]
    list_path = tmp_path / "daftar.txt"
    result = write_concat_list(paths, list_path)
    assert result == list_path
    content = list_path.read_text(encoding="utf-8")
    # Path ber-spasi tertangani (ada di dalam file, dikutip untuk concat).
    assert "lagu 1.mp3" in content
    assert "lagu2.mp3" in content
    assert content.count("file ") == 2


# ------------------------------------------- estimate + cek disk (tmp_path!)
def test_estimate_output_bytes():
    # Default: video 500 kbps + audio 128 kbps.
    assert estimate_output_bytes(3600) == 3600 * (500 + 128) * 1000 // 8
    assert estimate_output_bytes(60) == 60 * (500 + 128) * 1000 // 8
    assert estimate_output_bytes(0) == 0
    assert estimate_output_bytes(60, video_bitrate_kbps=1000) == (
        60 * (1000 + 128) * 1000 // 8
    )


def test_check_output_disk_space_tmp_path(tmp_path):
    # PELAJARAN QuadVid v0.1.5: JANGAN pakai path literal "/tmp" —
    # path itu tidak ada di Windows. Pakai tmp_path fixture.
    ok, free, needed = check_output_disk_space(tmp_path, 1024)
    assert ok is True
    assert free >= 1024
    assert needed == 1024
    # Butuh ruang yang mustahil besar -> tidak cukup.
    ok, _free, _needed = check_output_disk_space(tmp_path, 10**18)
    assert ok is False


# ------------------------------------------------------- format_time / bytes
def test_format_time():
    assert format_time(0) == "00:00"
    assert format_time(90) == "01:30"
    assert format_time(3599) == "59:59"
    assert format_time(3661) == "01:01:01"


def test_format_bytes_id():
    assert format_bytes_id(0) == "0 byte"
    assert format_bytes_id(500) == "500 byte"
    assert format_bytes_id(1024**2) == "1,0 MB"
    assert format_bytes_id(1024**3) == "1,0 GB"
    assert format_bytes_id(-5) == "-"
