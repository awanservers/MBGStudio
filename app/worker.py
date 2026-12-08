"""ExportWorker MBGStudio — menjalankan run_export_pipeline di QThread.

Pola QuadVid ExportWorker: sinyal progress/speed/finished/failed/
cancelled, stop() terminate lalu kill proc ffmpeg, _stopped dicek
sebelum raise supaya batal tidak salah dilaporkan sebagai gagal.
Modul ini TIDAK mengimport GUI.
"""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .mbg import CancelledExport, run_export_pipeline


class ExportWorker(QThread):
    """Export video MBGStudio di thread sendiri supaya UI tidak beku.

    Progress dipetakan pipeline: render loop 0..85, audio full
    85..90, mux 90..100. Speed di-throttle: hanya di-emit kalau
    nilainya berubah >= 0,1x atau sudah 5 detik sejak emit terakhir,
    supaya log/GUI tidak kebanjiran sinyal.
    """

    progress = Signal(int)
    speed_updated = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        image_path,
        tracks,
        total_seconds,
        order: str = "urut",
        resolution: str = "720p",
        speed: str = "cepat",
        overlay: str = "tanpa",
        spectrum: bool = True,
        zoom: bool = True,
        output_path: str = "output.mp4",
        loop_seconds: int = 60,
        warmup_seconds: int = 10,
        seed=None,
    ):
        super().__init__()
        self.image_path = Path(image_path)
        self.tracks = list(tracks)
        self.total_seconds = float(total_seconds)
        self.order = order
        self.resolution = resolution
        self.speed = speed
        self.overlay = overlay
        self.spectrum = spectrum
        self.zoom = zoom
        self.output_path = Path(output_path)
        self.loop_seconds = loop_seconds
        self.warmup_seconds = warmup_seconds
        self.seed = seed
        self.proc = None
        self._stopped = False

    def stop(self):
        """Hentikan export: terminate proses ffmpeg, kill kalau bandel.

        Aman dipanggil dari thread GUI (misal MainWindow.closeEvent
        atau tombol Batalkan). Setelah ini run() akan melihat
        self._stopped dan meng-emit cancelled, bukan failed.
        """
        self._stopped = True
        proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def run(self):
        try:
            self.output_path.parent.mkdir(parents=True, exist_ok=True)
            last_speed = [0.0]
            last_emit = [0.0]

            def _on_pct(pct):
                self.progress.emit(int(pct))

            def _on_speed(value):
                now = time.monotonic()
                if abs(value - last_speed[0]) >= 0.1 or now - last_emit[0] >= 5.0:
                    last_speed[0] = value
                    last_emit[0] = now
                    self.speed_updated.emit(f"{value:.2f}x")

            result = run_export_pipeline(
                self.image_path,
                self.tracks,
                self.total_seconds,
                self.output_path,
                resolution=self.resolution,
                speed=self.speed,
                overlay=self.overlay,
                spectrum=self.spectrum,
                zoom=self.zoom,
                loop_seconds=self.loop_seconds,
                warmup_seconds=self.warmup_seconds,
                on_progress=_on_pct,
                on_speed=_on_speed,
                stop_check=lambda: self._stopped,
                order=self.order,
                seed=self.seed,
                on_proc=lambda p: setattr(self, "proc", p),
            )
            self.proc = None
            if self._stopped:
                self.cancelled.emit()
                return
            self.progress.emit(100)
            self.finished_ok.emit(str(result))
        except CancelledExport:
            self.proc = None
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            self.proc = None
            if self._stopped:
                self.cancelled.emit()
            else:
                self.failed.emit(str(exc))
