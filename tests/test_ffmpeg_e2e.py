"""Tes end-to-end ffmpeg MBGStudio (marker ffmpeg).

Semua tes memakai LOOP PENDEK (loop_seconds=5, warmup_seconds=2) supaya
cepat — JANGAN render 60 detik penuh di tes. Gambar tes: gradients
1280x720 (satu frame PNG). Audio tes: sine 440 Hz.

Yang diverifikasi:
a. render loop pendek: durasi / resolusi / fps / tanpa audio.
b. overlay debu BENAR-BENAR mengubah pixel (bukan cuma flag).
c. sambungan loop (mux 2x) tanpa frame hitam.
d. musik full di-mux terpisah — audio TIDAK ikut di-loop.
e. pipeline penuh end-to-end + progress bergerak selama render.
"""
import json
import shutil
import subprocess

import pytest

from app.ffmpeg_utils import find_ffmpeg, get_audio_info, get_video_info
from app.mbg import (
    build_audio_command,
    build_loop_command,
    build_mux_command,
    build_spectrum_audio,
    calc_loop_count,
    calc_total_duration,
    make_dust_video,
    run_export_pipeline,
    write_concat_list,
)

pytestmark = pytest.mark.ffmpeg

LOOP = 5
WARMUP = 2


def _ffmpeg_tersedia():
    return shutil.which("ffmpeg") is not None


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


def _probe(path):
    """ffprobe JSON: durasi, stream video/audio, resolusi, fps."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ],
        check=True, capture_output=True, text=True,
    )
    data = json.loads(result.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    fps = None
    if video is not None:
        num, den = video.get("avg_frame_rate", "0/0").split("/")
        if int(den):
            fps = int(num) / int(den)
    return {
        "duration": float(data["format"]["duration"]),
        "video": video,
        "audio": audio,
        "width": video["width"] if video else None,
        "height": video["height"] if video else None,
        "fps": fps,
    }


def _render_loop(tmp_path, *, spectrum=True, zoom=True, dust=None, name="loop",
                 image_path=None):
    """Render loop 5 detik (warm-up 2) — helper bersama tes a/b/c.

    `name` harus beda tiap render: output ditulis ke file berbeda,
    supaya render kedua tidak menimpa render pertama (itu yang
    terjadi kalau dua render pakai nama file yang sama — frame yang
    dibandingkan lalu berasal dari file yang sama dan diff-nya 0).
    `image_path`: kalau dua render dibandingkan (tes debu), gambar
    HARUS dibuat sekali dan dipakai bersama — gradients lavfi acak
    tiap dipanggil, jadi gambar yang dibuat ulang akan beda sendiri
    dan diff-nya mengukur gambarnya, bukan debunya.
    """
    gambar = image_path if image_path is not None else tmp_path / "gambar.png"
    if image_path is None:
        _buat_gambar(gambar)
    audio = tmp_path / "musik.wav"
    _buat_audio(audio, LOOP + WARMUP)
    spectrum_audio = build_spectrum_audio(
        find_ffmpeg(), [audio], tmp_path, seconds=LOOP + WARMUP,
    )
    out = tmp_path / f"{name}.mp4"
    cmd = build_loop_command(
        find_ffmpeg(), gambar, spectrum_audio, dust, out,
        resolution="720p", speed="cepat", spectrum=spectrum, zoom=zoom,
        loop_seconds=LOOP, warmup_seconds=WARMUP,
    )
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-2000:]
    return out


def _ekstrak_frame(video, detik, out_png):
    subprocess.run(
        [
            "ffmpeg", "-y", "-ss", str(detik), "-i", str(video),
            "-frames:v", "1", str(out_png),
        ],
        check=True, capture_output=True,
    )


def test_render_loop_pendek(tmp_path):
    if not _ffmpeg_tersedia():
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    out = _render_loop(tmp_path, spectrum=True, zoom=True)
    assert out.exists() and out.stat().st_size > 0
    info = _probe(out)
    assert info["duration"] == pytest.approx(LOOP, abs=0.5)
    assert info["width"] == 1280 and info["height"] == 720
    assert info["fps"] == pytest.approx(30.0, abs=0.5)
    # Video-only: TIDAK ada stream audio di loop.
    assert info["audio"] is None
    # get_video_info (util yang sama dipakai GUI) setuju.
    vinfo = get_video_info(out)
    assert vinfo["duration"] == pytest.approx(LOOP, abs=0.5)
    assert vinfo["width"] == 1280 and vinfo["height"] == 720


def test_render_loop_debu_mengubah_pixel(tmp_path):
    """Debu harus TERBUKTI mengubah pixel, bukan cuma flag overlay —
    dan HANYA di titik debunya, bukan seluruh frame.

    CATATAN threshold: 40 titik debu menutupi <1% piksel frame
    1280x720, jadi mean abs diff seluruh frame pasti kecil — angka
    yang membuktikan debu adalah JUMLAH piksel yang berubah, bukan
    mean seluruh frame. Mean tetap dicetak untuk laporan.

    BATAS ATAS (bug yang ditangkap tes ini, 2026-12-08): render
    dengan debu pernah mengubah HAMPIR SEMUA piksel (mean diff 72,
    920.817 piksel berubah >30) — frame jadi magenta di mana-mana.
    Penyebab: `blend=all_mode=screen` bekerja per-plane di YUV420p;
    "hitam" debu di YUV adalah Y=16,U=128,V=128, dan screen(128, x)
    pada plane chroma U/V menggeser SEMUA warna (bukan cuma titik
    debu). Debu yang benar harus di-blend di RGB (atau pakai overlay
    ber-alpha), sehingga yang berubah hanya titik debunya. Karena
    itu tes ini juga menegaskan batas atas: mean < 5 dan piksel
    berubah < 5% frame.
    """
    pytest.importorskip("PIL", reason="Pillow tidak tersedia")
    from PIL import Image, ImageChops

    if not _ffmpeg_tersedia():
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    # Gambar dibuat SEKALI dan dipakai kedua render — kalau dibuat
    # ulang, gradients lavfi memberi gambar acak yang berbeda dan
    # diff-nya mengukur gambarnya, bukan debu (pernah terjadi:
    # mean diff 74, hampir semua piksel berubah, padahal dari gambar).
    gambar = tmp_path / "gambar.png"
    _buat_gambar(gambar)
    tanpa = _render_loop(tmp_path, dust=None, name="loop_tanpa_debu",
                         image_path=gambar)
    debu = make_dust_video(find_ffmpeg(), tmp_path, 1280, 720, seconds=LOOP + WARMUP)
    dengan = _render_loop(tmp_path, dust=debu, name="loop_dengan_debu",
                          image_path=gambar)
    f1, f2 = tmp_path / "f1.png", tmp_path / "f2.png"
    _ekstrak_frame(tanpa, 2, f1)
    _ekstrak_frame(dengan, 2, f2)
    a = Image.open(f1).convert("RGB")
    b = Image.open(f2).convert("RGB")
    assert a.size == b.size
    diff = ImageChops.difference(a, b).convert("L")
    hist = diff.histogram()
    total = sum(hist)
    mean = sum(i * n for i, n in enumerate(hist)) / total
    berubah = sum(hist[31:])  # piksel yang berubah > 30 tingkat
    print(f"\nDebu: mean abs diff={mean:.3f}, piksel berubah>30: {berubah}")
    assert berubah > 200, f"debu tidak mengubah pixel (berubah={berubah}, mean={mean:.3f})"
    assert mean > 0.05
    # Batas atas: debu itu halus (titik-titik kecil), bukan filter
    # yang menggeser warna seluruh frame (lihat docstring di atas).
    assert mean < 5, (
        f"debu mengubah SELURUH frame (mean={mean:.3f}) — kemungkinan "
        "blend screen di YUV menggeser chroma; harus di-blend di RGB"
    )
    assert berubah < total * 0.05, (
        f"debu mengubah {berubah} piksel (>5% frame) — bukan titik debu"
    )


def test_dust_video_durasi_sesuai(tmp_path):
    """make_dust_video(seconds=5) harus menghasilkan video ~5 detik.

    Bug yang ditangkap tes ini (2026-12-08): build_dust_video
    memakai concat demuxer untuk frame PNG tanpa `duration` per
    file, sehingga dari 210 frame hanya 4 yang masuk — video debu
    jadi 0,133 detik, bukan 7 detik. Perbaikan: pakai image2
    demuxer (`-framerate 30 -i dust_%04d.png`) atau tulis
    `duration` di daftar concat.
    """
    if not _ffmpeg_tersedia():
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    debu = make_dust_video(find_ffmpeg(), tmp_path, 1280, 720, seconds=5)
    info = _probe(debu)
    assert info["duration"] == pytest.approx(5.0, abs=0.5)
    assert info["width"] == 1280 and info["height"] == 720


def test_seam_tanpa_frame_hitam(tmp_path):
    """Sambungan loop (mux 2x) tidak boleh ada frame hitam / freeze.

    Loop 5 detik di-mux 2x -> 10 detik. blackdetect tidak boleh
    menemukan black_start, dan frame di titik sambungan (~detik 5)
    tidak boleh hitam (mean brightness > 10).
    """
    pytest.importorskip("PIL", reason="Pillow tidak tersedia")
    from PIL import Image, ImageStat

    if not _ffmpeg_tersedia():
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    loop = _render_loop(tmp_path, spectrum=True, zoom=True)
    out = tmp_path / "hasil_2x.mp4"
    # Audio untuk tes seam: file bisu 10 detik (tes audio yang benar
    # ada di test_mux_audio_tidak_diloop).
    bisu = tmp_path / "bisu.m4a"
    _buat_audio(bisu, 10)
    cmd = build_mux_command(
        find_ffmpeg(), loop, bisu, out, total_seconds=10, loop_count=2,
    )
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-2000:]
    assert _probe(out)["duration"] == pytest.approx(10.0, abs=0.5)
    black = subprocess.run(
        [
            "ffmpeg", "-i", str(out),
            "-vf", "blackdetect=d=0.05:pix_th=0.10",
            "-an", "-f", "null", "-",
        ],
        capture_output=True, text=True, timeout=120,
    )
    assert "black_start" not in black.stderr, (
        f"frame hitam terdeteksi di sambungan: {black.stderr[-1000:]}"
    )
    frame = tmp_path / "seam.png"
    _ekstrak_frame(out, 5.0, frame)
    img = Image.open(frame).convert("L")
    mean = ImageStat.Stat(img).mean[0]
    print(f"\nFrame sambungan detik 5.0: mean brightness={mean:.1f}")
    assert mean > 10, f"frame sambungan hitam (mean={mean:.1f})"


def test_mux_audio_tidak_diloop(tmp_path):
    """Musik full di-mux terpisah: 2 track x 3 detik = 6 detik musik,
    loop 5 detik diulang 2x -> hasil harus 6 detik (bukan 10), dan
    stream audio-nya ~6 detik (musik utuh, BUKAN 5 detik pertama
    yang diulang).
    """
    if not _ffmpeg_tersedia():
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    loop = _render_loop(tmp_path, spectrum=True, zoom=True)
    tracks = []
    for i in (1, 2):
        audio = tmp_path / f"track{i}.wav"
        _buat_audio(audio, 3)
        tracks.append({"path": str(audio), "duration": 3.0})
    total = calc_total_duration(tracks)
    assert total == pytest.approx(6.0)
    assert calc_loop_count(total, loop_seconds=LOOP) == 2
    list_path = tmp_path / "audio.txt"
    write_concat_list([t["path"] for t in tracks], list_path)
    full = tmp_path / "full.m4a"
    cmd_audio = build_audio_command(find_ffmpeg(), list_path, full)
    result = subprocess.run(cmd_audio, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr[-2000:]
    assert get_audio_info(full)["duration"] == pytest.approx(6.0, abs=0.5)
    out = tmp_path / "hasil.mp4"
    cmd = build_mux_command(
        find_ffmpeg(), loop, full, out,
        total_seconds=total, loop_count=2,
    )
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-2000:]
    info = _probe(out)
    assert info["duration"] == pytest.approx(6.0, abs=0.5)
    assert info["audio"] is not None
    assert get_audio_info(out)["duration"] == pytest.approx(6.0, abs=0.5)


def test_full_pipeline_pendek(tmp_path):
    """run_export_pipeline end-to-end: gambar + 2 track 3 detik,
    loop 5 detik (warm-up 2), overlay debu, spectrum + zoom on.

    Hasil: sukses, durasi ~6 detik, 1280x720, ukuran > 0, dan
    on_progress menerima nilai 1..99 SEBELUM selesai (progress
    bergerak selama render, bukan loncat 0 -> 100).
    """
    if not _ffmpeg_tersedia():
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    gambar = tmp_path / "gambar.png"
    _buat_gambar(gambar)
    tracks = []
    for i in (1, 2):
        audio = tmp_path / f"track{i}.wav"
        _buat_audio(audio, 3)
        tracks.append({"path": str(audio), "duration": 3.0})
    total = calc_total_duration(tracks)
    out = tmp_path / "hasil_pipeline.mp4"
    events: list[int] = []
    result = run_export_pipeline(
        gambar, tracks, total, out,
        resolution="720p", speed="cepat", overlay="debu",
        spectrum=True, zoom=True, loop_seconds=LOOP, warmup_seconds=WARMUP,
        ffmpeg=find_ffmpeg(),
        on_progress=lambda *a: events.append(a[0]) if a else None,
    )
    assert result == str(out)
    assert out.exists() and out.stat().st_size > 0
    info = _probe(out)
    assert info["duration"] == pytest.approx(6.0, abs=0.5)
    assert info["width"] == 1280 and info["height"] == 720
    assert info["audio"] is not None
    assert events, "tidak ada callback on_progress sama sekali"
    menengah = [p for p in events if 0 < p < 99]
    assert menengah, f"progress tidak bergerak selama render, hanya: {events}"
    assert events == sorted(events), f"progress turun: {events}"
    print(f"\nPipeline progress: {events}")
