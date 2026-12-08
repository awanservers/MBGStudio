"""Utilitas ffmpeg / ffprobe untuk MBGStudio.

Adaptasi dari QuadVid:
- semua subprocess ffmpeg/ffprobe pakai no_window_kwargs()
  supaya tidak muncul jendela console hitam di Windows.
- ffprobe dipakai untuk membaca info video, audio, dan gambar.
- Yang khusus QuadVid (deteksi encoder hardware QSV, saran preset
  crop) TIDAK dibawa ke sini.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def no_window_kwargs() -> dict:
    """Kwargs supaya ffmpeg/ffprobe tidak membuka jendela console hitam
    di Windows. Di Linux/macOS tidak ada efek."""
    if sys.platform != "win32":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {
        "startupinfo": startupinfo,
        "creationflags": subprocess.CREATE_NO_WINDOW,
    }


def find_ffmpeg() -> str:
    """Cari ffmpeg: pertama di folder bundled, lalu di PATH."""
    candidates = [
        Path(__file__).resolve().parent.parent / "ffmpeg" / "bin" / "ffmpeg.exe",
        Path(__file__).resolve().parent.parent / "ffmpeg" / "bin" / "ffmpeg",
        Path(__file__).resolve().parent / "ffmpeg.exe",
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(
        "ffmpeg tidak ditemukan. Install ffmpeg dan pastikan ada di PATH, "
        "atau letakkan ffmpeg.exe di folder ffmpeg/bin/."
    )


def find_ffprobe() -> str:
    candidates = [
        Path(__file__).resolve().parent.parent / "ffmpeg" / "bin" / "ffprobe.exe",
        Path(__file__).resolve().parent.parent / "ffmpeg" / "bin" / "ffprobe",
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    found = shutil.which("ffprobe")
    if found:
        return found
    return "ffprobe"


def check_ffmpeg_available() -> tuple[bool, str]:
    try:
        ffmpeg = find_ffmpeg()
        out = subprocess.run(
            [ffmpeg, "-version"], capture_output=True, text=True, timeout=10,
            **no_window_kwargs(),
        )
        first_line = (out.stdout or "").splitlines()[0] if out.stdout else ffmpeg
        return True, first_line
    except Exception as exc:  # noqa: BLE001 - tampilkan apa adanya ke user
        return False, str(exc)


def _probe_json(path: str | Path) -> dict:
    """Jalankan ffprobe dan kembalikan hasil JSON-nya (dict)."""
    ffprobe = find_ffprobe()
    cmd = [
        ffprobe, "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=60, **no_window_kwargs()
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe gagal membaca file: {result.stderr.strip()}")
    return json.loads(result.stdout)


def get_video_info(path: str | Path) -> dict:
    """Metadata video via ffprobe, untuk verifikasi output.

    Returns dict: duration, width, height, fps, codec, format_name,
    bitrate_kbps, has_audio, audio_codec.
    """
    data = _probe_json(path)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_type") == "video"),
        streams[0] if streams else {},
    )
    audio = next(
        (s for s in streams if s.get("codec_type") == "audio"), None,
    )
    width = int(video.get("width", 0) or 0)
    height = int(video.get("height", 0) or 0)
    # fps: "30000/1001" -> 29.97, "30/1" -> 30
    fps = 0.0
    raw_fps = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    try:
        num, den = raw_fps.split("/")
        if float(den):
            fps = float(num) / float(den)
    except Exception:  # noqa: BLE001 - fps tidak dikenal, biarkan 0
        fps = 0.0
    bitrate = fmt.get("bit_rate")
    return {
        "duration": float(fmt.get("duration", 0) or 0),
        "width": width,
        "height": height,
        "fps": fps,
        "codec": video.get("codec_name", "-"),
        "format_name": fmt.get("format_name", "-"),
        "bitrate_kbps": int(int(bitrate) // 1000) if bitrate else 0,
        "has_audio": audio is not None,
        "audio_codec": audio.get("codec_name", "-") if audio else "-",
    }


def get_audio_info(path: str | Path) -> dict:
    """Metadata audio via ffprobe.

    Returns dict: duration, codec, bitrate_kbps, format_name,
    sample_rate, channels. Raise RuntimeError kalau tidak ada
    stream audio di file tersebut.
    """
    data = _probe_json(path)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    audio = next(
        (s for s in streams if s.get("codec_type") == "audio"), None,
    )
    if audio is None:
        raise RuntimeError(f"Tidak ada stream audio di file: {path}")
    bitrate = audio.get("bit_rate") or fmt.get("bit_rate")
    return {
        "duration": float(fmt.get("duration", 0) or 0),
        "codec": audio.get("codec_name", "-"),
        "bitrate_kbps": int(int(bitrate) // 1000) if bitrate else 0,
        "format_name": fmt.get("format_name", "-"),
        "sample_rate": int(audio.get("sample_rate", 0) or 0),
        "channels": int(audio.get("channels", 0) or 0),
    }


def get_image_info(path: str | Path) -> dict:
    """Metadata gambar via ffprobe.

    Returns dict: width, height, format_name.
    """
    data = _probe_json(path)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_type") == "video"),
        streams[0] if streams else {},
    )
    return {
        "width": int(video.get("width", 0) or 0),
        "height": int(video.get("height", 0) or 0),
        "format_name": fmt.get("format_name", "-"),
    }


def estimate_output_bytes(
    total_seconds: float,
    video_bitrate_kbps: int = 500,
    audio_bitrate_kbps: int = 128,
) -> int:
    """Perkiraan ukuran file hasil (byte) dari durasi total output.

    Default bitrate video 500 kbps = perkiraan untuk loop gambar +
    spectrum 720p (diukur ~174 kbps untuk gambar gradien tes; foto
    asli + debu bisa lebih tinggi), + audio AAC 128k. Ini perkiraan
    kasar untuk cek ruang disk — bukan janji ukuran persis.
    """
    if total_seconds <= 0:
        return 0
    total_kbps = int(video_bitrate_kbps) + int(audio_bitrate_kbps)
    return int(total_seconds * total_kbps * 1000 / 8)


def check_output_disk_space(
    output_dir: str | Path, needed_bytes: int
) -> tuple[bool, int, int]:
    """Cek ruang kosong di drive folder output.

    Returns (cukup, ruang_kosong_byte, butuh_byte). Kalau drive tidak
    bisa dicek (misal path belum ada / drive belum siap), kembalikan
    (True, -1, needed) supaya export tidak diblokir oleh cek yang
    gagal — pemanggil boleh lanjut dengan catatan di log.
    """
    try:
        usage = shutil.disk_usage(str(output_dir))
        return usage.free >= needed_bytes, int(usage.free), int(needed_bytes)
    except Exception:  # noqa: BLE001 - cek gagal = jangan blokir export
        return True, -1, int(needed_bytes)


def format_bytes_id(byte_count: int) -> str:
    """Byte -> '12,3 GB' / '850 MB' (format Indonesia, koma desimal)."""
    if byte_count < 0:
        return "-"
    if byte_count >= 1024 ** 3:
        return f"{byte_count / 1024 ** 3:,.1f} GB".replace(".", ",")
    if byte_count >= 1024 ** 2:
        return f"{byte_count / 1024 ** 2:,.1f} MB".replace(".", ",")
    return f"{byte_count} byte"


def format_time(seconds: float) -> str:
    """Detik -> 'MM:SS' atau 'HH:MM:SS' kalau >= 1 jam."""
    seconds = max(0.0, float(seconds))
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"
