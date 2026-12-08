"""Inti pipeline MBGStudio (pure, tanpa Qt).

Konsep (sudah teruji lokal, ffmpeg 8.1.2):
- 1 gambar jadi video loop 60 detik video-only, lalu di-loop
  sepanjang total durasi musik via stream copy. Musik full di-mux
  terpisah (JANGAN loop audio).
- Spectrum v0.1.1: showwaves (waveform) KECIL di pojok kiri
  bawah, warna CYAN — gambar mengisi FULL frame (koreksi
  2026-12-08 dari frame referensi user). v0.1.0 memakai
  showspectrum stereo dua pita merah-ungu yang menutupi
  seperempat bawah gambar (tulisan bawah thumbnail ketutup).
  Waveform: lebar ~30% lebar output, tinggi 90px di 720p
  (135px di FHD), posisi x ~5% lebar, y = H - tinggi - 40px.
  showwaves digambar di atas latar hitam, jadi latarnya
  di-key out dulu (colorkey=black) supaya gambar di baliknya
  tetap kelihatan — tanpa ini pojoknya jadi kotak hitam.
  draw=full (waveform terisi penuh): garis tipis 1px hampir
  hilang di atas gambar terang setelah kompresi yuv420p/x264
  (25-75 piksel cyan), draw=full terukur 1711-2630 piksel cyan.
- Warm-up 10 detik TETAP dipakai: showwaves TERBUKTI butuh
  warm-up juga — tanpa warm-up, frame 0 loop KOSONG (0 piksel
  cyan di pojok, terukur 2026-12-08); dengan warm-up, frame 0
  sudah ada waveform (terukur >1500 piksel cyan di tes loop
  pendek dengan draw=full).
  Spectrum dibuat dari 70 detik audio (10 detik pre-roll),
  lalu trim 10 detik awal.
- Zoom pelan harus PING-PONG supaya akhir = awal: zoompan
  z = 1+0.04*(1-cos(2*PI*on/frames)) bernilai 1.0 di on=0 dan
  di on=frames (akhir = awal).
"""
from __future__ import annotations

import math
import random
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .ffmpeg_utils import find_ffmpeg, no_window_kwargs
from .progress import format_ffmpeg_error, run_ffmpeg_with_progress

LOOP_SECONDS = 60
WARMUP_SECONDS = 10
FPS = 30

RESOLUTIONS: dict[str, dict] = {
    "720p": {"label": "720p (1280x720)", "width": 1280, "height": 720},
    "1080p": {"label": "FHD (1920x1080)", "width": 1920, "height": 1080},
}

SPEED_PRESETS: dict[str, dict] = {
    "cepat": {
        "label": "Cepat — H.264 veryfast (disarankan)",
        "codec": "libx264", "preset": "veryfast", "crf": 23,
    },
    "kecil": {
        "label": "Kecil — H.265 veryfast",
        "codec": "libx265", "preset": "veryfast", "crf": 24,
    },
}

OVERLAYS: dict[str, str] = {
    "tanpa": "Tanpa overlay",
    "debu": "Debu halus",
}


def calc_loop_count(total_seconds: float, loop_seconds: int = 60) -> int:
    """Berapa kali loop 60 detik harus diulang untuk menutup durasi.

    max(1, ceil(total/loop)); total <= 0 -> 1.
    """
    if total_seconds is None or total_seconds <= 0:
        return 1
    if loop_seconds is None or loop_seconds <= 0:
        return 1
    return max(1, math.ceil(total_seconds / loop_seconds))


def calc_total_duration(tracks: list[dict]) -> float:
    """Jumlahkan tracks[i]["duration"]."""
    total = 0.0
    for track in tracks or []:
        total += float(track.get("duration", 0) or 0)
    return total


def order_tracks(tracks: list[dict], mode: str, seed=None) -> list[dict]:
    """Urutkan track sesuai mode.

    "urut" -> apa adanya (copy list); "acak" -> acak; kalau seed
    diberikan, acak harus deterministik (random.Random(seed)).
    Mode lain -> ValueError.
    """
    if mode == "urut":
        return list(tracks)
    if mode == "acak":
        ordered = list(tracks)
        rng = random.Random(seed) if seed is not None else random.Random()
        rng.shuffle(ordered)
        return ordered
    raise ValueError(f"Mode urutan tidak dikenal: {mode!r} (pilih 'urut' / 'acak')")


def _escape_concat_path(path: str | Path) -> str:
    """Escape petik tunggal di path untuk file list concat demuxer."""
    return str(path).replace("'", "'\\''")


def write_concat_list(paths, list_path: str | Path) -> Path:
    """Tulis file list concat demuxer (baris `file '<path>'`).

    Dipakai dengan `-f concat -safe 0` nanti.
    """
    list_path = Path(list_path)
    lines = [f"file '{_escape_concat_path(p)}'" for p in paths]
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return list_path


def build_audio_command(
    ffmpeg: str,
    list_path: str | Path,
    output_path: str | Path,
    duration_limit=None,
) -> list[str]:
    """Perintah ffmpeg: gabung daftar audio (concat demuxer) jadi
    satu file AAC 128k stereo 44,1 kHz.

    TANPA -progress di sini (ditambahkan pemanggil seperti pola
    QuadVid: cmd[:-1] + ["-progress", "pipe:1", "-nostats", cmd[-1]]).
    """
    cmd: list[str] = [
        ffmpeg, "-y",
        "-f", "concat", "-safe", "0", "-i", str(list_path),
        "-vn", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
    ]
    if duration_limit:
        cmd += ["-t", str(duration_limit)]
    cmd.append(str(output_path))
    return cmd


def _run_simple_command(cmd: list[str], what: str) -> None:
    """Jalankan perintah ffmpeg pendek (tanpa progress) sampai selesai.

    Dipakai langkah bantu (audio spectrum, video debu) yang cepat.
    Raise RuntimeError kalau gagal.
    """
    result = subprocess.run(
        cmd, capture_output=True, text=True, **no_window_kwargs()
    )
    if result.returncode != 0:
        raise RuntimeError(
            format_ffmpeg_error(result.returncode, result.stderr or "")
            + f"\n(Langkah: {what})"
        )


def build_spectrum_audio(
    ffmpeg: str,
    ordered_paths,
    workdir: str | Path,
    seconds: int = 70,
) -> Path:
    """Buat audio 70 detik untuk umpan spectrum (warm-up + loop).

    Pakai write_concat_list + build_audio_command dengan
    duration_limit=seconds ke workdir/"spec_audio.m4a". Kalau total
    musik < 70 detik, hasilnya sepanjang yang ada — render loop
    tetap mem-loop-nya dengan -stream_loop.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    list_path = write_concat_list(ordered_paths, workdir / "spec_list.txt")
    output_path = workdir / "spec_audio.m4a"
    cmd = build_audio_command(ffmpeg, list_path, output_path, duration_limit=seconds)
    _run_simple_command(cmd, "audio spectrum")
    return output_path


def generate_dust_frames(
    workdir: str | Path,
    width: int,
    height: int,
    seconds: int = 5,
    fps: int = 30,
    count: int = 40,
    seed: int = 1234,
) -> list[Path]:
    """Generate frame PNG debu: background TRANSPARAN (RGBA) dengan
    titik putih yang alpha-nya berdenyut (twinkle), radius 2-4 px;
    tiap titik punya posisi + kecepatan drift; posisi wrap di tepi.
    Kembalikan daftar path PNG berurutan.

    PERBAIKAN bug 2026-12-08: versi lama memakai background HITAM
    + blend screen — blend screen (di YUV maupun setelah
    format=rgb24) menggeser warna SELURUH frame jadi magenta
    (konversi colorspace YUV<->RGB di tengah chain tidak konsisten).
    Dengan RGBA + overlay ber-alpha, warna di luar titik debu tidak
    tersentuh sama sekali (terbukti: pixel gambar asli (141,215,151)
    tetap (140,213,150) setelah overlay).
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise RuntimeError(
            "Pillow tidak tersedia, overlay debu tidak bisa dibuat. "
            "Install Pillow atau pilih overlay 'Tanpa'."
        ) from exc
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    total_frames = max(1, int(seconds * fps))
    # Tiap titik: posisi awal, kecepatan drift (px/frame), radius,
    # alpha dasar, fase + kecepatan twinkle.
    points = []
    for _ in range(count):
        points.append({
            "x": rng.uniform(0, width),
            "y": rng.uniform(0, height),
            "vx": rng.uniform(-0.6, 0.6),
            "vy": rng.uniform(-0.9, -0.1),  # debu melayang pelan ke atas
            "r": rng.uniform(2, 4),
            "base": rng.uniform(90, 200),
            "phase": rng.uniform(0, 2 * math.pi),
            "tw": rng.uniform(0.05, 0.2),
        })
    frames: list[Path] = []
    for frame_idx in range(total_frames):
        img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        for pt in points:
            x = (pt["x"] + pt["vx"] * frame_idx) % width
            y = (pt["y"] + pt["vy"] * frame_idx) % height
            # Twinkle: alpha berdenyut sinus di sekitar base.
            glow = 0.5 + 0.5 * math.sin(pt["phase"] + pt["tw"] * frame_idx)
            alpha = int(pt["base"] * (0.35 + 0.65 * glow))
            alpha = max(0, min(255, alpha))
            r = pt["r"]
            draw.ellipse(
                [x - r, y - r, x + r, y + r],
                fill=(255, 255, 255, alpha),
            )
        frame_path = workdir / f"dust_{frame_idx:04d}.png"
        img.save(frame_path)
        frames.append(frame_path)
    return frames


def build_dust_video(
    ffmpeg: str,
    frames,
    output_path: str | Path,
    fps: int = 30,
) -> Path:
    """Encode frame PNG RGBA jadi video debu ber-alpha (qtrle .mov,
    ukuran sama dengan frame, fps sesuai argumen).

    Pakai image2 demuxer (`-framerate 30 -i dust_%04d.png`).
    PERBAIKAN bug 2026-12-08 (durasi): versi lama memakai concat
    demuxer untuk frame PNG TANPA `duration` per file — dari 210
    frame hanya 4 yang masuk, video debu jadi 0,133 detik, bukan
    5 detik. Kalau nama frame tidak berpola angka berurutan (bukan
    hasil generate_dust_frames), fallback ke concat + duration
    per file.
    PERBAIKAN bug 2026-12-08 (warna): versi lama memakai libx264
    yuv420p + blend screen — blend menggeser warna SELURUH frame
    jadi magenta. Sekarang codec qtrle menyimpan alpha (argb),
    dan compositing memakai overlay ber-alpha (lihat
    build_loop_command), jadi warna gambar tidak tersentuh.
    """
    frames = list(frames)
    if not frames:
        raise ValueError("Tidak ada frame debu untuk di-encode")
    output_path = Path(output_path)
    first = Path(frames[0])
    match = re.match(r"^(.*?)(\d+)(\.[^.]+)$", first.name)
    same_dir = all(Path(f).parent == first.parent for f in frames)
    if match and same_dir:
        pattern = first.parent / (
            f"{match.group(1)}%0{len(match.group(2))}d{match.group(3)}"
        )
        cmd = [
            ffmpeg, "-y",
            "-framerate", str(fps), "-i", str(pattern),
            "-c:v", "qtrle", "-pix_fmt", "argb", "-r", str(fps),
            str(output_path),
        ]
    else:
        # Fallback: concat demuxer DENGAN duration per file (file
        # terakhir diulang satu kali — perilaku concat demuxer:
        # duration baris terakhir diabaikan kalau tidak diulang).
        list_path = first.parent / "dust_list.txt"
        dur = 1.0 / fps
        with open(list_path, "w", encoding="utf-8") as fh:
            for f in frames:
                fh.write(
                    f"file '{_escape_concat_path(f)}'\n"
                    f"duration {dur:.6f}\n"
                )
            fh.write(f"file '{_escape_concat_path(frames[-1])}'\n")
        cmd = [
            ffmpeg, "-y",
            "-f", "concat", "-safe", "0", "-i", str(list_path),
            "-c:v", "qtrle", "-pix_fmt", "argb", "-r", str(fps),
            str(output_path),
        ]
    _run_simple_command(cmd, "video debu")
    return output_path


def make_dust_video(
    ffmpeg: str,
    workdir: str | Path,
    width: int,
    height: int,
    seconds: int = 5,
) -> Path:
    """Gabungan generate_dust_frames + build_dust_video, hasil
    workdir/"dust.mov" (qtrle, ber-alpha). Kalau Pillow tidak
    tersedia (ImportError), raise RuntimeError yang jelas
    (GUI/worker akan fallback ke tanpa debu + log)."""
    workdir = Path(workdir)
    frames = generate_dust_frames(workdir, width, height, seconds=seconds)
    return build_dust_video(ffmpeg, frames, workdir / "dust.mov")


def build_loop_command(
    ffmpeg: str,
    image_path: str | Path,
    spectrum_audio_path,
    dust_path,
    output_path: str | Path,
    resolution: str = "720p",
    speed: str = "cepat",
    spectrum: bool = True,
    zoom: bool = True,
    loop_seconds: int = 60,
    warmup_seconds: int = 10,
    fps: int = 30,
) -> list[str]:
    """SATU perintah ffmpeg: gambar + spectrum + debu -> video loop
    60 detik video-only (-an).

    Layout v0.1.1 (koreksi dari frame referensi user): gambar
    mengisi FULL frame seperti v0.1.0. TIDAK ADA strip spectrum
    di bawah, TIDAK ADA blurred-fill sisi. Spectrum hanya overlay
    KECIL di pojok kiri bawah: showwaves (waveform) warna CYAN,
    lebar ~30% lebar output, tinggi 90px di 720p (135px di FHD),
    posisi x ~5% lebar, y = H - tinggi - 40px. Latar hitam
    showwaves di-key out (colorkey=black) supaya gambar di
    baliknya tetap kelihatan.
    draw=full: tiap kolom digambar penuh (bukan garis 1px) —
    garis tipis TERBUKTI hampir hilang di atas gambar terang
    setelah kompresi yuv420p/x264 (terukur 25-75 piksel cyan),
    sedangkan draw=full terukur 1711-2630 piksel cyan (latar
    terang maupun gelap) dan jauh lebih kelihatan.
    Warm-up 10 detik tetap dipakai: showwaves tanpa warm-up
    menghasilkan frame 0 KOSONG (terukur 0 piksel cyan); dengan
    warm-up, frame 0 sudah ada waveform.

    Input: [0] gambar (-loop 1 -framerate fps -i image),
    [1] audio spectrum (-stream_loop -1 -t {warmup+loop} -i audio)
    kalau spectrum aktif, [N] dust (kalau ada: -stream_loop -1
    -i dust) — indeks dust = 2 kalau spectrum aktif, 1 kalau
    tidak (PERBAIKAN bug laten v0.1.0: dust selalu ditulis [2:v]
    padahal tanpa spectrum inputnya cuma [0] dan [1]).
    """
    if resolution not in RESOLUTIONS:
        raise ValueError(
            f"Resolusi tidak dikenal: {resolution!r} "
            f"(pilih {', '.join(RESOLUTIONS)})"
        )
    if speed not in SPEED_PRESETS:
        raise ValueError(
            f"Kecepatan export tidak dikenal: {speed!r} "
            f"(pilih {', '.join(SPEED_PRESETS)})"
        )
    if spectrum and not spectrum_audio_path:
        raise ValueError("Spectrum aktif tapi spectrum_audio_path kosong")
    width = RESOLUTIONS[resolution]["width"]
    height = RESOLUTIONS[resolution]["height"]
    spec_cfg = SPEED_PRESETS[speed]
    codec = spec_cfg["codec"]
    preset = spec_cfg["preset"]
    crf = spec_cfg["crf"]
    # Ukuran + posisi waveform pojok kiri bawah.
    wave_w = int(width * 0.30)
    wave_h = height // 8  # 90 di 720p, 135 di FHD
    wave_x = width // 20  # ~5% lebar (64 di 720p, 96 di FHD)
    wave_y = height - wave_h - 40
    total_spec = warmup_seconds + loop_seconds

    cmd: list[str] = [
        ffmpeg, "-y",
        "-loop", "1", "-framerate", str(fps), "-i", str(image_path),
    ]
    dust_idx = None
    if spectrum:
        cmd += [
            "-stream_loop", "-1", "-t", str(total_spec),
            "-i", str(spectrum_audio_path),
        ]
        dust_idx = 2
    if dust_path:
        cmd += ["-stream_loop", "-1", "-i", str(dust_path)]
        if dust_idx is None:
            dust_idx = 1

    # --- filter graph ---
    parts: list[str] = []
    frames = int(loop_seconds * fps)
    if zoom:
        # Scale ke 1.2x output dulu (ruang untuk zoom), lalu zoompan
        # ping-pong: z=1.0 di on=0 dan di on=frames (akhir = awal).
        w12, h12 = int(width * 1.2), int(height * 1.2)
        parts.append(
            f"[0:v]scale={w12}:{h12}:force_original_aspect_ratio=decrease"
            f":flags=lanczos,pad={w12}:{h12}:(ow-iw)/2:(oh-ih)/2:black,"
            f"zoompan=z='1+0.04*(1-cos(2*PI*on/{frames}))'"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d=1:s={width}x{height}:fps={fps}[vbase]"
        )
    else:
        parts.append(
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease"
            f":flags=lanczos,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black[vbase]"
        )
    vcur = "[vbase]"
    if spectrum:
        parts.append(
            f"[1:a]atrim=0:{total_spec},asetpts=PTS-STARTPTS,"
            f"showwaves=s={wave_w}x{wave_h}:mode=line:split_channels=0"
            f":colors=cyan:rate={fps}:draw=full[wave0]"
        )
        parts.append(
            f"[wave0]trim=start={warmup_seconds}:end={total_spec},"
            f"setpts=PTS-STARTPTS,colorkey=black:0.1:0.1[wave]"
        )
        parts.append(
            f"{vcur}[wave]overlay={wave_x}:{wave_y}:format=yuv420[vov]"
        )
        vcur = "[vov]"
    if dust_path:
        # Debu RGBA (qtrle, ber-alpha) di-overlay biasa — alpha yang
        # menentukan transparansi titik debu.
        # PERBAIKAN bug 2026-12-08: blend screen (di YUV maupun
        # setelah format=rgb24) menggeser warna SELURUH frame jadi
        # magenta — konversi colorspace YUV<->RGB di tengah chain
        # tidak konsisten (terbukti: pixel (141,215,151) jadi
        # magenta, mean diff 92,7). Overlay ber-alpha tidak menyentuh
        # warna di luar titik debu (terbukti: pixel tetap
        # (140,213,150), mean diff < 5).
        parts.append(f"{vcur}[{dust_idx}:v]overlay=0:0:format=yuv420[vov2]")
        vcur = "[vov2]"
    parts.append(f"{vcur}fps={fps},format=yuv420p,settb=AVTB[vout]")

    cmd += [
        "-filter_complex", ";".join(parts),
        "-map", "[vout]", "-an",
        "-c:v", codec, "-preset", preset, "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-t", str(loop_seconds),
        "-movflags", "+faststart", str(output_path),
    ]
    return cmd


def build_mux_command(
    ffmpeg: str,
    loop_path: str | Path,
    audio_path: str | Path,
    output_path: str | Path,
    total_seconds: float,
    loop_count: int,
) -> list[str]:
    """Loop video-only via stream copy + mux audio full, potong di
    total durasi. Video tidak di-encode ulang (cepat)."""
    return [
        ffmpeg, "-y",
        "-stream_loop", str(max(0, int(loop_count) - 1)), "-i", str(loop_path),
        "-i", str(audio_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "copy",
        "-t", f"{float(total_seconds):.3f}",
        "-movflags", "+faststart", str(output_path),
    ]


class CancelledExport(Exception):
    """Export dibatalkan user (stop / tutup app saat export jalan)."""
    pass


def _write_ffmpeg_log(output_path: str | Path, stderr_text: str) -> str | None:
    """Simpan stderr ffmpeg lengkap ke <output>.ffmpeg.log (best-effort)."""
    try:
        log_path = Path(str(output_path) + ".ffmpeg.log")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(stderr_text or "", encoding="utf-8")
        return str(log_path)
    except Exception:  # noqa: BLE001 - log gagal ditulis bukan alasan gagal
        return None


def run_export_pipeline(
    image_path,
    tracks,
    total_seconds,
    output_path,
    resolution: str = "720p",
    speed: str = "cepat",
    overlay: str = "tanpa",
    spectrum: bool = True,
    zoom: bool = True,
    loop_seconds: int = 60,
    warmup_seconds: int = 10,
    ffmpeg=None,
    on_progress=None,
    on_speed=None,
    stop_check=None,
    on_log=None,
    order: str = "urut",
    seed=None,
    on_proc=None,
) -> str:
    """Orkestrasi 3 tahap, TANPA Qt (dipakai worker + tes e2e).

    (1) Render loop 60 detik video-only -> progress 0..85.
    (2) Audio full (playlist utuh, AAC) -> progress 85..90.
    (3) Mux: loop diulang via stream copy + audio -> progress 90..100.
    Kembalikan str(output_path).
    """
    if not tracks:
        raise ValueError("Tidak ada lagu untuk di-export")
    if total_seconds is None or float(total_seconds) <= 0:
        raise ValueError("Durasi total musik harus > 0")
    total_seconds = float(total_seconds)
    if overlay not in OVERLAYS:
        raise ValueError(
            f"Overlay tidak dikenal: {overlay!r} (pilih {', '.join(OVERLAYS)})"
        )
    ffmpeg = ffmpeg or find_ffmpeg()
    output_path = Path(output_path)

    def _log(msg: str) -> None:
        if on_log is not None:
            on_log(msg)

    def _stopped() -> bool:
        return bool(stop_check and stop_check())

    def _run_stage(cmd, total, pct_base, pct_span, stage_name):
        """Jalankan satu tahap ffmpeg dengan progress; raise
        CancelledExport kalau dibatalkan, RuntimeError kalau gagal."""
        def _on_pct(pct, _done):
            if on_progress is not None:
                on_progress(int(pct_base + pct * pct_span / 100))

        returncode, stderr_text = run_ffmpeg_with_progress(
            cmd, total, _on_pct, on_speed,
            no_window_kwargs(), on_proc=on_proc,
        )
        if _stopped():
            raise CancelledExport(f"Export dibatalkan ({stage_name})")
        if returncode != 0:
            log_path = _write_ffmpeg_log(output_path, stderr_text)
            msg = format_ffmpeg_error(returncode, stderr_text)
            if log_path:
                msg += f"\nLog lengkap ffmpeg: {log_path}"
            raise RuntimeError(msg)

    tempdir = tempfile.mkdtemp(prefix="mbg_")
    try:
        ordered = order_tracks(tracks, order, seed)
        ordered_paths = [t["path"] for t in ordered]
        _log(f"MBGStudio: {len(ordered)} lagu, total {total_seconds:.1f} detik, "
             f"urutan {order}, {resolution}, {speed}, overlay {overlay}")

        # --- (0) Audio spectrum: warm-up + loop detik ---
        spec_audio = None
        if spectrum:
            spec_seconds = warmup_seconds + loop_seconds
            _log(f"Spectrum: buat audio {spec_seconds} detik "
                 f"(warm-up {warmup_seconds} + loop {loop_seconds}) ...")
            spec_audio = build_spectrum_audio(
                ffmpeg, ordered_paths, Path(tempdir), seconds=spec_seconds
            )
            _log(f"Spectrum: audio siap ({spec_audio})")

        # --- (0b) Video debu (kalau diminta) ---
        dust_path = None
        if overlay == "debu":
            try:
                width = RESOLUTIONS[resolution]["width"]
                height = RESOLUTIONS[resolution]["height"]
                _log("Debu: generate frame + encode video debu ...")
                dust_path = make_dust_video(
                    ffmpeg, Path(tempdir), width, height, seconds=5
                )
                _log(f"Debu: video siap ({dust_path})")
            except RuntimeError as exc:
                # Pillow hilang / encode debu gagal: lanjut tanpa debu.
                _log(f"Peringatan: overlay debu gagal ({exc}); "
                     f"lanjut tanpa debu.")
                dust_path = None

        # --- (1) Render loop video-only ---
        loop_path = Path(tempdir) / "loop.mp4"
        cmd = build_loop_command(
            ffmpeg, image_path, spec_audio, dust_path, loop_path,
            resolution=resolution, speed=speed, spectrum=spectrum,
            zoom=zoom, loop_seconds=loop_seconds,
            warmup_seconds=warmup_seconds, fps=FPS,
        )
        cmd = cmd[:-1] + ["-progress", "pipe:1", "-nostats", cmd[-1]]
        _log("Render loop: mulai ...")
        _run_stage(cmd, loop_seconds, 0, 85, "render loop")
        if on_progress is not None:
            on_progress(85)
        _log("Render loop: selesai")

        # --- (2) Audio full (playlist utuh, bukan loop 1 menit) ---
        audio_list = write_concat_list(ordered_paths, Path(tempdir) / "audio_list.txt")
        audio_path = Path(tempdir) / "audio.m4a"
        cmd = build_audio_command(ffmpeg, audio_list, audio_path)
        cmd = cmd[:-1] + ["-progress", "pipe:1", "-nostats", cmd[-1]]
        _log("Audio: gabung playlist utuh ...")
        _run_stage(cmd, total_seconds, 85, 5, "audio")
        if on_progress is not None:
            on_progress(90)
        _log("Audio: selesai")

        # --- (3) Mux: loop diulang + audio full ---
        loop_count = calc_loop_count(total_seconds, loop_seconds)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = build_mux_command(
            ffmpeg, loop_path, audio_path, output_path,
            total_seconds, loop_count,
        )
        cmd = cmd[:-1] + ["-progress", "pipe:1", "-nostats", cmd[-1]]
        _log(f"Mux: loop x{loop_count} + audio full ...")
        _run_stage(cmd, total_seconds, 90, 10, "mux")
        if on_progress is not None:
            on_progress(100)
        _log(f"Selesai: {output_path}")
        return str(output_path)
    finally:
        shutil.rmtree(tempdir, ignore_errors=True)
