"""Smoke test GUI MBGStudio: bangun MainWindow beneran dalam mode offscreen.

Adaptasi dari QuadVid (pelajaran AudioSplitter v0.3.2: crash layout
lolos ke rilis karena GUI tidak pernah dibangun di CI). Tes ini
membangun MainWindow lengkap (kelima halaman wizard) tanpa jendela
tampil.

Di mesin tanpa plugin platform Qt (misal VM Linux ini tanpa libEGL),
tes di-skip, bukan gagal. Di GitHub Actions (windows-latest) tes ini
jalan beneran dengan QT_QPA_PLATFORM=offscreen.
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytestmark = pytest.mark.gui


def _qapp():
    try:
        from PySide6.QtWidgets import QApplication
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PySide6 tidak bisa diimport: {exc}")
    app = QApplication.instance()
    if app is None:
        try:
            app = QApplication(sys.argv)
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"QApplication tidak bisa dibuat (tanpa plugin platform): {exc}")
    return app


def _combo_punya(combo, value):
    """Combo berisi pilihan `value`, entah sebagai data atau teks."""
    try:
        if combo.findData(value) >= 0:
            return True
    except Exception:  # noqa: BLE001
        pass
    return combo.findText(value) >= 0


def _combo_nilai(combo):
    """Nilai pilihan aktif: data kalau ada, kalau tidak teksnya."""
    data = combo.currentData()
    return data if data is not None else combo.currentText()


def _tutup_tanpa_dialog(win):
    """Tutup MainWindow tanpa memicu dialog konfirmasi closeEvent.

    closeEvent menampilkan dialog modal (dialog.exec()) kalau ada
    gambar/lagu yang belum diexport — di CI tidak ada user yang
    mengklik, jadi pytest akan gantung selamanya (v0.1.1: CI
    nyangkut 10+ menit di step tes karena tes dua kolom menutup
    window dengan image_path terisi). Reset state dulu supaya
    closeEvent lewat jalur kosong, lalu tutup. Perilaku dialog
    untuk user TIDAK diubah.
    """
    worker = getattr(win, "worker", None)
    if worker is not None and worker.isRunning():
        worker.stop()
        worker.wait(5000)
    win.image_path = None
    win.tracks = []
    win.close()


def test_main_window_terbangun_dan_semua_halaman_bisa_dibuka():
    _qapp()
    from PySide6.QtWidgets import QLabel, QPushButton

    from app import __version__
    from app.gui import MainWindow

    win = MainWindow()
    try:
        win.show()
        # Versi harus kelihatan di dalam aplikasi, supaya mudah dikenali.
        assert f"MBGStudio v{__version__}" in win.windowTitle()
        assert f"v{__version__}" in win.windowTitle()
        # Subtitle juga menampilkan versi.
        subtitle = win.findChild(QLabel, "subtitle")
        if subtitle is not None:
            assert f"v{__version__}" in subtitle.text()
        else:
            labels = win.findChildren(QLabel)
            assert any(f"v{__version__}" in (lbl.text() or "") for lbl in labels)
        # Wizard 5 halaman.
        assert win.stack.count() == 5
        assert len(MainWindow.STEPS) == 5
        # Buka semua halaman satu per satu, pastikan tidak crash.
        for i in range(5):
            win._go_to_page(i)
            assert win.stack.currentIndex() == i
        # Tombol utama ada.
        labels = {b.text() for b in win.findChildren(QPushButton)}
        assert "Pilih Gambar..." in labels
        assert "Mulai Export" in labels
        # Halaman simpan: folder output default harus kosong
        # (user pilih sendiri supaya tidak lupa hasilnya di mana).
        assert win.output_edit.text() == ""
        # Halaman efek / simpan: combo resolusi berisi 720p + 1080p.
        assert _combo_punya(win.resolution_combo, "720p")
        assert _combo_punya(win.resolution_combo, "1080p")
        # Combo kecepatan berisi cepat + kecil, default cepat.
        assert _combo_punya(win.speed_combo, "cepat")
        assert _combo_punya(win.speed_combo, "kecil")
        assert _combo_nilai(win.speed_combo) == "cepat"
        # Combo overlay berisi tanpa + debu.
        assert _combo_punya(win.overlay_combo, "tanpa")
        assert _combo_punya(win.overlay_combo, "debu")
        # Spectrum + zoom nyala secara default.
        assert win.spectrum_check.isChecked()
        assert win.zoom_check.isChecked()
        # Halaman musik: mode urut + acak.
        assert _combo_punya(win.mode_combo, "urut")
        assert _combo_punya(win.mode_combo, "acak")
        # Atribut wizard yang dipakai alur export.
        assert win.image_path is None or isinstance(win.image_path, (str, type(None)))
        assert isinstance(win.tracks, list)
        assert win.music_table is not None
        assert win.btn_start_export is not None
    finally:
        _tutup_tanpa_dialog(win)


def test_halaman1_dua_kolom_info_dan_preview(tmp_path):
    """v0.1.1 — halaman 1 dua kolom: kiri info + resolusi output,
    kanan preview gambar (sebelumnya preview + info numpuk
    vertikal). Kolom hanya tampil setelah gambar dipilih.
    """
    pytest.importorskip("PIL", reason="Pillow tidak tersedia")
    from PIL import Image

    # _qapp() dulu: skip (bukan gagal) kalau PySide6 / plugin
    # platform tidak tersedia — baru import Qt setelahnya.
    _qapp()
    from PySide6.QtWidgets import QFormLayout, QHBoxLayout

    from app.gui import MainWindow

    gambar = tmp_path / "gambar.png"
    Image.new("RGB", (800, 450), (20, 60, 90)).save(gambar)
    win = MainWindow()
    try:
        win.show()
        # Sebelum gambar dipilih: kolom tersembunyi.
        assert hasattr(win, "page1_columns")
        assert not win.page1_columns.isVisible()
        win.set_image_file(gambar)
        # Setelah dipilih: kolom tampil, layout-nya horizontal.
        assert win.page1_columns.isVisible()
        assert isinstance(win.page1_columns.layout(), QHBoxLayout)
        # v0.1.3 — kotak info memakai QFormLayout: semua nilai
        # sejajar dalam satu kolom (bukan QHBoxLayout per-baris yang
        # bikin nilai zigzag). Kotak memeluk konten (Maximum).
        assert isinstance(win.meta_box.layout(), QFormLayout)
        assert win.meta_box.sizePolicy().verticalPolicy() == (
            win.meta_box.sizePolicy().Policy.Maximum)

        def _di_dalam(widget, wadah):
            w = widget
            while w is not None:
                if w is wadah:
                    return True
                w = w.parent()
            return False

        # Info, combo resolusi, dan preview berada di dalam wadah
        # dua kolom yang sama (berdampingan, bukan numpuk).
        assert _di_dalam(win.meta_box, win.page1_columns)
        assert _di_dalam(win.resolution_combo, win.page1_columns)
        assert _di_dalam(win.image_preview, win.page1_columns)
        # Info terisi + preview punya pixmap.
        assert win.meta_values["name"].text() == "gambar.png"
        assert "800x450" in win.meta_values["resolution"].text()
        assert win.image_preview.pixmap() is not None
        assert not win.image_preview.pixmap().isNull()
    finally:
        _tutup_tanpa_dialog(win)


def test_source_close_event_dan_stop():
    """Tes source (tanpa QApplication): gui.py harus punya closeEvent
    + ExportWorker.stop() supaya regresi orphan-ffmpeg (QuadVid
    v0.1.3: ffmpeg yatim, CPU 100% setelah app ditutup) ketangkap
    walau tes GUI di-skip di VM tanpa libEGL.
    """
    from pathlib import Path

    gui_src = Path(__file__).resolve().parent.parent.joinpath(
        "app", "gui.py"
    ).read_text(encoding="utf-8")
    assert "def closeEvent" in gui_src
    assert "worker.stop()" in gui_src
    worker_src = Path(__file__).resolve().parent.parent.joinpath(
        "app", "worker.py"
    ).read_text(encoding="utf-8")
    assert "def stop(self)" in worker_src
    assert "proc.terminate()" in worker_src
    assert "Batalkan" in gui_src


def test_source_tutup_tanpa_dialog_sebelum_close():
    """Tes source (tanpa QApplication): tes GUI harus mereset state
    sebelum win.close(), supaya closeEvent tidak memanggil dialog
    modal (dialog.exec()) — v0.1.1: CI nyangkut 10+ menit di step
    tes karena tes dua kolom menutup window dengan image_path
    terisi dan tidak ada user yang mengklik dialog di CI.
    """
    from pathlib import Path

    src = Path(__file__).read_text(encoding="utf-8")
    # Helper ada dan mereset image_path + tracks sebelum close.
    assert "def _tutup_tanpa_dialog(win):" in src
    helper = src.split("def _tutup_tanpa_dialog(win):")[1].split("\ndef test_")[0]
    assert "win.image_path = None" in helper
    assert "win.tracks = []" in helper
    assert "win.close()" in helper
    # Kedua tes GUI menutup window lewat helper, bukan win.close()
    # langsung (yang akan memicu dialog modal di closeEvent).
    for nama in (
        "test_main_window_terbangun_dan_semua_halaman_bisa_dibuka",
        "test_halaman1_dua_kolom_info_dan_preview",
    ):
        badan = src.split(f"def {nama}")[1].split("\ndef test_")[0]
        assert "_tutup_tanpa_dialog(win)" in badan
        assert "win.close()" not in badan


def test_source_halaman1_info_sejajar_form_layout():
    """Tes source (tanpa QApplication): kerapian halaman 1 v0.1.3.

    - Kotak "Info gambar master" memakai SATU QFormLayout (nilai
      sejajar satu kolom), bukan QHBoxLayout per-baris yang bikin
      nilai zigzag karena lebar label beda-beda.
    - Kotak memeluk konten (size policy vertikal Maximum) + margin
      rapat, supaya tidak ada ruang kosong berlebih di bawah baris
      terakhir.
    - Kolom kiri punya stretch di ATAS juga (sebelum yang pertama
      addWidget meta_box), supaya blok kiri terpusat vertikal
      terhadap preview kanan.
    """
    from pathlib import Path

    gui_src = Path(__file__).resolve().parent.parent.joinpath(
        "app", "gui.py"
    ).read_text(encoding="utf-8")
    page1 = gui_src.split("def _build_page1")[1].split(
        "\n    def _update_page1_columns")[0]
    # Satu form layout untuk ketiga baris info.
    assert "QFormLayout(self.meta_box)" in page1
    assert "meta_layout.addLayout(row)" not in page1
    assert 'meta_layout.addRow(f"{label}:", val)' in page1
    # Kotak peluk konten + margin rapat.
    assert "QSizePolicy.Policy.Maximum" in page1
    assert "setContentsMargins(12, 8, 12, 12)" in page1
    # Stretch atas ada SEBELUM kotak info ditambahkan ke kolom kiri.
    assert page1.index("left_layout.addStretch()") < page1.index(
        "left_layout.addWidget(self.meta_box)")
    # Nama atribut tetap (dipakai _update_meta + tes widget).
    assert 'self.meta_values: dict[str, QLabel] = {}' in page1
    assert '("Nama file", "name")' in page1
    assert '("Resolusi", "resolution")' in page1
    assert '("Ukuran file", "size")' in page1
