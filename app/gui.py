"""GUI MBGStudio - wizard 5 halaman, PySide6.

Tema dark yang sama seperti QuadVid/AudioSplitter: latar #0e1015,
kartu #171a21, aksen cyan-teal #22d3ee, tombol gradasi teal ke ungu,
log cyan monospace.

Halaman:
  1. Gambar Master  - pilih gambar, preview + info + resolusi output
  2. Musik           - tambah lagu, tabel (naik/turun/hapus), urut/acak
  3. Efek            - overlay (debu/dll), spectrum, zoom ping-pong
  4. Lokasi Simpan   - folder output (default kosong), preset kecepatan,
                       ringkasan (loop, durasi, perkiraan ukuran)
  5. Proses          - progress, persen, log export

Pengaturan angka TIDAK pakai QSpinBox (pelajaran AudioSplitter: nilai
spinbox tidak tampil di build Windows). Semua angka/pilihan pakai
QComboBox preset / QCheckBox.
"""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import __version__

try:
    from app import APP_NAME
except ImportError:  # kontrak API: APP_NAME = "MBGStudio"
    APP_NAME = "MBGStudio"
from app.mbg import (
    OVERLAYS,
    RESOLUTIONS,
    SPEED_PRESETS,
    calc_loop_count,
    calc_total_duration,
)
from app.worker import ExportWorker
from app.ffmpeg_utils import (
    check_ffmpeg_available,
    check_output_disk_space,
    estimate_output_bytes,
    format_bytes_id,
    format_time,
    get_audio_info,
    get_image_info,
    no_window_kwargs,  # noqa: F401 - diimpor sesuai kontrak API core
)

# Durasi satu loop video (detik) dan bitrate audio playlist (kbps).
LOOP_SECONDS = 60
AUDIO_KBPS = 128

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg"}

STYLE = """
QWidget { font-family: "Segoe UI", sans-serif; font-size: 10pt; color: #e6e9ef; }
QMainWindow { background: #0e1015; }
QGroupBox {
    background: #171a21; border: 1px solid #262b36; border-radius: 16px;
    margin-top: 12px; padding: 18px; font-weight: 600; color: #f1f5f9;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #f8fafc; }
QLabel { color: #e6e9ef; }
QLabel#muted { color: #8b93a5; }
QLabel#title { font-size: 18pt; font-weight: 700; color: #ffffff; }
QLabel#subtitle { color: #8b93a5; font-size: 9pt; }
QLabel#bigPercent { font-size: 32pt; font-weight: 700; color: #22d3ee; }
QLabel#spinnerIcon { font-size: 28pt; font-weight: 700; color: #22d3ee; }
QLabel#statusBig { font-size: 13pt; font-weight: 700; color: #f8fafc; }
QLabel#stepActive {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #6366f1);
    color: white; font-weight: 700; border-radius: 8px; padding: 8px 10px;
}
QLabel#stepDone {
    background: #0f2a33; color: #2dd4bf; font-weight: 700;
    border: 1px solid #2dd4bf; border-radius: 8px; padding: 8px 10px;
}
QLabel#stepTodo {
    background: #1c2029; color: #8b93a5;
    border: 1px solid #262b36; border-radius: 8px; padding: 8px 10px;
}
QFrame#dropZone { background: #171a21; border: 2px dashed #22d3ee; border-radius: 12px; }
QFrame#appHeader { background: #171a21; border: none; border-bottom: 1px solid #2e3442; border-radius: 0; }
QFrame#stepperBar { background: #0e1015; border: none; border-bottom: 1px solid #262b36; border-radius: 0; }
QFrame#appFooter { background: #12161f; border: none; border-top: 1px solid #2e3442; border-radius: 0; }
QFrame#card { background: #171a21; border: 1px solid #262b36; border-radius: 12px; }
QPushButton {
    background: #1c2029; border: 1px solid #2e3442; border-radius: 8px;
    padding: 8px 16px; min-height: 34px; color: #67e8f9;
}
QPushButton:hover { background: #232833; border-color: #22d3ee; }
QPushButton:disabled { background: #171a21; border-color: #262b36; color: #5b6474; }
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #6366f1);
    border: 1px solid #0d9488; color: white;
    font-weight: 700; min-height: 40px;
}
QPushButton#primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #14b8a6, stop:1 #818cf8);
    border-color: #14b8a6;
}
QPushButton#primary:disabled {
    background: #2a2f3a; border: 1px solid #262b36; color: #5b6474;
}
QComboBox, QLineEdit {
    background: #0a0d12; border: 1px solid #2e3442; border-radius: 8px;
    padding: 6px 10px; min-height: 36px; color: #f1f5f9;
    selection-background-color: #0e7490; selection-color: white;
}
QComboBox:focus, QLineEdit:focus { border: 1px solid #22d3ee; }
QComboBox QAbstractItemView {
    background: #171a21; color: #e6e9ef; border: 1px solid #2e3442;
    selection-background-color: #0e7490;
}
QTableWidget {
    background: #171a21; border: 1px solid #262b36; border-radius: 12px;
    gridline-color: #262b36; alternate-background-color: #1c2029; color: #e6e9ef;
}
QTableWidget::item:selected { background: #0e7490; color: white; }
QHeaderView::section {
    background: #0a0d12; color: #aab2c0; font-weight: 600;
    border: none; border-bottom: 1px solid #262b36; padding: 8px;
}
QProgressBar {
    border: 1px solid #2e3442; border-radius: 10px; background: #0a0d12;
    text-align: center; min-height: 22px; color: #e6e9ef;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #14b8a6, stop:1 #6366f1);
    border-radius: 9px;
}
QTextEdit#logBox {
    background: #05070a; color: #22d3ee; border: 1px solid #262b36;
    font-family: "Consolas", monospace; font-size: 9pt; border-radius: 10px;
}
QScrollBar:vertical { background: #0a0d12; width: 12px; border: none; }
QScrollBar::handle:vertical { background: #2e3442; border-radius: 6px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #22d3ee; }
"""


# Frame ikon spinner (pola QuadVid v0.1.2): karakter lingkaran seperempat
# yang berganti lewat QTimer — tanpa file gambar/GIF eksternal, jadi tidak
# perlu di-bundle PyInstaller. Lebar widget dibuat tetap (fixed size)
# supaya layout tidak loncat saat karakternya berganti.
SPIN_FRAMES = ("◐", "◑", "◒", "◓")


class ModernDialog(QDialog):
    """Dialog notifikasi modern (pengganti QMessageBox), tema sama."""

    KINDS = {
        "success": ("✓", "#2dd4bf"),
        "warning": ("!", "#f59e0b"),
        "error": ("✕", "#ef4444"),
        "info": ("i", "#22d3ee"),
    }

    def __init__(self, parent, kind, title, message, secondary_text=None,
                 primary_text="OK"):
        super().__init__(parent)
        self.secondary_text = secondary_text
        self.secondary_clicked = False
        self.primary_text = primary_text
        symbol, color = self.KINDS.get(kind, self.KINDS["info"])
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedWidth(440)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background: #171a21; border: 1px solid #2e3442; border-radius: 16px; }"
            "QLabel#dialogTitle { font-size: 14pt; font-weight: 700; color: #ffffff; }"
            "QLabel#dialogMsg { color: #aab2c0; font-size: 10pt; }"
            "QPushButton#primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:0,"
            " stop:0 #0d9488, stop:1 #6366f1); border: 1px solid #0d9488;"
            " color: white; font-weight: 700; min-height: 40px; border-radius: 8px;"
            " padding: 8px 16px; }"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(12)
        icon = QLabel(symbol)
        icon.setAlignment(Qt.AlignCenter)
        icon.setFixedSize(64, 64)
        icon.setStyleSheet(
            f"background: {color}; color: #0e1015; font-size: 28pt; font-weight: 700;"
            " border-radius: 32px;"
        )
        icon_wrap = QHBoxLayout()
        icon_wrap.addStretch()
        icon_wrap.addWidget(icon)
        icon_wrap.addStretch()
        layout.addLayout(icon_wrap)
        title_label = QLabel(title)
        title_label.setObjectName("dialogTitle")
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)
        msg_label = QLabel(message)
        msg_label.setObjectName("dialogMsg")
        msg_label.setAlignment(Qt.AlignCenter)
        msg_label.setWordWrap(True)
        layout.addWidget(msg_label)
        btn_row = QHBoxLayout()
        if secondary_text:
            btn_secondary = QPushButton(secondary_text)
            btn_secondary.clicked.connect(self._on_secondary)
            btn_row.addWidget(btn_secondary, stretch=1)
        btn_ok = QPushButton(primary_text)
        btn_ok.setObjectName("primary")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok, stretch=1)
        layout.addLayout(btn_row)
        outer.addWidget(card)

    def _on_secondary(self):
        self.secondary_clicked = True
        self.accept()


def show_dialog(parent, kind, title, message, secondary_text=None,
                primary_text="OK"):
    """Tampilkan ModernDialog. Return True kalau tombol secondary ditekan.

    Untuk dialog konfirmasi tutup, primary diisi aksi aman ("Tetap di
    Aplikasi" / "Lanjutkan Export") dan secondary aksi tutup, jadi
    True = user memilih menutup.
    """
    dialog = ModernDialog(
        parent, kind, title, message, secondary_text,
        primary_text=primary_text,
    )
    dialog.exec()
    return dialog.secondary_clicked


def _combo(items, current=None, width=None):
    box = QComboBox()
    for item in items:
        if isinstance(item, tuple):
            box.addItem(item[0], item[1])
        else:
            box.addItem(str(item), item)
    if current is not None:
        idx = box.findData(current)
        if idx >= 0:
            box.setCurrentIndex(idx)
    if width:
        box.setFixedWidth(width)
    return box


def _combo_from(source, current=None, width=None):
    """Buat QComboBox dari konstanta core yang bentuknya bisa macam-macam.

    Menerima dict {key: {"label": ...} | "label"} atau list tuple/str.
    Label diambil dari dict["label"] kalau ada, kalau tidak dari key-nya.
    """
    items = []
    if isinstance(source, dict):
        for key, val in source.items():
            if isinstance(val, dict):
                label = val.get("label") or val.get("name") or str(key)
            else:
                label = str(val)
            items.append((label, key))
    else:
        for item in source:
            if isinstance(item, tuple):
                items.append(item)
            else:
                items.append((str(item), item))
    return _combo(items, current=current, width=width)


def _video_kbps_for(res_key) -> int:
    """Bitrate video (kbps) untuk perkiraan ukuran file.

    500 untuk 720p, 1000 untuk 1080p. Kalau konstanta RESOLUTIONS
    menyimpan video_kbps/bitrate_kbps sendiri, pakai itu.
    """
    if isinstance(RESOLUTIONS, dict):
        cfg = RESOLUTIONS.get(res_key)
        if isinstance(cfg, dict):
            for key in ("video_kbps", "bitrate_kbps", "kbps"):
                if cfg.get(key):
                    return int(cfg[key])
            height = cfg.get("height")
            if height and int(height) >= 1080:
                return 1000
    key = str(res_key).lower()
    if "1080" in key or "fhd" in key:
        return 1000
    return 500


def _estimate_bytes(total_seconds: float, res_key) -> int:
    """Perkiraan ukuran file hasil (byte): video + audio 128k.

    estimate_output_bytes(total, video_kbps) dari core SUDAH
    menambahkan audio 128k sendiri (parameter audio_kbps), jadi
    di sini hanya kirim bitrate video — jangan tambah AUDIO_KBPS
    lagi, kalau tidak perkiraan kelebihan 128 kbps.
    """
    kbps = _video_kbps_for(res_key)
    try:
        return int(estimate_output_bytes(total_seconds, kbps))
    except TypeError:
        return int(estimate_output_bytes(total_seconds))


class MainWindow(QMainWindow):
    STEPS = ["1. Gambar Master", "2. Musik", "3. Efek", "4. Lokasi Simpan", "5. Proses"]

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{__version__} - Musik Background Gambar")
        self.resize(1080, 700)
        self.setMinimumSize(960, 540)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)

        self.image_path: Path | None = None
        self.image_info: dict = {}
        # Daftar lagu: list dict {"path": str, "duration": float, "name": str}
        self.tracks: list[dict] = []
        self.worker: ExportWorker | None = None
        self._export_start = 0.0
        self._last_speed = ""
        self._last_pct = 0
        self.current_page = 0
        self._spin_timer = QTimer(self)
        self._spin_timer.timeout.connect(self._tick_spinner)
        self._spin_dots = 0
        self._spin_frame = 0

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # HEADER
        header = QFrame()
        header.setObjectName("appHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 12, 16, 12)
        header_layout.setSpacing(14)
        title_box = QVBoxLayout()
        title_box.setSpacing(4)
        title = QLabel(APP_NAME)
        title.setObjectName("title")
        title_box.addWidget(title)
        subtitle = QLabel(
            f"1 gambar + musik jadi video panjang  •  720p / FHD 30fps  •  v{__version__}"
        )
        subtitle.setObjectName("subtitle")
        title_box.addWidget(subtitle)
        header_layout.addLayout(title_box, stretch=1)
        layout.addWidget(header)

        # STEPPER
        stepper_bar = QFrame()
        stepper_bar.setObjectName("stepperBar")
        stepper_layout = QHBoxLayout(stepper_bar)
        stepper_layout.setContentsMargins(16, 10, 16, 10)
        stepper_layout.setSpacing(6)
        self.step_labels: list[QLabel] = []
        for i, name in enumerate(self.STEPS):
            lab = QLabel(name)
            lab.setObjectName("stepTodo")
            lab.setAlignment(Qt.AlignCenter)
            self.step_labels.append(lab)
            stepper_layout.addWidget(lab, stretch=1)
            if i < len(self.STEPS) - 1:
                arrow = QLabel("›")
                arrow.setObjectName("muted")
                stepper_layout.addWidget(arrow)
        layout.addWidget(stepper_bar)

        # BODY
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 14, 16, 14)
        body_layout.setSpacing(12)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_page1())
        self.stack.addWidget(self._build_page2())
        self.stack.addWidget(self._build_page3())
        self.stack.addWidget(self._build_page4())
        self.stack.addWidget(self._build_page5())
        body_layout.addWidget(self.stack, stretch=1)
        layout.addWidget(body, stretch=1)

        # FOOTER
        footer = QFrame()
        footer.setObjectName("appFooter")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(16, 12, 16, 12)
        footer_layout.setSpacing(8)
        nav = QHBoxLayout()
        self.btn_back = QPushButton("‹  Kembali")
        self.btn_back.clicked.connect(self._go_back)
        self.btn_next = QPushButton("Lanjut  ›")
        self.btn_next.setObjectName("primary")
        self.btn_next.clicked.connect(self._go_next)
        nav.addWidget(self.btn_back)
        nav.addStretch()
        nav.addWidget(self.btn_next)
        footer_layout.addLayout(nav)
        layout.addWidget(footer)

        self._go_to_page(0)
        # MainWindow.__init__ harus aman tanpa ffmpeg: cek di akhir,
        # log warning + dialog saja (pola QuadVid).
        ok, msg = check_ffmpeg_available()
        if ok:
            self._log(f"ffmpeg OK: {msg}")
        else:
            self._log(f"PERINGATAN: {msg}")
            self._show_dialog(
                "warning", "ffmpeg tidak ditemukan",
                "ffmpeg tidak ditemukan di komputer ini.\n\n"
                "Aplikasi butuh ffmpeg untuk membuat video MBGStudio.",
            )

    # ---------- Halaman 1: Gambar Master ----------
    def _build_page1(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        drop = QFrame()
        drop.setObjectName("dropZone")
        drop.setMinimumHeight(160)
        drop_layout = QVBoxLayout(drop)
        drop_layout.setContentsMargins(20, 20, 20, 20)
        drop_hint = QLabel("Seret file gambar ke sini")
        drop_hint.setStyleSheet("font-size: 14pt; font-weight: 700; color: #f8fafc;")
        drop_hint.setAlignment(Qt.AlignCenter)
        drop_sub = QLabel("PNG, JPG, JPEG, BMP, WEBP  •  gambar ini jadi latar video")
        drop_sub.setObjectName("muted")
        drop_sub.setAlignment(Qt.AlignCenter)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_file = QPushButton("Pilih Gambar...")
        btn_file.setObjectName("primary")
        btn_file.setFixedWidth(200)
        btn_file.clicked.connect(self.pick_file)
        btn_row.addWidget(btn_file)
        btn_row.addStretch()
        drop_layout.addWidget(drop_hint)
        drop_layout.addWidget(drop_sub)
        drop_layout.addLayout(btn_row)
        layout.addWidget(drop)

        # Dua kolom setelah gambar dipilih (v0.1.1 — sebelumnya
        # preview + info numpuk vertikal): kiri kartu info +
        # resolusi output, kanan preview gambar.
        self.page1_columns = QWidget()
        columns = QHBoxLayout(self.page1_columns)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(16)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(14)
        # v0.1.3 — stretch di ATAS juga (sebelumnya cuma di bawah):
        # blok kiri terpusat vertikal terhadap preview kanan yang
        # jauh lebih tinggi, bukan menempel di atas.
        left_layout.addStretch()
        self.meta_box = QGroupBox("Info gambar master")
        # v0.1.3 — SATU QFormLayout supaya semua nilai sejajar rapi
        # dalam satu kolom. Sebelumnya tiap baris QHBoxLayout
        # sendiri: label yang lebarnya beda membuat nilai mulai di
        # posisi x yang beda (zigzag, kesan tidak rapi).
        meta_layout = QFormLayout(self.meta_box)
        meta_layout.setContentsMargins(12, 8, 12, 12)
        meta_layout.setHorizontalSpacing(10)
        meta_layout.setVerticalSpacing(6)
        # Peluk konten, jangan meregang vertikal (kotak terasa kosong
        # di bagian bawah kalau meregang mengikuti preview).
        self.meta_box.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.meta_values: dict[str, QLabel] = {}
        fields = [
            ("Nama file", "name"), ("Resolusi", "resolution"),
            ("Ukuran file", "size"),
        ]
        for label, key in fields:
            val = QLabel("-")
            val.setStyleSheet("font-weight: 600; color: #f8fafc;")
            val.setWordWrap(True)
            meta_layout.addRow(f"{label}:", val)
            self.meta_values[key] = val
        left_layout.addWidget(self.meta_box)

        res_row = QHBoxLayout()
        res_row.addWidget(QLabel("Resolusi output:"))
        self.resolution_combo = _combo_from(RESOLUTIONS, current="720p", width=220)
        res_row.addWidget(self.resolution_combo)
        res_row.addStretch()
        left_layout.addLayout(res_row)
        res_hint = QLabel("720p default — file lebih kecil, render lebih cepat.")
        res_hint.setObjectName("muted")
        res_hint.setWordWrap(True)
        left_layout.addWidget(res_hint)
        left_layout.addStretch()
        columns.addWidget(left, stretch=1)

        # Preview gambar (lebar ~520, jaga rasio, smooth).
        self.image_preview = QLabel()
        self.image_preview.setAlignment(Qt.AlignCenter)
        columns.addWidget(self.image_preview, stretch=1,
                          alignment=Qt.AlignTop)

        self.page1_columns.setVisible(False)
        layout.addWidget(self.page1_columns)
        layout.addStretch()
        return page

    def _update_page1_columns(self):
        """Tampilkan/sembunyikan dua kolom halaman 1.

        Kolom (info + preview) hanya tampil kalau sudah ada gambar
        yang dipilih; kalau belum, halaman 1 cuma drop zone.
        """
        self.page1_columns.setVisible(bool(self.image_path))

    def _update_meta(self):
        if not self.image_path or not self.image_info:
            self._update_page1_columns()
            return
        info = self.image_info
        size_mb = self.image_path.stat().st_size / 1024 / 1024
        width = info.get("width")
        height = info.get("height")
        values = {
            "name": self.image_path.name,
            "resolution": f"{width}x{height}" if width and height else "-",
            "size": f"{size_mb:.1f} MB",
        }
        for key, text in values.items():
            self.meta_values[key].setText(text)
        self._update_page1_columns()

    def _update_preview(self):
        if not self.image_path:
            self.image_preview.clear()
            self._update_page1_columns()
            return
        pixmap = QPixmap(str(self.image_path))
        if pixmap.isNull():
            self.image_preview.clear()
            self._update_page1_columns()
            return
        scaled = pixmap.scaledToWidth(520, Qt.SmoothTransformation)
        self.image_preview.setPixmap(scaled)
        self.image_preview.setVisible(True)
        self._update_page1_columns()

    def set_image_file(self, path: Path):
        if not path.exists():
            self._show_dialog("warning", "File tidak ada", str(path))
            return
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self._show_dialog(
                "warning", "Bukan gambar yang valid",
                f"File ini tidak bisa dibuka sebagai gambar:\n{path}",
            )
            return
        self.image_path = path
        try:
            self.image_info = get_image_info(path) or {}
        except Exception:  # noqa: BLE001 - info gagal dibaca, preview tetap jalan
            self.image_info = {
                "width": pixmap.width(), "height": pixmap.height(),
            }
        self._update_preview()
        self._update_meta()
        width = self.image_info.get("width", pixmap.width())
        height = self.image_info.get("height", pixmap.height())
        self._log(f"Dibuka gambar: {path} ({width}x{height})")

    # ---------- Halaman 2: Musik ----------
    def _build_page2(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)

        top = QHBoxLayout()
        btn_add = QPushButton("Tambah Musik...")
        btn_add.setObjectName("primary")
        btn_add.setFixedWidth(200)
        btn_add.clicked.connect(lambda: self._add_music_files())
        top.addWidget(btn_add)
        top.addSpacing(12)
        top.addWidget(QLabel("Urutan putar:"))
        self.mode_combo = _combo(
            [("Urut — sesuai daftar", "urut"), ("Acak", "acak")],
            current="urut", width=220,
        )
        top.addWidget(self.mode_combo)
        top.addStretch()
        layout.addLayout(top)

        hint = QLabel(
            "Musik diputar penuh (playlist utuh) — video loop 1 menit "
            "diulang sepanjang total durasi musik."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.music_table = QTableWidget(0, 3)
        self.music_table.setHorizontalHeaderLabels(["No", "Nama File", "Durasi"])
        self.music_table.setAlternatingRowColors(True)
        self.music_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.music_table.verticalHeader().setVisible(False)
        self.music_table.verticalHeader().setDefaultSectionSize(36)
        header = self.music_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        self.music_table.setColumnWidth(0, 56)
        self.music_table.setColumnWidth(2, 120)
        layout.addWidget(self.music_table, stretch=1)

        btns = QHBoxLayout()
        self.btn_up = QPushButton("Naik")
        self.btn_up.clicked.connect(lambda: self._move_track(-1))
        self.btn_down = QPushButton("Turun")
        self.btn_down.clicked.connect(lambda: self._move_track(1))
        self.btn_delete = QPushButton("Hapus")
        self.btn_delete.clicked.connect(self._delete_track)
        for btn in (self.btn_up, self.btn_down, self.btn_delete):
            btns.addWidget(btn)
        btns.addStretch()
        self.music_status = QLabel("Belum ada lagu. Klik \"Tambah Musik...\"")
        self.music_status.setObjectName("muted")
        btns.addWidget(self.music_status)
        layout.addLayout(btns)
        return page

    def _fill_music_table(self):
        self.music_table.blockSignals(True)
        self.music_table.setRowCount(len(self.tracks))
        for i, track in enumerate(self.tracks):
            self.music_table.setItem(i, 0, QTableWidgetItem(str(i + 1)))
            self.music_table.setItem(
                i, 1, QTableWidgetItem(track.get("name") or Path(track["path"]).name)
            )
            self.music_table.setItem(
                i, 2, QTableWidgetItem(format_time(track.get("duration", 0.0)))
            )
        self.music_table.blockSignals(False)

    def _update_music_status(self):
        if not self.tracks:
            self.music_status.setText("Belum ada lagu. Klik \"Tambah Musik...\"")
            return
        total = calc_total_duration(self.tracks)
        self.music_status.setText(
            f"Total: {len(self.tracks)} lagu • {format_time(total)}"
        )

    def _add_music_files(self, paths=None):
        if paths is None:
            files, _ = QFileDialog.getOpenFileNames(
                self, "Pilih file musik",
                "", "Audio (*.mp3 *.wav *.flac *.m4a *.ogg)",
            )
            paths = [Path(f) for f in files]
        added = 0
        for path in paths:
            try:
                info = get_audio_info(path)
            except Exception as exc:  # noqa: BLE001 - file rusak, skip
                self._show_dialog(
                    "warning", "Gagal membaca lagu",
                    f"File ini dilewati karena tidak bisa dibaca:\n{path}\n\n{exc}",
                )
                continue
            duration = (info or {}).get("duration")
            if not duration:
                self._show_dialog(
                    "warning", "Gagal membaca lagu",
                    f"File ini dilewati karena durasinya tidak terbaca:\n{path}",
                )
                continue
            self.tracks.append({
                "path": str(path),
                "duration": float(duration),
                "name": path.name,
            })
            added += 1
        if added:
            self._fill_music_table()
            self._update_music_status()
            self._log(f"Ditambah {added} lagu (total {len(self.tracks)}).")

    def _selected_track_row(self) -> int:
        row = self.music_table.currentRow()
        if row < 0:
            self._show_dialog("warning", "Belum ada baris dipilih", "Klik dulu baris lagunya.")
        return row

    def _move_track(self, delta: int):
        row = self._selected_track_row()
        if row < 0:
            return
        target = row + delta
        if target < 0 or target >= len(self.tracks):
            return
        self.tracks[row], self.tracks[target] = self.tracks[target], self.tracks[row]
        self._fill_music_table()
        self.music_table.selectRow(target)
        self._update_music_status()

    def _delete_track(self):
        row = self._selected_track_row()
        if row < 0:
            return
        del self.tracks[row]
        self._fill_music_table()
        self._update_music_status()
        self._log("1 lagu dihapus dari daftar.")

    # ---------- Halaman 3: Efek ----------
    def _build_page3(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        box = QGroupBox("Efek visual")
        box_layout = QVBoxLayout(box)
        box_layout.setSpacing(14)

        overlay_row = QHBoxLayout()
        overlay_row.addWidget(QLabel("Overlay:"))
        self.overlay_combo = _combo_from(OVERLAYS, current="tanpa", width=220)
        overlay_row.addWidget(self.overlay_combo)
        overlay_row.addStretch()
        box_layout.addLayout(overlay_row)

        self.spectrum_check = QCheckBox("Tampilkan spectrum audio")
        self.spectrum_check.setChecked(True)
        box_layout.addWidget(self.spectrum_check)

        self.zoom_check = QCheckBox("Zoom pelan (ping-pong, halus di sambungan)")
        self.zoom_check.setChecked(True)
        box_layout.addWidget(self.zoom_check)

        note = QLabel(
            "Spectrum dalam loop bersifat dekoratif dan mengulang tiap menit — "
            "spectrum tidak mengikuti musik setelah menit pertama."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        box_layout.addWidget(note)
        layout.addWidget(box)
        layout.addStretch()
        return page

    # ---------- Halaman 4: Lokasi Simpan ----------
    def _build_page4(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        box = QGroupBox("Lokasi penyimpanan")
        box_layout = QVBoxLayout(box)
        box_layout.setSpacing(12)
        box_layout.addWidget(QLabel("Folder output:"))
        out_row = QHBoxLayout()
        # Default sengaja kosong: user yang pilih sendiri foldernya, supaya
        # tidak lupa hasil export-nya tersimpan di mana (pola AudioSplitter).
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Belum dipilih – klik Pilih... untuk memilih folder")
        out_row.addWidget(self.output_edit, stretch=1)
        btn_out = QPushButton("Pilih...")
        btn_out.setFixedWidth(90)
        btn_out.clicked.connect(self.pick_output_dir)
        out_row.addWidget(btn_out)
        box_layout.addLayout(out_row)

        # Kecepatan export: Cepat H.264 default.
        speed_row = QHBoxLayout()
        speed_row.addWidget(QLabel("Kecepatan export:"))
        self.speed_combo = _combo_from(SPEED_PRESETS, current="cepat")
        speed_row.addWidget(self.speed_combo, stretch=1)
        box_layout.addLayout(speed_row)
        layout.addWidget(box)

        self.summary_box = QGroupBox("Ringkasan")
        summary_layout = QVBoxLayout(self.summary_box)
        self.summary_label = QLabel("-")
        self.summary_label.setWordWrap(True)
        summary_layout.addWidget(self.summary_label)
        layout.addWidget(self.summary_box)
        layout.addStretch()
        return page

    def _refresh_page4(self):
        if not self.image_path or not self.tracks:
            self.summary_label.setText("Belum ada gambar / lagu.")
            return
        total = calc_total_duration(self.tracks)
        resolution = self.resolution_combo.currentData()
        loops = calc_loop_count(total, LOOP_SECONDS)
        needed = _estimate_bytes(total, resolution)
        speed_cfg = SPEED_PRESETS.get(self.speed_combo.currentData(), {})
        speed_label = (
            speed_cfg.get("label") if isinstance(speed_cfg, dict)
            else str(speed_cfg)
        )
        self.summary_label.setText(
            f"Gambar: {self.image_path.name}\n"
            f"Musik: {len(self.tracks)} lagu • total {format_time(total)}\n"
            f"Pengulangan loop: {loops}x video 1 menit\n"
            f"Durasi hasil: {format_time(total)}\n"
            f"Export: {resolution} 30fps, {speed_label}, AAC 128k\n"
            f"Perkiraan ukuran file: {format_bytes_id(needed)}"
        )

    # ---------- Halaman 5: Proses ----------
    def _build_page5(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setSpacing(14)

        left_box = QGroupBox("Export")
        left_layout = QVBoxLayout(left_box)
        left_layout.setSpacing(12)
        self.status_big = QLabel("Siap export video MBGStudio")
        self.status_big.setObjectName("statusBig")
        self.status_big.setAlignment(Qt.AlignCenter)
        left_layout.addWidget(self.status_big)
        self.spinner_label = QLabel("")
        self.spinner_label.setAlignment(Qt.AlignCenter)
        self.spinner_label.setObjectName("muted")
        left_layout.addWidget(self.spinner_label)
        # Persen/progress TIDAK ditampilkan sebelum export ditekan
        # (pola QuadVid v0.1.2). Ikon spinner ada di LUAR (di samping
        # kiri) angka persen, dalam satu baris terpusat.
        percent_row = QHBoxLayout()
        percent_row.setSpacing(12)
        percent_row.addStretch()
        self.spinner_icon = QLabel("")
        self.spinner_icon.setObjectName("spinnerIcon")
        self.spinner_icon.setAlignment(Qt.AlignCenter)
        self.spinner_icon.setFixedSize(40, 56)
        self.spinner_icon.setVisible(False)
        percent_row.addWidget(self.spinner_icon)
        self.percent_label = QLabel("")
        self.percent_label.setObjectName("bigPercent")
        self.percent_label.setAlignment(Qt.AlignCenter)
        self.percent_label.setVisible(False)
        percent_row.addWidget(self.percent_label)
        percent_row.addStretch()
        left_layout.addLayout(percent_row)
        self.big_progress = QProgressBar()
        self.big_progress.setFixedHeight(22)
        self.big_progress.setRange(0, 100)
        self.big_progress.setValue(0)
        self.big_progress.setVisible(False)
        left_layout.addWidget(self.big_progress)
        self.speed_label = QLabel("")
        self.speed_label.setAlignment(Qt.AlignCenter)
        self.speed_label.setObjectName("muted")
        self.speed_label.setWordWrap(True)
        left_layout.addWidget(self.speed_label)
        self.current_file_label = QLabel("")
        self.current_file_label.setAlignment(Qt.AlignCenter)
        self.current_file_label.setObjectName("muted")
        self.current_file_label.setWordWrap(True)
        left_layout.addWidget(self.current_file_label)
        self.btn_start_export = QPushButton("Mulai Export")
        self.btn_start_export.setObjectName("primary")
        self.btn_start_export.setMinimumHeight(44)
        self.btn_start_export.clicked.connect(self.export_video)
        left_layout.addWidget(self.btn_start_export)
        self.btn_cancel_export = QPushButton("Batalkan Export")
        self.btn_cancel_export.setMinimumHeight(40)
        self.btn_cancel_export.setEnabled(False)
        self.btn_cancel_export.clicked.connect(self._cancel_export)
        left_layout.addWidget(self.btn_cancel_export)
        row = QHBoxLayout()
        self.btn_open_folder = QPushButton("Buka Folder Hasil")
        self.btn_open_folder.setEnabled(False)
        self.btn_open_folder.clicked.connect(self._open_output_folder)
        self.btn_again = QPushButton("Edit Video Lain")
        self.btn_again.clicked.connect(self._reset_wizard)
        row.addWidget(self.btn_open_folder, stretch=1)
        row.addWidget(self.btn_again, stretch=1)
        left_layout.addLayout(row)
        left_layout.addStretch()
        layout.addWidget(left_box, stretch=3)

        right_box = QGroupBox("Log")
        right_layout = QVBoxLayout(right_box)
        self.log = QTextEdit()
        self.log.setObjectName("logBox")
        self.log.setReadOnly(True)
        right_layout.addWidget(self.log, stretch=1)
        layout.addWidget(right_box, stretch=2)
        return page

    def _set_page5_idle(self):
        """Kembalikan halaman 5 ke state idle (pola _set_page4_idle QuadVid).

        Persen dikosongkan + disembunyikan, progress bar disembunyikan,
        spinner dan speed dikosongkan. Status dan ringkasan file TIDAK
        disentuh di sini — pemanggil yang mengaturnya.
        """
        self.percent_label.setText("")
        self.percent_label.setVisible(False)
        self.big_progress.setValue(0)
        self.big_progress.setVisible(False)
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        self._spin_frame = 0
        self.spinner_label.setText("")
        self.speed_label.setText("")
        self.btn_cancel_export.setEnabled(False)

    def _refresh_page5_summary(self):
        # Kalau export sedang jalan, jangan reset tampilannya — persen
        # dan progress bar harus tetap terlihat selama export.
        if self.worker is not None and self.worker.isRunning():
            return
        if not self.image_path or not self.tracks:
            self.status_big.setText("Belum ada gambar / lagu")
            self.current_file_label.setText(
                "Kembali ke halaman 1 dan 2 untuk memilih gambar dan musik."
            )
            self.btn_start_export.setEnabled(False)
            self._set_page5_idle()
            return
        self.btn_start_export.setEnabled(True)
        total = calc_total_duration(self.tracks)
        resolution = self.resolution_combo.currentData()
        speed_cfg = SPEED_PRESETS.get(self.speed_combo.currentData(), {})
        speed_label = (
            speed_cfg.get("label") if isinstance(speed_cfg, dict)
            else str(speed_cfg)
        )
        self.status_big.setText("Siap export video MBGStudio")
        self.current_file_label.setText(
            f"Durasi hasil {format_time(total)}  •  {resolution}  •  "
            f"{speed_label}  •  ke {self.output_edit.text()}"
        )
        # Masuk halaman 5 tanpa export yang jalan = idle, jadi jangan
        # biarkan sisa 100% / 0% dari export sebelumnya nyangkut.
        self._set_page5_idle()

    # ---------- Navigasi wizard ----------
    def _go_to_page(self, index):
        self.current_page = index
        self.stack.setCurrentIndex(index)
        for i, lab in enumerate(self.step_labels):
            if i < index:
                lab.setObjectName("stepDone")
                lab.setText(f"✓ {self.STEPS[i]}")
            elif i == index:
                lab.setObjectName("stepActive")
                lab.setText(self.STEPS[i])
            else:
                lab.setObjectName("stepTodo")
                lab.setText(self.STEPS[i])
            lab.setStyleSheet("")
        self.btn_back.setEnabled(index > 0)
        self.btn_next.setVisible(index < 4)
        self.btn_next.setText("Lanjut  ›" if index < 3 else "Ke Proses  ›")
        if index == 3:
            self._refresh_page4()
        if index == 4:
            self._refresh_page5_summary()

    def _go_back(self):
        if self.current_page > 0:
            self._go_to_page(self.current_page - 1)

    def _go_next(self):
        if self.current_page == 0 and not self.image_path:
            self._show_dialog("warning", "Belum ada gambar", "Pilih gambar dulu di halaman 1.")
            return
        if self.current_page == 1 and not self.tracks:
            self._show_dialog(
                "warning", "Belum ada lagu",
                "Tambah minimal 1 lagu dulu di halaman 2.",
            )
            return
        if self.current_page == 3 and not self.output_edit.text().strip():
            self._show_dialog("warning", "Folder output kosong", "Pilih folder output dulu.")
            return
        if self.current_page < 4:
            self._go_to_page(self.current_page + 1)

    def _confirm_close(self, title, message, stay_text, close_text):
        """Dialog konfirmasi tutup (pola QuadVid v0.1.4). Return True = user memilih tutup.

        Tombol utama (default, gradasi, ditekan kalau Enter) adalah aksi
        AMAN — tetap di aplikasi / lanjutkan export. Tombol kedua adalah
        aksi tutup.
        """
        return self._show_dialog(
            "warning", title, message,
            secondary_text=close_text, primary_text=stay_text,
        )

    def closeEvent(self, event):
        """Tutup aplikasi: tanya dulu, lalu tutup dengan bersih (pola QuadVid v0.1.4).

        - export sedang berjalan -> dialog peringatan (tutup akan
          membatalkan export + mematikan ffmpeg);
        - ada gambar ATAU lagu tapi tidak export -> dialog ringan
          (pengaturan yang belum diexport akan hilang);
        - masih kosong -> tutup langsung, tanpa dialog.
        Setelah user mengiyakan tutup saat export berjalan: stop spinner,
        matikan worker + ffmpeg-nya, tunggu sebentar, baru terima close —
        supaya tidak ada ffmpeg.exe yatim yang terus meng-encode.
        """
        worker = getattr(self, "worker", None)
        exporting = worker is not None and worker.isRunning()
        if exporting:
            if not self._confirm_close(
                "Export sedang berjalan",
                "Menutup aplikasi akan membatalkan export dan mematikan "
                "ffmpeg. Yakin mau menutup?",
                "Lanjutkan Export", "Tutup & Batalkan Export",
            ):
                event.ignore()
                return
        elif getattr(self, "image_path", None) is not None or getattr(self, "tracks", None):
            if not self._confirm_close(
                "Tutup MBGStudio?",
                "Pengaturan yang belum diexport akan hilang.",
                "Tetap di Aplikasi", "Tutup Aplikasi",
            ):
                event.ignore()
                return
        try:
            self._spin_timer.stop()
        except Exception:
            pass
        if exporting:
            worker.stop()
            worker.wait(5000)
        event.accept()

    def _cancel_export(self):
        """Batalkan export yang sedang berjalan (pola QuadVid v0.1.3)."""
        worker = getattr(self, "worker", None)
        if worker is None or not worker.isRunning():
            return
        self.btn_cancel_export.setEnabled(False)
        self.status_big.setText("Membatalkan...")
        worker.stop()

    def _on_export_cancelled(self):
        self._spin_timer.stop()
        self.spinner_label.setText("")
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        self.speed_label.setText("")
        self.status_big.setText("Export dibatalkan")
        self.current_file_label.setText("Export dibatalkan oleh pengguna.")
        self.btn_start_export.setEnabled(True)
        self.btn_cancel_export.setEnabled(False)
        self._log("Export dibatalkan oleh pengguna.")

    def _reset_wizard(self):
        self.image_path = None
        self.image_info = {}
        self.tracks = []
        self.music_table.setRowCount(0)
        self._update_music_status()
        self.image_preview.clear()
        self.image_preview.setVisible(False)
        self._spin_timer.stop()
        self._set_page5_idle()
        self._export_start = 0.0
        self._last_speed = ""
        self._last_pct = 0
        self.status_big.setText("Siap export video MBGStudio")
        self.btn_open_folder.setEnabled(False)
        self.btn_start_export.setEnabled(True)
        self._update_meta()
        self._go_to_page(0)

    # ---------- drag & drop ----------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if not urls:
            return
        image_paths = []
        audio_paths = []
        for url in urls:
            path = Path(url.toLocalFile())
            suffix = path.suffix.lower()
            if suffix in IMAGE_EXTS:
                image_paths.append(path)
            elif suffix in AUDIO_EXTS:
                audio_paths.append(path)
        # Gambar pertama yang di-drop jadi gambar master.
        if image_paths:
            self.set_image_file(image_paths[0])
        if audio_paths:
            self._add_music_files(audio_paths)

    # ---------- helpers ----------
    def _show_dialog(self, kind, title, message, secondary_text=None,
                     primary_text="OK"):
        return show_dialog(
            self, kind, title, message, secondary_text,
            primary_text=primary_text,
        )

    def _log(self, text: str):
        self.log.append(text)

    def _tick_spinner(self):
        self._spin_dots = (self._spin_dots + 1) % 4
        self.spinner_label.setText("Memproses" + "." * self._spin_dots)
        self._spin_frame = (self._spin_frame + 1) % len(SPIN_FRAMES)
        self.spinner_icon.setText(SPIN_FRAMES[self._spin_frame])

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Pilih gambar master",
            "", "Gambar (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if path:
            self.set_image_file(Path(path))

    def pick_output_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Pilih folder output")
        if path:
            self.output_edit.setText(path)
            self._refresh_page4()

    def _open_output_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        if not self.output_edit.text().strip():
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.output_edit.text()))

    def export_video(self):
        if not self.image_path:
            self._show_dialog("warning", "Belum ada gambar", "Pilih gambar dulu di halaman 1.")
            return
        if not self.tracks:
            self._show_dialog("warning", "Belum ada lagu", "Tambah minimal 1 lagu dulu di halaman 2.")
            return
        output_dir = self.output_edit.text().strip()
        if not output_dir:
            self._show_dialog(
                "warning", "Folder output belum dipilih",
                "Pilih dulu folder penyimpanannya, supaya hasil export-nya "
                "tidak hilang entah di mana.",
            )
            return
        total = calc_total_duration(self.tracks)
        resolution = self.resolution_combo.currentData()
        speed = self.speed_combo.currentData()
        # Cek ruang disk SEBELUM export (pola QuadVid v0.1.5).
        needed = _estimate_bytes(total, resolution)
        disk_ok, free_bytes, _need = check_output_disk_space(output_dir, needed)
        if not disk_ok:
            drive = Path(output_dir).drive or output_dir
            self._show_dialog(
                "warning", "Ruang disk tidak cukup",
                f"Ruang kosong di {drive} hanya {format_bytes_id(free_bytes)}, "
                f"sementara perkiraan file hasil ~{format_bytes_id(needed)}.\n\n"
                "Kosongkan ruang dulu atau pilih folder output di drive lain.",
            )
            return
        stem = self.image_path.stem
        safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in stem)
        output_path = Path(output_dir) / f"{safe}_mbg_{resolution}.mp4"

        self._go_to_page(4)
        self.status_big.setText("Mengexport...")
        self.spinner_label.setText("Memproses")
        self._spin_frame = 0
        self.spinner_icon.setText(SPIN_FRAMES[0])
        self.spinner_icon.setVisible(True)
        self._spin_timer.start(150)
        self.big_progress.setValue(0)
        self.big_progress.setVisible(True)
        self.percent_label.setText("0%")
        self.percent_label.setVisible(True)
        self.speed_label.setText("")
        self._export_start = time.monotonic()
        self._last_speed = ""
        self._last_pct = 0
        self.btn_start_export.setEnabled(False)
        self.btn_open_folder.setEnabled(False)
        self.btn_cancel_export.setEnabled(True)
        self.worker = ExportWorker(
            self.image_path, list(self.tracks), total,
            order=self.mode_combo.currentData(),
            resolution=resolution,
            speed=speed,
            overlay=self.overlay_combo.currentData(),
            spectrum=self.spectrum_check.isChecked(),
            zoom=self.zoom_check.isChecked(),
            output_path=str(output_path),
            loop_seconds=LOOP_SECONDS,
        )
        self.worker.progress.connect(self._on_export_progress)
        self.worker.speed_updated.connect(self._on_export_speed)
        self.worker.finished_ok.connect(self._on_export_done)
        self.worker.failed.connect(self._on_export_failed)
        self.worker.cancelled.connect(self._on_export_cancelled)
        self.worker.start()
        speed_cfg = SPEED_PRESETS.get(speed, {})
        speed_label = (
            speed_cfg.get("label") if isinstance(speed_cfg, dict)
            else str(speed_cfg)
        )
        self._log(
            f"Mengexport {len(self.tracks)} lagu ({format_time(total)}), "
            f"loop {calc_loop_count(total, LOOP_SECONDS)}x, "
            f"ke {output_path} ... [{speed_label}]"
        )

    def _update_speed_eta_label(self):
        """Tampilkan 'Kecepatan 1,2x • Perkiraan selesai ~12 menit lagi'.

        ETA dari persen + waktu berjalan: sisa = elapsed/pct*(100-pct).
        Kalau belum ada persen/speed, label dikosongkan.
        """
        if not self._export_start or self._last_pct <= 0:
            if self._last_speed:
                self.speed_label.setText(
                    f"Kecepatan {self._last_speed.replace('.', ',')}"
                )
            return
        elapsed = time.monotonic() - self._export_start
        remaining = elapsed / self._last_pct * (100 - self._last_pct)
        if remaining >= 60:
            eta = f"~{int(remaining // 60)} menit lagi"
        else:
            eta = f"~{int(remaining)} detik lagi"
        speed_txt = (
            f"Kecepatan {self._last_speed.replace('.', ',')} • "
            if self._last_speed else ""
        )
        self.speed_label.setText(f"{speed_txt}Perkiraan selesai {eta}")

    def _on_export_speed(self, value):
        self._last_speed = value
        self._update_speed_eta_label()

    def _on_export_progress(self, pct):
        self._last_pct = pct
        self.big_progress.setVisible(True)
        self.big_progress.setValue(pct)
        self.percent_label.setVisible(True)
        self.percent_label.setText(f"{pct}%")
        self._update_speed_eta_label()

    def _on_export_done(self, result):
        self._spin_timer.stop()
        self.spinner_label.setText("")
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        self.big_progress.setVisible(True)
        self.big_progress.setValue(100)
        self.percent_label.setVisible(True)
        self.percent_label.setText("100%")
        self.speed_label.setText("")
        self.status_big.setText("Selesai! Video berhasil dibuat.")
        self.current_file_label.setText(f"Disimpan di: {self.output_edit.text()}")
        self.btn_open_folder.setEnabled(True)
        self.btn_start_export.setEnabled(True)
        self.btn_cancel_export.setEnabled(False)
        self._log(f"Selesai! File berhasil dibuat: {result}")
        if self._show_dialog(
            "success", "Selesai",
            f"Berhasil export video ke:\n{self.output_edit.text()}",
            secondary_text="Buka Folder",
        ):
            self._open_output_folder()

    def _on_export_failed(self, msg):
        self._spin_timer.stop()
        self.spinner_label.setText("")
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        self.big_progress.setVisible(True)
        self.percent_label.setVisible(True)
        self.speed_label.setText("")
        self.status_big.setText("Export gagal")
        self.current_file_label.setText(msg)
        self.btn_start_export.setEnabled(True)
        self.btn_cancel_export.setEnabled(False)
        self._log(f"Gagal: {msg}")
        self._show_dialog("error", "Export gagal", msg)


def main():
    app = QApplication([])
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    window = MainWindow()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
