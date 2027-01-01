# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

"""Headless smoke tests for the PyQt6 UI."""

import importlib.util
import os
import pathlib

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PyQt6.QtGui import QAction, QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from dupeguru.hscommon import desktop  # noqa: E402


def _write_test_png(path: pathlib.Path) -> None:
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * 32 for _ in range(32))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    path.write_bytes(png)


@pytest.fixture(scope="module")
def qapp(tmp_path_factory):
    settings_dir = tmp_path_factory.mktemp("qt-settings")
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(settings_dir))
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    old_org = QCoreApplication.organizationName()
    old_app = QCoreApplication.applicationName()
    old_version = QCoreApplication.applicationVersion()
    QCoreApplication.setOrganizationName("Hardcoded Software Test")
    QCoreApplication.setApplicationName("dupeGuruTest")
    QCoreApplication.setApplicationVersion("4.4.0")
    app = QApplication.instance() or QApplication([])
    yield app
    QCoreApplication.setOrganizationName(old_org)
    QCoreApplication.setApplicationName(old_app)
    QCoreApplication.setApplicationVersion(old_version)


def test_qaction_lives_in_qtgui(qapp):
    action = QAction("Example")
    assert action.text() == "Example"


def test_qt_resources_compile_for_pyqt6(qapp, tmp_path):
    from dupeguru.hscommon.build import build_qt_resources, find_rcc

    try:
        find_rcc()
    except RuntimeError:
        pytest.skip("Qt 6 rcc is not installed")
    _write_test_png(tmp_path / "logo_se.png")
    qrc_path = tmp_path / "test_resources.qrc"
    qrc_path.write_text(
        '<!DOCTYPE RCC><RCC version="1.0">\n'
        "<qresource>\n"
        '    <file alias="test_pixel">logo_se.png</file>\n'
        "</qresource>\n"
        "</RCC>\n",
        encoding="utf-8",
    )
    rc_path = tmp_path / "dg_rc.py"
    build_qt_resources(qrc_path, rc_path)
    spec = importlib.util.spec_from_file_location("dg_rc_test", rc_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        pixmap = QPixmap(":/test_pixel")
        assert not pixmap.isNull()
        assert (pixmap.width(), pixmap.height()) == (32, 32)
        assert pixmap.toImage().pixelColor(0, 0).name() == "#ff0000"
    finally:
        module.qCleanupResources()


def test_ui_boots_headless(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    from dupeguru.qt.app import DupeGuru

    app = DupeGuru()
    try:
        qapp.processEvents()
        assert app.main_window is not None
        app.model._recreate_result_table()
        qapp.processEvents()
        assert app.resultWindow is not None
        assert app.details_dialog is not None

        from dupeguru.qt.me.preferences_dialog import PreferencesDialog as MusicPreferences
        from dupeguru.qt.pe.preferences_dialog import PreferencesDialog as PicturePreferences
        from dupeguru.qt.se.preferences_dialog import PreferencesDialog as StandardPreferences

        for dialog_class in (StandardPreferences, MusicPreferences, PicturePreferences):
            dialog = dialog_class(app.main_window, app)
            dialog.close()
            dialog.deleteLater()
        qapp.processEvents()

        from PyQt6.QtWidgets import QFileDialog

        monkeypatch.setattr(QFileDialog, "exec", lambda dialog: 0)
        app.directories_dialog.addFolderTriggered()
        qapp.processEvents()
    finally:
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        qapp.processEvents()


def test_details_dialog_restores_legacy_int_dock_area(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    settings = QSettings()
    settings.setValue("DetailsWindowRect", [0, 1, 8, 100, 100, 400, 300])
    settings.sync()
    from PyQt6.QtCore import Qt

    from dupeguru.qt.app import DupeGuru

    app = DupeGuru()
    try:
        qapp.processEvents()
        app.model._recreate_result_table()
        qapp.processEvents()
        assert app.details_dialog is not None
        assert app.resultWindow.dockWidgetArea(app.details_dialog) == Qt.DockWidgetArea.BottomDockWidgetArea

        from PyQt6.QtWidgets import QDockWidget, QMainWindow

        window = QMainWindow()
        dock = QDockWidget(window)
        dock.parent = window
        window.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        try:
            app.prefs.saveGeometry("DetailsWindowRect", dock)
            saved = app.prefs.get_value("DetailsWindowRect")
            assert isinstance(saved, list)
            assert saved[1] == 1
            assert type(saved[2]) is int
            assert saved[2] == Qt.DockWidgetArea.BottomDockWidgetArea.value
        finally:
            window.close()
    finally:
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        settings.remove("DetailsWindowRect")
        settings.sync()
        qapp.processEvents()


def test_select_dest_folder_uses_show_dirs_only(qapp, monkeypatch, tmp_path):
    from types import SimpleNamespace

    from PyQt6.QtWidgets import QFileDialog

    from dupeguru.qt.app import DupeGuru

    captured = {}

    def fake_get_existing_directory(parent, prompt, directory, options):
        captured["options"] = options
        return str(tmp_path)

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(fake_get_existing_directory))
    stub = SimpleNamespace(resultWindow=None)
    assert DupeGuru.select_dest_folder(stub, "Choose folder") == str(tmp_path)
    assert captured["options"] & QFileDialog.Option.ShowDirsOnly


def test_search_edit_paints_empty_field(qapp):
    from dupeguru.qt.search_edit import SearchEdit

    editor = SearchEdit()
    try:
        editor.resize(120, 24)
        editor.show()
        editor.clearFocus()
        qapp.processEvents()
        assert not editor.grab().isNull()
    finally:
        editor.close()
