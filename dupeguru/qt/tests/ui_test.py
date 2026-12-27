# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

"""Headless smoke tests for the PyQt6 UI."""

import importlib.util
import os

import pytest
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PyQt6.QtGui import QAction, QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from dupeguru.hscommon import desktop  # noqa: E402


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
    Image.new("RGB", (32, 32), "red").save(tmp_path / "logo_se.png")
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
    from dupeguru.qt.me.preferences_dialog import PreferencesDialog as MusicPreferences
    from dupeguru.qt.pe.preferences_dialog import PreferencesDialog as PicturePreferences
    from dupeguru.qt.se.preferences_dialog import PreferencesDialog as StandardPreferences

    app = DupeGuru()
    try:
        qapp.processEvents()
        assert app.main_window is not None
        app.model._recreate_result_table()
        qapp.processEvents()
        assert app.resultWindow is not None
        assert app.details_dialog is not None

        for dialog_class in (StandardPreferences, MusicPreferences, PicturePreferences):
            dialog = dialog_class(app.main_window, app)
            dialog.load()
            expected_mode = {
                StandardPreferences: "Standard",
                MusicPreferences: "Music",
                PicturePreferences: "Picture",
            }[dialog_class]
            assert f"Application Mode: {expected_mode}" in dialog.generalModeLabel.text()
            assert dialog.widgetsVLayout.indexOf(dialog.generalModeLabel) == 0
            assert dialog.use_jpeg_downscale_box.text() == "Use faster picture downscale"
            if dialog_class is StandardPreferences:
                assert dialog.verticalLayout_4.indexOf(dialog.use_jpeg_downscale_box) == (
                    dialog.verticalLayout_4.indexOf(dialog.ignoreHardlinkMatches) + 1
                )
            else:
                assert dialog.widgetsVLayout.indexOf(dialog.use_jpeg_downscale_box) == (
                    dialog.widgetsVLayout.indexOf(dialog.ignoreHardlinkMatches) + 1
                )
            dialog.save()
            dialog.close()
            dialog.deleteLater()

        # Details start embedded (the new default): showing the results
        # window also shows the docked details pane.
        app.show_results_window()
        qapp.processEvents()
        assert app.details_dialog.isVisible()
        assert not app.details_dialog.isFloating()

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


def test_directories_dialog_controls_and_metadata_sync(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    settings = QSettings()
    settings.remove("DirectoriesWindowRect")
    settings.sync()

    from PyQt6.QtCore import QItemSelectionModel, QModelIndex, Qt
    from PyQt6.QtWidgets import QPushButton

    from dupeguru.core.app import AppMode
    from dupeguru.core.scanner import ScanType
    from dupeguru.qt.app import DupeGuru
    from dupeguru.qt.directories_model import STATES

    app = DupeGuru()
    try:
        dir1 = tmp_path / "one"
        dir2 = tmp_path / "two"
        dir1.mkdir()
        dir2.mkdir()
        app.model.add_directory(str(dir1))
        app.model.add_directory(str(dir2))
        app.showDirectoriesWindow()
        qapp.processEvents()
        dialog = app.directories_dialog
        assert dialog.promptLabel.text() == "Configure directories below and press Scan"
        assert dialog.directoriesLabel.text() == "Directories:"
        assert dialog.removeFolderButton.text() == "Remove Directory"
        assert dialog.addFolderButton.text() == "Add Directory"
        assert dialog.loadDirectoriesButton.text() == "Load Directories"
        assert dialog.saveDirectoriesButton.text() == "Save Directories"
        assert dialog.horizontalLayout.indexOf(dialog.saveDirectoriesButton) == (
            dialog.horizontalLayout.indexOf(dialog.loadDirectoriesButton) + 1
        )
        # Results-tab-like 8px spacing, with the App Menu at the top right
        # and the (renamed) Options button in the Scan Type row.
        assert dialog.verticalLayout.spacing() == 8
        assert dialog.modeLayout.spacing() == 8
        assert dialog.scanTypeLayout.spacing() == 8
        assert dialog.horizontalLayout.spacing() == 8
        assert dialog.optionsButton.text() == "Options"
        assert dialog.scanTypeLayout.indexOf(dialog.optionsButton) == (
            dialog.scanTypeLayout.indexOf(dialog.scanTypeComboBox) + 1
        )
        assert "More Options" not in [w.text() for w in dialog.findChildren(QPushButton)]
        assert dialog.appMenuButton.toolTip() == "App Menu"
        assert dialog.appMenuButton.text() == "☰"
        assert dialog.appMenuButton.accessibleName() == "App Menu"
        assert dialog.modeLayout.indexOf(dialog.appMenuButton) == dialog.modeLayout.count() - 1
        assert dialog.appModeRadioBox.x() < dialog.appMenuButton.x()
        assert (
            dialog.appMenuButton.x() + dialog.appMenuButton.width()
            == dialog.centralwidget.width() - dialog.verticalLayout.contentsMargins().right()
        )

        triggered = []
        app.actionPreferences.triggered.disconnect()
        app.actionPreferences.triggered.connect(lambda checked=False: triggered.append("Options"))
        dialog.optionsButton.click()
        qapp.processEvents()
        assert triggered == ["Options"]

        opened_menus = []

        from PyQt6.QtCore import QSize

        class FakeMenu:
            def __init__(self, title="", parent=None):
                if not isinstance(title, str):
                    parent = title
                    title = ""
                self.title = title
                self.parent = parent
                self.actions = []
                self.menus = []
                self.enabled = True

            def setEnabled(self, enabled):
                self.enabled = enabled

            def addAction(self, action):
                self.actions.append(action)

            def addSeparator(self):
                self.actions.append("separator")

            def addMenu(self, submenu):
                self.menus.append(submenu)

            def adjustSize(self):
                pass

            def sizeHint(self):
                return QSize(200, 100)

            def exec(self, pos):
                opened_menus.append((self, pos))

        monkeypatch.setattr("dupeguru.qt.directories_dialog.QMenu", FakeMenu)
        dialog.appMenuButton.click()
        qapp.processEvents()
        assert len(opened_menus) == 1
        app_menu = opened_menus[0][0]
        assert [submenu.title for submenu in app_menu.menus] == [
            "File",
            "Mark",
            "Actions",
            "Columns",
            "View",
            "Help",
        ]
        file_menu = app_menu.menus[0]
        assert dialog.actionLoadDirectories in file_menu.actions
        assert dialog.actionSaveDirectories in file_menu.actions
        assert app_menu.menus[1].enabled is False
        assert dialog.treeView.alternatingRowColors() is True

        delegate = dialog.directoriesDelegate
        editor = delegate.createEditor(
            dialog.treeView.viewport(), None, dialog.directoriesModel.index(0, 1, QModelIndex())
        )
        assert editor.maxVisibleItems() >= len(STATES)
        assert editor.view().minimumWidth() >= max(editor.fontMetrics().horizontalAdvance(state) for state in STATES)
        editor.deleteLater()

        # Reference state uses the lighter reference blue.
        from dupeguru.qt.util import REFERENCE_GREEN

        state_index = dialog.directoriesModel.index(0, 1, QModelIndex())
        dialog.directoriesModel.setData(state_index, 1, Qt.ItemDataRole.EditRole)
        reference_brush = dialog.directoriesModel.data(state_index, Qt.ItemDataRole.ForegroundRole)
        assert reference_brush.color() == REFERENCE_GREEN

        index = dialog.directoriesModel.index(0, 0, QModelIndex())
        dialog.treeView.selectionModel().select(
            index,
            QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
        )
        qapp.processEvents()
        responses = [False, True]
        prompts = []
        monkeypatch.setattr(
            app,
            "confirm",
            lambda title, msg: prompts.append((title, msg)) or responses.pop(0),
        )
        dialog.removeFolderButton.click()
        qapp.processEvents()
        assert len(app.model.directories) == 2  # cancelled
        assert prompts
        dialog.removeFolderButton.click()
        qapp.processEvents()
        assert len(app.model.directories) == 1

        saved_directories = tmp_path / "saved.dupegurudirs"
        monkeypatch.setattr(
            "dupeguru.qt.directories_dialog.QFileDialog.getSaveFileName",
            lambda *args, **kwargs: (str(saved_directories), ""),
        )
        dialog.saveDirectoriesButton.click()
        qapp.processEvents()
        assert saved_directories.is_file()

        app.model.directories.app_mode = AppMode.PICTURE
        app.model.directories.scan_type = ScanType.FUZZYBLOCK
        dialog.sync_from_model()
        qapp.processEvents()
        assert app.model.app_mode == AppMode.PICTURE
        assert app.prefs.get_scan_type(AppMode.PICTURE) == ScanType.FUZZYBLOCK
        assert dialog.appModeRadioBox.selected_index == 2
        scan_types = [option.scan_type for option in app.model.SCANNER_CLASS.get_scan_options()]
        assert dialog.scanTypeComboBox.currentIndex() == scan_types.index(ScanType.FUZZYBLOCK)
    finally:
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        settings.remove("DirectoriesWindowRect")
        settings.sync()
        qapp.processEvents()


def test_recent_directories_loading_and_menus(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    monkeypatch.setattr("dupeguru.qt.preferences.create_qsettings", lambda: QSettings())
    settings = QSettings()
    settings.remove("RecentDirectories")
    settings.remove("DirectoriesWindowRect")
    settings.sync()

    from dupeguru.qt.app import DupeGuru

    app = DupeGuru()
    try:
        dialog = app.directories_dialog
        assert app.recentDirectories.isEmpty()
        assert dialog.loadDirectoriesButton.menu() is None
        assert dialog.menuLoadRecentDirectories.title() == "Load Recent Directories"
        assert dialog.menuLoadRecentDirectories.menuAction() in dialog.menuFile.actions()

        dir_a = tmp_path / "recent_a"
        dir_b = tmp_path / "recent_b"
        dir_a.mkdir()
        dir_b.mkdir()
        app.model.add_directory(str(dir_a))
        saved = tmp_path / "recent.dupegurudirs"
        app.model.save_directories_as(str(saved))

        # Loading through the Load Directories button records the file.
        monkeypatch.setattr(
            "dupeguru.qt.directories_dialog.QFileDialog.getOpenFileName",
            lambda *args, **kwargs: (str(saved), ""),
        )
        dialog.loadDirectoriesTriggered()
        qapp.processEvents()
        assert str(saved) in app.recentDirectories._items
        assert dialog.loadDirectoriesButton.menu() is dialog.menuRecentDirectories
        recent_titles = [action.text() for action in dialog.menuRecentDirectories.actions()]
        assert str(saved) in recent_titles
        assert "Clear List" in recent_titles
        assert str(saved) in [action.text() for action in dialog.menuLoadRecentDirectories.actions()]

        # Loading a recent directories file from the menu replaces the list
        # and moves it to the top of the recents.
        del app.model.directories[:]
        app.model._recreate_result_table()
        qapp.processEvents()
        assert len(app.model.directories) == 0
        action = next(action for action in dialog.menuRecentDirectories.actions() if action.data() == str(saved))
        action.trigger()
        qapp.processEvents()
        assert [str(path) for path in app.model.directories] == [str(dir_a)]
        assert app.recentDirectories._items[0] == str(saved)
    finally:
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        settings.remove("RecentDirectories")
        settings.remove("DirectoriesWindowRect")
        settings.sync()
        qapp.processEvents()


def test_legacy_data_migration_copy(qapp, monkeypatch, tmp_path):
    from PyQt6.QtWidgets import QMessageBox

    from dupeguru.qt import util

    old_data = tmp_path / "old_data"
    old_config = tmp_path / "old_config"
    new_data = tmp_path / "new_data"
    new_config = tmp_path / "new_config"
    old_data.mkdir()
    old_config.mkdir()
    (old_data / "last_directories.xml").write_text("<directories/>")
    (old_data / "debug.log").write_text("log")
    (old_config / "dupeGuru.conf").write_text("[General]\nfoo=bar\n")
    (old_data / "cached_pictures.db").write_text("cache")

    monkeypatch.setattr(util, "_legacy_data_dir", lambda: str(old_data))
    monkeypatch.setattr(util, "_legacy_config_dir", lambda: str(old_config))
    monkeypatch.setattr(util, "get_appdata", lambda portable=False: str(new_data))
    monkeypatch.setattr(util, "get_config_dir", lambda: str(new_config))
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    assert util.offer_legacy_data_migration() is True
    assert (new_data / "last_directories.xml").read_text() == "<directories/>"
    assert (new_data / "debug.log").read_text() == "log"
    assert (new_data / "cached_pictures.db").read_text() == "cache"
    assert (new_config / "dupeguru.conf").read_text() == "[General]\nfoo=bar\n"
    assert "dupeguru.conf" in os.listdir(new_config)
    assert "dupeGuru.conf" not in os.listdir(new_config)
    # Existing camel-case config files are renamed to lowercase.
    (new_config / "dupeguru.conf").unlink()
    (new_config / "dupeGuru.conf").write_text("[General]\nold=1\n")
    util.migrate_lowercase_config_file()
    assert "dupeGuru.conf" not in os.listdir(new_config)
    assert "dupeguru.conf" in os.listdir(new_config)
    assert (new_config / "dupeguru.conf").read_text() == "[General]\nold=1\n"
    # Once the new folders exist, migration is not offered again.
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: pytest.fail("migration should not be offered again"),
    )
    assert util.offer_legacy_data_migration() is False


def test_relocate_config_cache_databases(qapp, monkeypatch, tmp_path):
    import sqlite3

    from dupeguru.qt import util

    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    config_dir.mkdir()
    data_dir.mkdir()

    def make_db(path, table, rows, version=3):
        conn = sqlite3.connect(path)
        try:
            conn.execute("CREATE TABLE schema_version (version INTEGER)")
            conn.execute("INSERT INTO schema_version VALUES (?)", (version,))
            conn.execute(f"CREATE TABLE {table} (path TEXT)")
            conn.executemany(f"INSERT INTO {table} VALUES (?)", [(f"path{i}",) for i in range(rows)])
            conn.commit()
        finally:
            conn.close()

    # Only in the config folder: moved to the data folder.
    make_db(config_dir / "hash_cache.db", "files", 2, version=1)
    # In both folders, config copy more populated: becomes active, old data kept as .bak.
    make_db(config_dir / "cached_pictures.db", "pictures", 3)
    make_db(data_dir / "cached_pictures.db", "pictures", 1)
    # In both folders, data copy more populated: kept active, config copy preserved aside.
    make_db(config_dir / "cached_pictures_draft.db", "pictures", 1)
    make_db(data_dir / "cached_pictures_draft.db", "pictures", 5)

    monkeypatch.setattr(util, "get_config_dir", lambda: str(config_dir))
    monkeypatch.setattr(util, "get_appdata", lambda portable=False: str(data_dir))

    assert util.relocate_config_cache_databases() is True
    assert not (config_dir / "hash_cache.db").exists()
    assert util._cache_database_info(str(data_dir / "hash_cache.db"), "files") == (2, 1)
    assert not (config_dir / "cached_pictures.db").exists()
    assert util._cache_database_info(str(data_dir / "cached_pictures.db"), "pictures") == (3, 3)
    assert util._cache_database_info(str(data_dir / "cached_pictures.db.bak"), "pictures") == (1, 3)
    assert not (config_dir / "cached_pictures_draft.db").exists()
    assert util._cache_database_info(str(data_dir / "cached_pictures_draft.db"), "pictures") == (5, 3)
    assert util._cache_database_info(str(data_dir / "cached_pictures_draft.db.from-config.bak"), "pictures") == (1, 3)
    # Nothing left in the config folder to relocate.
    assert util.relocate_config_cache_databases() is False


def test_qt_log_filter_redacts_file_paths(qapp):
    import logging

    from dupeguru.qt.util import SanitizeLogFilter

    record = logging.LogRecord(
        "test",
        logging.INFO,
        __file__,
        0,
        "Could not read /home/user/Pictures/photo.jpg and C:\\Users\\user\\photo2.jpg",
        (),
        None,
    )
    assert SanitizeLogFilter().filter(record)
    message = record.getMessage()
    assert "/home/user" not in message
    assert "C:\\Users" not in message
    assert "<path>" in message


def test_qt_logging_defaults_to_warning(qapp, monkeypatch, tmp_path):
    import logging

    from dupeguru.qt import util

    appdata = tmp_path / "appdata"
    monkeypatch.setattr(util, "get_appdata", lambda portable=False: str(appdata))
    root = logging.getLogger()
    old_level = root.level
    old_handlers = list(root.handlers)
    try:
        util.setup_qt_logging()
        assert root.level == logging.WARNING
        logging.info("hidden scan info")
        logging.warning("visible scan warning")
        new_handlers = [handler for handler in root.handlers if handler not in old_handlers]
        assert new_handlers
        for handler in new_handlers:
            handler.flush()
        log_text = (appdata / "debug.log").read_text()
        assert "hidden scan info" not in log_text
        assert "visible scan warning" in log_text
    finally:
        for handler in list(root.handlers):
            if handler not in old_handlers:
                root.removeHandler(handler)
                handler.close()
        root.setLevel(old_level)


def test_qt_table_handles_model_without_columns(qapp):
    from PyQt6.QtCore import QModelIndex, Qt
    from PyQt6.QtWidgets import QTableView

    from dupeguru.qt.table import Table

    class ModelWithoutColumns:
        view = None

    class DummyTable(Table):
        COLUMNS = []

    view = QTableView()
    table = DummyTable(ModelWithoutColumns(), view)
    assert table.columnCount(QModelIndex()) == 0
    assert table.rowCount(QModelIndex()) == 0
    assert table.headerData(0, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) is None
    assert table.data(QModelIndex(), Qt.ItemDataRole.DisplayRole) is None


def test_qt_progress_window_pause_button(qapp):
    import threading
    import time

    from dupeguru.hscommon.gui.progress_window import ProgressWindow as ProgressModel
    from dupeguru.qt.progress_window import ProgressWindow as ProgressView

    finished = []
    model = ProgressModel(finished.append)
    view = ProgressView(None, model)
    started = threading.Event()
    gate = threading.Event()

    def target(j):
        j.start_job(1, "Working")
        started.set()
        assert gate.wait(2)
        j.set_progress(100, "Done")

    model.run("scan", "Scanning", target)
    try:
        assert started.wait(2)
        qapp.processEvents()
        assert view._window is not None
        initial_text = view._pause_button.text()

        view._pause_button.click()
        assert model.job_paused
        assert view._pause_button.text() != initial_text
        assert view._title_label.text() == "Scanning"

        view._pause_button.click()
        assert not model.job_paused
        assert view._pause_button.text() == initial_text
        model.pulse()
        qapp.processEvents()
        assert any(label.text() == "Working" for label in view._stage_labels)
        initial_size = (view._window.width(), view._window.height())
        assert initial_size[0] == 520
        assert initial_size[1] < 300
        view.set_stages(["Working harder"])
        qapp.processEvents()
        assert initial_size == (view._window.width(), view._window.height())
    finally:
        gate.set()
        model.resume()
        deadline = time.monotonic() + 5
        while model._job_running and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        view.close()
        qapp.processEvents()


def test_preferences_cache_clear_buttons(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    from dupeguru.qt import preferences_dialog as preferences_dialog_module
    from dupeguru.qt.app import DupeGuru
    from dupeguru.qt.pe.preferences_dialog import PreferencesDialog

    class FakeMessageBox:
        class StandardButton:
            No = "No"

        @staticmethod
        def information(*args, **kwargs):
            return None

    monkeypatch.setattr(preferences_dialog_module, "QMessageBox", FakeMessageBox)
    app = DupeGuru()
    try:
        dialog = PreferencesDialog(app.main_window, app)
        dialog.load()
        # The downscaling option lives on the main (General) settings page
        # right after the hardlink option, with a short tooltip.
        general_layout = dialog.widgetsVLayout
        assert general_layout.indexOf(dialog.use_jpeg_downscale_box) == (
            general_layout.indexOf(dialog.ignoreHardlinkMatches) + 1
        )
        assert dialog.use_jpeg_downscale_box.text() == "Use faster picture downscale"
        assert "~1%" in dialog.use_jpeg_downscale_box.toolTip()
        assert len(dialog.use_jpeg_downscale_box.toolTip()) < 150
        assert dialog.use_jpeg_downscale_box.isChecked()
        # Debug settings are a section on the Advanced tab, not a separate tab.
        assert dialog.tabwidget.count() == 4
        assert dialog.tabwidget.tabText(2) == "Tools"
        assert dialog.tabwidget.tabText(3) == "Advanced"
        assert dialog.advanced_vlayout.indexOf(dialog.debug_group) >= 0
        assert not hasattr(dialog, "page_debug")
        dialog.use_jpeg_downscale_box.setChecked(False)
        dialog.save()
        assert app.prefs.use_jpeg_downscale is False
        dialog.use_jpeg_downscale_box.setChecked(True)
        dialog.save()
        assert app.prefs.use_jpeg_downscale is True
        # Maximum-rotation selector replaces the old rotated checkbox.
        assert [dialog.matchRotationComboBox.itemData(i) for i in range(dialog.matchRotationComboBox.count())] == [
            "off",
            "90",
            "180",
            "all",
        ]
        dialog.matchRotationComboBox.setCurrentIndex(dialog.matchRotationComboBox.findData("90"))
        dialog.save()
        assert app.prefs.match_rotation == "90"
        assert app.prefs.match_rotation_mode == 1
        assert app.prefs.match_rotated is True
        dialog.matchRotationComboBox.setCurrentIndex(dialog.matchRotationComboBox.findData("off"))
        dialog.save()
        assert app.prefs.match_rotation == "off"
        assert app.prefs.match_rotation_mode == 0
        assert app.prefs.match_rotated is False
        # Legacy boolean True maps to all orientations.
        app.prefs._set_match_rotation(True)
        assert app.prefs.match_rotation == "all"
        assert app.prefs.match_rotation_mode == 3
        app.prefs._set_match_rotation("off")
        # Tools configured on the Tools tab persist through save/load;
        # the fixed diff row (row zero) cannot be removed and defaults
        # to an empty, auto-detecting command.
        from dupeguru.core.external_tools import ExternalTool, load_diff_tool, load_tools

        assert dialog.tools_panel.diff_tool().is_diff is True
        assert dialog.tools_panel.diff_tool().command == ""
        dialog.tools_panel.set_tools([ExternalTool("Kate", "kate %d/%f")])
        dialog.tools_panel.set_diff_tool(
            ExternalTool(name="Diff Tool", command="meld %A %a", terminal=True, is_diff=True)
        )
        dialog.save()
        assert [tool.name for tool in load_tools(app.prefs._settings)] == ["Kate"]
        loaded_diff = load_diff_tool(app.prefs._settings)
        assert loaded_diff.command == "meld %A %a"
        assert loaded_diff.terminal is True
        assert loaded_diff.is_diff is True
        # Mode selector is present in the new-tool dialog too and switching
        # it maps to the right flags.
        from dupeguru.qt.tools_panel import ExternalToolDialog

        editor = ExternalToolDialog(None)
        assert [editor.mode_combo.itemData(i) for i in range(editor.mode_combo.count())] == [
            "detached",
            "terminal",
            "console",
        ]
        editor.name_edit.setText("Show")
        editor.command_edit.setText("sha256sum %a")
        editor.mode_combo.setCurrentIndex(editor.mode_combo.findData("console"))
        edited = editor.tool()
        assert edited.console is True
        assert edited.terminal is False
        editor.deleteLater()
        editor = ExternalToolDialog(None, ExternalTool("Show", "sha256sum %a", console=True))
        assert editor.mode_combo.currentData() == "console"
        editor.tool()
        editor.deleteLater()

        # Mode column in the Tools table can be switched directly.
        dialog.tools_panel.set_tools([ExternalTool("Show", "sha256sum %a")])
        mode_combo = dialog.tools_panel.table.cellWidget(1, 4)
        from PyQt6.QtWidgets import QComboBox

        assert isinstance(mode_combo, QComboBox)
        assert mode_combo.currentData() == "detached"
        mode_combo.setCurrentIndex(mode_combo.findData("terminal"))
        assert dialog.tools_panel.tools()[0].terminal is True
        assert dialog.tools_panel.tools()[0].console is False

        # Editing a tool through the dialog updates its stored mode.
        from PyQt6.QtWidgets import QDialog

        from dupeguru.qt import tools_panel as tools_panel_module

        def accept_with_console(dialog_self):
            dialog_self.mode_combo.setCurrentIndex(dialog_self.mode_combo.findData("console"))
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(tools_panel_module.ExternalToolDialog, "exec", accept_with_console)
        dialog.tools_panel.table.selectRow(1)
        dialog.tools_panel._edit_tool()
        assert dialog.tools_panel.tools()[0].console is True
        assert dialog.tools_panel.tools()[0].terminal is False
        dialog.tools_panel.set_tools([ExternalTool("Show", "sha256sum %a", console=True)])
        dialog.tools_panel.table.selectRow(0)
        dialog.tools_panel._remove_tools()
        assert dialog.tools_panel.diff_tool().is_diff is True
        dialog.tools_panel.set_tools([])
        dialog.tools_panel.set_diff_tool(ExternalTool(name="Diff Tool", command="", is_diff=True))
        dialog.save()
        assert load_tools(app.prefs._settings) == []
        assert load_diff_tool(app.prefs._settings).command == ""
        # Checkering starts enabled; group checkering is tied to it.
        dialog.result_table_checkering.setChecked(True)
        dialog.result_table_group_checkering.setChecked(False)
        assert dialog.result_table_checkering.isChecked()
        assert dialog.result_table_group_checkering.isEnabled()
        assert not dialog.result_table_group_checkering.isChecked()
        dialog.result_table_checkering.setChecked(False)
        assert not dialog.result_table_group_checkering.isEnabled()
        dialog.save()
        assert app.prefs.result_table_checkering is False
        dialog.result_table_checkering.setChecked(True)
        dialog.result_table_group_checkering.setChecked(True)
        dialog.save()
        assert app.prefs.result_table_checkering is True
        assert app.prefs.result_table_group_checkering is True
        dialog.result_table_group_checkering.setChecked(False)
        dialog.save()
        cleared = []
        monkeypatch.setattr(app, "confirm", lambda *args, **kwargs: True)
        monkeypatch.setattr(app.model, "clear_picture_cache", lambda: cleared.append("picture"))
        monkeypatch.setattr(app.model, "clear_hash_cache", lambda: cleared.append("hash"))

        dialog.clearPictureCacheTriggered()
        dialog.clearHashCacheTriggered()
        assert cleared == ["picture", "hash"]
        dialog.close()
    finally:
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        qapp.processEvents()


def test_progress_window_close_restores_host_menus(qapp, monkeypatch, tmp_path):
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
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        main_window = app.main_window

        calls = []
        original_update = main_window.updateMenuBar
        main_window.updateMenuBar = lambda index=-1: (calls.append(index), original_update(index))

        progress = app.progress_window
        progress.show()
        qapp.processEvents()
        assert progress._window is not None
        progress._timer.stop()  # don't let pulse() race the explicit close below
        calls.clear()
        progress.close()
        qapp.processEvents()

        # Closing the (modal) progress dialog rebuilds the host menu bar so
        # desktop menu integration re-registers it after a cancelled scan.
        assert calls
        assert calls[-1] == main_window.getCurrentIndex()
        assert [action.text() for action in main_window.menubar.actions()] == [
            "File",
            "Mark",
            "Actions",
            "Columns",
            "View",
            "Help",
        ]
    finally:
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        app.progress_window.close()
        if app.main_window is not None:
            app.main_window.close()
        qapp.processEvents()


def test_picture_details_embed_and_reference_side(qapp, monkeypatch, tmp_path):
    from PyQt6.QtCore import Qt

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    settings = QSettings()
    settings.remove("DetailsDialogEmbedded")
    settings.remove("DetailsWindowRect")
    settings.sync()

    from dupeguru.core.app import AppMode
    from dupeguru.qt.app import DupeGuru

    app = DupeGuru()
    try:
        app.model.app_mode = AppMode.PICTURE
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        rw = app.resultWindow
        # Embedded details are the default now.
        assert rw.detailsEmbedCheckBox.isChecked()

        qapp.processEvents()
        details = app.details_dialog
        assert details.isVisible()
        assert not details.isFloating()

        layout = details.horizontalLayout
        reference_pos = layout.getItemPosition(layout.indexOf(details.referenceImageViewer))
        selected_pos = layout.getItemPosition(layout.indexOf(details.selectedImageViewer))
        assert reference_pos[1] == 0
        assert selected_pos[1] == 2
        assert reference_pos[0] == selected_pos[0] == 0
        assert not hasattr(details, "referenceLabel")
        assert not hasattr(details, "selectedLabel")
        title = details.windowTitle()
        assert title.startswith("Details ")
        reference_start = title.index("Reference")
        selected_start = title.index("Selected")
        assert reference_start > len("Details") + 1
        assert selected_start > reference_start + len("Reference") + 1
        assert "—" not in title
        metrics = details.fontMetrics()
        reference_center = (
            4 + metrics.horizontalAdvance(title[:reference_start]) + metrics.horizontalAdvance("Reference") / 2
        )
        selected_center = (
            4 + metrics.horizontalAdvance(title[:selected_start]) + metrics.horizontalAdvance("Selected") / 2
        )
        expected_reference = details.referenceImageViewer.mapTo(
            details, details.referenceImageViewer.rect().center()
        ).x()
        expected_selected = details.selectedImageViewer.mapTo(details, details.selectedImageViewer.rect().center()).x()
        assert abs(reference_center - expected_reference) <= 4
        assert abs(selected_center - expected_selected) <= 4
        details.swap_side_labels(True)
        swapped_title = details.windowTitle()
        assert swapped_title.index("Selected") < swapped_title.index("Reference")
        details.swap_side_labels(False)
        assert details.tableView is None
        assert hasattr(details, "referenceSummaryLabel")
        assert hasattr(details, "selectedSummaryLabel")
        assert details.referenceSummaryLabel.alignment() & Qt.AlignmentFlag.AlignLeft

        rw.detailsEmbedCheckBox.setChecked(True)
        qapp.processEvents()
        assert app.prefs.details_dialog_embedded is True
        assert details.isVisible()
        assert not details.isFloating()
        assert rw.dockWidgetArea(details) != Qt.DockWidgetArea.NoDockWidgetArea

        rw.detailsEmbedCheckBox.setChecked(False)
        qapp.processEvents()
        assert app.prefs.details_dialog_embedded is False
        assert details.isVisible()
        assert details.isFloating()
    finally:
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        settings.remove("DetailsDialogEmbedded")
        settings.remove("DetailsWindowRect")
        settings.sync()
        qapp.processEvents()


def test_result_search_context_and_compare_shortcuts(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    settings = QSettings()
    settings.remove("DetailsDialogEmbedded")
    settings.remove("DetailsWindowRect")
    settings.sync()

    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    from dupeguru.core.tests.base import GetTestGroups, NamedObject
    from dupeguru.qt.app import DupeGuru

    def display_info(self, group, delta):
        return {
            "name": self.name,
            "folder_path": str(self.folder_path),
            "size": "1",
            "extension": self.extension,
            "dimensions": "0 x 0",
            "exif_timestamp": "",
            "mtime": "---",
            "percentage": "100",
            "dupe_count": "0",
            "words": "",
        }

    monkeypatch.setattr(NamedObject, "get_display_info", display_info)

    objects, matches, groups = GetTestGroups()
    app = DupeGuru()
    try:
        app.model._recreate_result_table()
        app.model.results.groups = groups
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        rw = app.resultWindow
        assert rw.actionCompare.shortcut().toString() == "Ctrl+P"
        assert rw.actionFocusSearch.shortcut().toString() == "Ctrl+F"
        assert rw.actionNextSearchMatch.shortcut().toString() == "Ctrl+G"
        assert rw.searchNextButton.text() == ""
        assert rw.searchPrevButton.text() == ""
        assert not rw.searchNextButton.icon().isNull()
        assert not rw.searchPrevButton.icon().isNull()
        assert "(" not in rw.actionCopyFilename.text()
        assert "(" not in rw.actionCopyFullPath.text()
        assert "(" not in rw.actionCopyParentDir.text()

        rw.searchEdit.setText("foo")
        qapp.processEvents()
        assert rw.resultsModel.search_matches == {0, 2}
        assert rw.searchSummaryLabel.text() == "1/2"
        assert rw.resultsModel.search_regex is not None
        assert rw.resultsModel.search_regex.pattern == "foo"
        assert type(rw.resultsView.itemDelegate()).__name__ == "SearchHighlightDelegate"
        pixmap = rw.resultsView.grab()
        image = pixmap.toImage()
        highlight_found = any(
            image.pixelColor(x, y).name() == "#ffd54d" for x in range(image.width()) for y in range(image.height())
        )
        assert highlight_found
        assert rw.resultsModel.data(rw.resultsModel.index(0, 0), Qt.ItemDataRole.BackgroundRole) is not None
        # Non-search rows carry the plain checkering brush (odd row).
        from PyQt6.QtGui import QPalette

        row_background = rw.resultsModel.data(rw.resultsModel.index(1, 0), Qt.ItemDataRole.BackgroundRole)
        assert row_background is not None
        assert row_background.color() == rw.resultsView.palette().color(QPalette.ColorRole.AlternateBase)
        assert rw.resultsView.currentIndex().row() == 0

        rw.nextSearchMatch()
        qapp.processEvents()
        assert rw.searchSummaryLabel.text() == "2/2"
        assert rw.resultsView.currentIndex().row() == 2
        rw.nextSearchMatch()
        assert rw.searchSummaryLabel.text() == "1/2"
        assert rw.resultsView.currentIndex().row() == 0

        rw.searchEdit.setText("foo?bar")
        qapp.processEvents()
        assert rw.resultsModel.search_matches == {0}
        rw.searchEdit.clear()
        qapp.processEvents()
        assert rw.resultsModel.search_matches == set()
        assert rw.searchSummaryLabel.text() == ""

        # Copy actions use selected rows.
        rw.resultsView.selectRow(1)
        qapp.processEvents()
        rw.copyFilenameTriggered()
        assert QApplication.clipboard().text() == objects[1].name
        rw.copyFullPathTriggered()
        assert QApplication.clipboard().text() == str(objects[1].path)
        rw.copyParentDirTriggered()
        assert QApplication.clipboard().text() == str(objects[1].path.parent)

        # Alt+Enter opens the context menu.
        app.diff_tool = None
        app.external_tools = []
        opened = []
        from dupeguru.qt import result_window as result_window_module

        class FakeContextMenu:
            def __init__(self, parent=None):
                self.actions = []
                self.key_actions = {}
                self.menus = {}

            def addAction(self, action):
                if isinstance(action, str):
                    action = QAction(action)
                self.actions.append(action)
                return action

            def addMenu(self, title):
                menu = FakeContextMenu()
                self.menus[title] = menu
                return menu

            def register_key_action(self, action, key):
                self.key_actions[key] = action

            def add_key_action(self, action, key):
                self.actions.append(action)
                self.register_key_action(action, key)

            def addSeparator(self):
                pass

            def exec(self, pos):
                opened.append((pos, len(self.actions), len(self.key_actions)))

        monkeypatch.setattr(result_window_module, "ResultContextMenu", FakeContextMenu)
        alt_enter = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Return,
            Qt.KeyboardModifier.AltModifier,
        )
        QApplication.sendEvent(rw.resultsView, alt_enter)
        assert len(opened) == 1
        assert opened[0][2] == 5

        # Enter opens the selected file in Standard mode.
        opened_files = []
        monkeypatch.setattr(app.model, "open_selected", lambda: opened_files.append(True))
        QApplication.sendEvent(
            rw.resultsView,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier),
        )
        assert opened_files == [True]
    finally:
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        settings.remove("DetailsDialogEmbedded")
        settings.remove("DetailsWindowRect")
        settings.sync()
        qapp.processEvents()


def test_result_context_menu_shortcut_formatting(qapp, monkeypatch):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtGui import QAction, QKeySequence
    from PyQt6.QtWidgets import QMenu

    from dupeguru.qt.result_window import ResultContextMenu

    menu = ResultContextMenu()
    action = QAction("Copy filename")
    select_all_action = QAction("Select All")
    menu.add_key_action(action, Qt.Key.Key_F)
    menu.add_key_action(select_all_action, Qt.Key.Key_A)
    captured = []

    def fake_exec(self, pos, *args, **kwargs):
        captured.append((action.shortcut().toString(), select_all_action.shortcut().toString()))
        return 0

    monkeypatch.setattr(QMenu, "exec", fake_exec)
    assert menu.exec(QPoint(0, 0)) == 0
    assert captured == [("F", "A")]
    assert action.shortcut() == QKeySequence()
    assert select_all_action.shortcut() == QKeySequence()
    assert "(" not in action.text()
    assert "(" not in select_all_action.text()


def test_compare_dialog_navigation_keys(qapp):
    from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt6.QtGui import QKeyEvent, QWheelEvent

    from dupeguru.qt.pe.compare_dialog import CompareDialog

    actions = []
    dialog = CompareDialog(None, None, navigation_callback=actions.append)
    for key in (
        Qt.Key.Key_Down,
        Qt.Key.Key_Right,
        Qt.Key.Key_PageDown,
        Qt.Key.Key_Up,
        Qt.Key.Key_Left,
        Qt.Key.Key_PageUp,
        Qt.Key.Key_Home,
        Qt.Key.Key_End,
    ):
        QApplication.sendEvent(dialog, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
    wheel_down = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(dialog, wheel_down)
    wheel_up = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(dialog, wheel_up)
    assert actions == [
        "next",
        "next",
        "next_page",
        "previous",
        "previous",
        "previous_page",
        "home",
        "end",
        "next",
        "previous",
    ]
    dialog.close()


def test_result_menus_save_results_and_space_toggle(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    settings = QSettings()
    settings.remove("DetailsDialogEmbedded")
    settings.remove("DetailsWindowRect")
    settings.sync()

    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from dupeguru.core.tests.base import GetTestGroups, NamedObject
    from dupeguru.qt.app import DupeGuru

    def display_info(self, group, delta):
        return {
            "name": self.name,
            "folder_path": str(self.folder_path),
            "size": "1",
            "extension": self.extension,
            "dimensions": "0 x 0",
            "exif_timestamp": "",
            "mtime": "---",
            "percentage": "100",
            "dupe_count": "0",
            "words": "",
        }

    monkeypatch.setattr(NamedObject, "get_display_info", display_info)
    objects, matches, groups = GetTestGroups()
    app = DupeGuru()
    try:
        app.model._recreate_result_table()
        app.model.results.groups = groups
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        rw = app.resultWindow
        main_window = app.main_window

        def menu_texts(menu, text):
            return [action for action in menu.actions() if action.text() == text]

        # The checkbox column is narrow/fixed. The last section does not
        # stretch: Filename/Folder absorb the available width (see the
        # default-width logic in ResultsModel).
        from PyQt6.QtWidgets import QHeaderView, QStyle

        header = rw.resultsView.horizontalHeader()
        assert header.stretchLastSection() is False
        assert header.sectionResizeMode(0) == QHeaderView.ResizeMode.Fixed
        indicator = rw.resultsView.style().pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, rw.resultsView)
        assert header.sectionSize(0) == max(20, indicator + 4)
        assert header.sectionSize(0) < 30

        # Save Results is reachable from the toolbar, and exactly one
        # enabled copy lives in the shared File menu.
        assert rw.saveResultsButton.defaultAction() is rw.actionSaveResults
        assert rw.saveResultsButton.text() == "Save Results"
        save_actions = menu_texts(main_window.menuFile, "Save Results...")
        assert len(save_actions) == 1
        assert save_actions[0].isEnabled()
        assert main_window.menuMark.isEnabled()
        assert len(menu_texts(main_window.menuMark, "Mark All")) == 1

        # Recreating the results window (a new scan) must not accumulate
        # disabled duplicate menu entries.
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        rw = app.resultWindow
        save_actions = menu_texts(main_window.menuFile, "Save Results...")
        assert len(save_actions) == 1
        assert save_actions[0].isEnabled()
        assert len(menu_texts(main_window.menuMark, "Mark All")) == 1
        assert len(menu_texts(main_window.menuActions, "Send Marked to Recycle Bin...")) == 1

        # The host menu bar always shows the six menus exactly once, in
        # order, and embedded tab pages own no menu bar of their own.
        from PyQt6.QtWidgets import QMenuBar

        assert [action.text() for action in main_window.menubar.actions()] == [
            "File",
            "Mark",
            "Actions",
            "Columns",
            "View",
            "Help",
        ]
        # Re-registering the host menu bar repeatedly must keep a live,
        # attached menu bar with the shared menu actions intact (the old
        # bar is destroyed only after moving the menus to the new one).
        main_window._ensureMenuBar()
        main_window._ensureMenuBar()
        qapp.processEvents()
        if type(main_window).__name__ == "TabWindow":
            assert main_window.menubar is main_window.menuBar()
        else:
            # TabBarWindow keeps its real menu bar in the layout beside the
            # tab bar, separate from QMainWindow.menuBar().
            assert main_window.menubar.parent() is not None
        assert [action.text() for action in main_window.menubar.actions()] == [
            "File",
            "Mark",
            "Actions",
            "Columns",
            "View",
            "Help",
        ]
        assert main_window.menuFile.parent() is main_window.menubar
        assert rw.actionSaveResults in main_window.menubar.actions()[0].menu().actions()
        assert not any(isinstance(child, QMenuBar) for child in rw.children())
        assert not any(isinstance(child, QMenuBar) for child in app.directories_dialog.children())

        # Results-only menus are disabled on the Directories page and
        # re-enabled when coming back to Results.
        main_window.showTab(app.directories_dialog)
        qapp.processEvents()
        assert not main_window.menuMark.isEnabled()
        assert not main_window.menuActions.isEnabled()
        assert not rw.actionSaveResults.isEnabled()
        main_window.showTab(rw)
        qapp.processEvents()
        assert main_window.menuMark.isEnabled()
        assert rw.actionSaveResults.isEnabled()
        assert [action.text() for action in main_window.menubar.actions()] == [
            "File",
            "Mark",
            "Actions",
            "Columns",
            "View",
            "Help",
        ]

        # Select-all rows + Space marks them; pressing Space again unmarks.
        rw.resultsView.setFocus()
        rw.resultsView.selectAll()
        qapp.processEvents()
        QTest.keyClick(rw.resultsView, Qt.Key.Key_Space)
        qapp.processEvents()
        assert app.model.results.mark_count == 3
        QTest.keyClick(rw.resultsView, Qt.Key.Key_Space)
        qapp.processEvents()
        assert app.model.results.mark_count == 0

        # The context menu's Select All action selects every row.
        rw.resultsView.clearSelection()
        qapp.processEvents()
        assert rw.actionSelectAll.text() == "Select All"
        assert rw.actionSelectAll.shortcut().isEmpty()
        rw.selectAllTriggered()
        qapp.processEvents()
        assert len(app.model.selected_dupes) == 5

        # The context menu's Mark Selected entry is the Space toggle.
        assert rw.actionMarkSelected.text() == "Mark Selected"
        rw.markSelectedTriggered()
        qapp.processEvents()
        assert app.model.results.mark_count == 3
        rw.markSelectedTriggered()
        qapp.processEvents()
        assert app.model.results.mark_count == 0

        # Mark All (Ctrl+A) toggles off when everything is already marked.
        rw.markAllTriggered()
        qapp.processEvents()
        assert app.model.results.mark_count == 3
        rw.markAllTriggered()
        qapp.processEvents()
        assert app.model.results.mark_count == 0
    finally:
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        settings.remove("DetailsDialogEmbedded")
        settings.remove("DetailsWindowRect")
        settings.sync()
        qapp.processEvents()


def test_picture_details_reference_selected_only_left(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    settings = QSettings()
    settings.remove("DetailsDialogEmbedded")
    settings.remove("DetailsWindowRect")
    settings.sync()

    from dupeguru.core.app import AppMode
    from dupeguru.core.engine import Group, Match
    from dupeguru.core.pe.photo import Photo
    from dupeguru.qt.app import DupeGuru

    ref_path = tmp_path / "reference.png"
    dupe_path = tmp_path / "duplicate.png"
    Image.new("RGB", (40, 30), "red").save(ref_path)
    Image.new("RGB", (40, 30), "blue").save(dupe_path)
    ref = Photo(ref_path)
    ref.is_ref = False
    duplicate = Photo(dupe_path)
    duplicate.is_ref = False
    group = Group()
    group.add_match(Match(ref, duplicate, 100))

    app = DupeGuru()
    try:
        app.model.app_mode = AppMode.PICTURE
        app.model._recreate_result_table()
        app.model.results.groups = [group]
        app.model._results_changed()
        app.model.selected_dupes = [ref]
        app.model.details_panel.dupes_selected()
        app.show_results_window()
        app.show_details()
        qapp.processEvents()
        details = app.details_dialog
        controller = details.vController
        assert not controller.referencePixmap.isNull()
        assert controller.selectedPixmap.isNull()
        assert details.referenceImageViewer.isEnabled()
        assert not details.selectedImageViewer.isEnabled()
        summary_text = details.referenceSummaryLabel.text()
        assert "reference.png" in summary_text
        assert "color:#808080" not in summary_text
        assert "1/2" in summary_text
        assert summary_text.split("<br>", 1)[1].startswith("1/2")
        assert "(KB)" in summary_text
        assert "%" in summary_text
        assert details.selectedSummaryLabel.text() == ""
        assert details.windowTitle().startswith("Details ")
        assert "Reference" in details.windowTitle()
        assert "Selected" in details.windowTitle()
        from PyQt6.QtWidgets import QDockWidget

        assert not (details.features() & QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        assert not (details.features() & QDockWidget.DockWidgetFeature.DockWidgetVerticalTitleBar)

        # Fullscreen compare popup opens for the selected reference, navigates
        # only through regular dupes, and closes on ESC jumping to that file.
        from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
        from PyQt6.QtGui import QKeyEvent, QWheelEvent

        app.resultWindow.compareTriggered()
        qapp.processEvents()
        dialog = app.resultWindow._compare_dialog
        assert dialog is not None
        # Make sure the summary labels are wide enough on small offscreen screens.
        dialog.resize(1400, 900)
        qapp.processEvents()
        # Activating the reference row opens its first regular dupe instead.
        assert app.resultWindow._compare_current_dupe is duplicate
        assert dialog.referenceViewer.pixmap() is not None
        assert not dialog.referenceViewer.pixmap().isNull()
        assert not dialog.selectedViewer.pixmap().isNull()
        reference_summary = dialog.referenceSummaryLabel.text()
        selected_summary = dialog.selectedSummaryLabel.text()
        assert "reference.png" in reference_summary
        assert "40×30" in reference_summary
        assert "1/2" in reference_summary
        assert "100%" in reference_summary
        assert "reference.png · 40×30" in reference_summary
        assert "duplicate.png" in selected_summary
        assert "2/2" in selected_summary
        assert "100%" in selected_summary

        QApplication.sendEvent(
            dialog,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier),
        )
        qapp.processEvents()
        assert app.resultWindow._compare_current_dupe is duplicate
        assert not dialog.selectedViewer.pixmap().isNull()
        selected_summary = dialog.selectedSummaryLabel.text()
        assert "duplicate.png" in selected_summary
        assert "2/2" in selected_summary
        assert "100%" in selected_summary

        # Up/Home skip the reference file and stay on the only regular dupe.
        QApplication.sendEvent(
            dialog,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.NoModifier),
        )
        QApplication.sendEvent(
            dialog,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Home, Qt.KeyboardModifier.NoModifier),
        )
        qapp.processEvents()
        assert app.resultWindow._compare_current_dupe is duplicate

        # Mouse wheel down also tries to move next (none here) without error.
        wheel = QWheelEvent(
            QPointF(10, 10),
            QPointF(10, 10),
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(dialog, wheel)
        qapp.processEvents()
        assert app.resultWindow._compare_current_dupe is duplicate

        assert dialog.closeButton.geometry().x() > dialog.width() // 2
        dialog.closeButton.click()
        qapp.processEvents()
        assert app.resultWindow._compare_dialog is None
        assert app.model.selected_dupes == [duplicate]
        assert app.resultWindow.resultsView.currentIndex().row() == 1
    finally:
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        settings.remove("DetailsDialogEmbedded")
        settings.remove("DetailsWindowRect")
        settings.sync()
        qapp.processEvents()


def test_preferences_new_defaults_and_migrations(qapp, monkeypatch):
    from PyQt6.QtCore import Qt as _Qt
    from PyQt6.QtGui import QColor, QPalette
    from PyQt6.QtWidgets import QApplication as _QApplication

    from dupeguru.hscommon.plat import ISWINDOWS
    from dupeguru.qt.preferences import Preferences
    from dupeguru.qt.util import REFERENCE_GREEN

    monkeypatch.setattr("dupeguru.qt.preferences.create_qsettings", lambda: QSettings())
    settings = QSettings()
    keys = [
        "ResultTableRefBackgroundColor",
        "ResultTableRefForegroundColor",
        "DetailsDialogEmbedded",
        "DefaultsMigration2",
        "DefaultsMigration3",
        "DefaultsMigration4",
        "ResultTableCheckering",
        "ResultTableGroupCheckering",
        "UseDarkStyle",
    ]
    for key in keys:
        settings.remove(key)
    settings.sync()
    try:
        prefs = Preferences()
        prefs.load()
        base_color = _QApplication.palette().color(QPalette.ColorRole.Base)
        assert prefs.result_table_ref_background_color == base_color
        assert prefs.result_table_ref_foreground_color == REFERENCE_GREEN
        assert prefs.details_dialog_embedded is True
        assert prefs.result_table_checkering is True
        assert prefs.result_table_group_checkering is False

        # Legacy light-gray reference background migrates to the default
        # background color once (marker-gated).
        settings.remove("DefaultsMigration2")
        settings.setValue("ResultTableRefBackgroundColor", QColor(_Qt.GlobalColor.lightGray))
        settings.setValue("DetailsDialogEmbedded", False)
        settings.sync()
        prefs = Preferences()
        prefs.load()
        assert prefs.result_table_ref_background_color == base_color
        assert prefs.details_dialog_embedded is True

        # Legacy pure-blue reference foreground migrates to green.
        settings.remove("DefaultsMigration3")
        settings.setValue("ResultTableRefForegroundColor", QColor(_Qt.GlobalColor.blue))
        settings.sync()
        prefs = Preferences()
        prefs.load()
        assert prefs.result_table_ref_foreground_color == REFERENCE_GREEN

        # The interim lighter blue migrates to green as well.
        settings.remove("DefaultsMigration4")
        settings.setValue("ResultTableRefForegroundColor", QColor(100, 170, 255))
        settings.sync()
        prefs = Preferences()
        prefs.load()
        assert prefs.result_table_ref_foreground_color == REFERENCE_GREEN

        # The Windows-only dark-style key is removed on other platforms.
        settings.setValue("UseDarkStyle", True)
        settings.sync()
        prefs = Preferences()
        prefs.load()
        if ISWINDOWS:
            assert prefs.use_dark_style is True
            assert prefs._settings.contains("UseDarkStyle")
        else:
            assert prefs.use_dark_style is False
            assert not prefs._settings.contains("UseDarkStyle")
    finally:
        for key in keys:
            settings.remove(key)
        settings.sync()


def test_tab_keyboard_shortcuts(qapp, monkeypatch, tmp_path):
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
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        main_window = app.main_window
        assert main_window.actionNextTab.shortcut().toString() == "Ctrl+Tab"
        assert len(main_window.actionNextTab.shortcuts()) == 1
        assert main_window.actionPreviousTab.shortcut().toString() == "Ctrl+Shift+Tab"
        assert len(main_window.actionPreviousTab.shortcuts()) == 1
        assert main_window.actionCloseTab.shortcut().toString() == "Ctrl+W"
        assert main_window.actionCloseTab in main_window.actions()
        assert main_window.getCount() >= 2

        start = main_window.getCurrentIndex()
        main_window.actionNextTab.trigger()
        qapp.processEvents()
        assert main_window.getCurrentIndex() == (start + 1) % main_window.getCount()
        main_window.actionPreviousTab.trigger()
        qapp.processEvents()
        assert main_window.getCurrentIndex() == start

        # Ctrl+W closes the Results tab but never the Directories tab.
        main_window.showTab(app.resultWindow)
        qapp.processEvents()
        main_window.actionCloseTab.trigger()
        qapp.processEvents()
        assert main_window.indexOfWidget(app.resultWindow) < 0
        main_window.actionCloseTab.trigger()
        qapp.processEvents()
        assert main_window.indexOfWidget(app.directories_dialog) >= 0
    finally:
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        qapp.processEvents()


def test_results_default_column_widths_and_group_checkering(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    monkeypatch.setattr("dupeguru.qt.preferences.create_qsettings", lambda: QSettings())
    settings = QSettings()
    settings.remove("ResultWindowRect")
    settings.remove("ResultWindowIsMaximized")
    column_names = ["name", "folder_path", "size", "dimensions", "percentage", "extension"]
    for savename in ("ResultTable", "ResultTableStandard", "ResultTableMusic", "ResultTablePicture"):
        for name in column_names:
            settings.remove(f"{savename}.Columns.{name}")
    settings.sync()

    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontMetrics, QPalette

    from dupeguru.core.tests.base import GetTestGroups, NamedObject
    from dupeguru.qt.app import DupeGuru

    def display_info(self, group, delta):
        return {
            "name": self.name,
            "folder_path": str(self.folder_path),
            "size": "1",
            "extension": self.extension,
            "dimensions": "0 x 0",
            "exif_timestamp": "",
            "mtime": "---",
            "percentage": "100",
            "dupe_count": "0",
            "words": "",
        }

    monkeypatch.setattr(NamedObject, "get_display_info", display_info)

    app = DupeGuru()
    try:
        app.model._recreate_result_table()
        _objects, _matches, groups = GetTestGroups()
        app.model.results.groups = groups
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        rw = app.resultWindow
        header = rw.resultsView.horizontalHeader()
        columns = app.model.result_table._columns
        # Widths persist per application mode (this test runs in Standard).
        assert columns.savename == "ResultTableStandard"

        def section_width(name):
            return header.sectionSize(columns.coldata[name].logical_index)

        # Size/Dimensions/Match % fit their header text; Filename+Folder
        # absorb the remaining viewport width with priority to Filename.
        for name in ("size", "percentage"):
            column = columns.coldata[name]
            if header.isSectionHidden(column.logical_index):
                continue
            text_width = QFontMetrics(header.font()).horizontalAdvance(column.display)
            assert text_width + 8 <= section_width(name) < text_width + 24
        visible_total = sum(
            header.sectionSize(column.logical_index)
            for column in columns.column_list
            if not header.isSectionHidden(column.logical_index)
        )
        assert visible_total == rw.resultsView.viewport().width()
        assert section_width("name") > section_width("folder_path")

        # Dragging the Filename|Folder border only moves that border.
        name_column = columns.coldata["name"]
        before = {
            column.name: header.sectionSize(column.logical_index)
            for column in columns.column_list
            if not header.isSectionHidden(column.logical_index)
        }
        header.resizeSection(name_column.logical_index, before["name"] + 30)
        qapp.processEvents()
        assert section_width("name") == before["name"] + 30
        assert section_width("folder_path") == before["folder_path"] - 30
        assert section_width("size") == before["size"]
        columns.coldata["folder_path"].width = before["folder_path"]

        # Plain checkering uses Qt alternating rows, including reference
        # rows (the first row of the second group is its reference row at
        # an odd index, so it takes the alternate color).
        assert app.prefs.result_table_checkering is True
        assert rw.resultsView.alternatingRowColors() is True
        plain_model = rw.resultsModel
        odd_ref_row = len(groups[0])
        bg_odd_ref = plain_model.data(plain_model.index(odd_ref_row, 1), Qt.ItemDataRole.BackgroundRole)
        assert bg_odd_ref is not None
        assert bg_odd_ref.color() == rw.resultsView.palette().color(QPalette.ColorRole.AlternateBase)

        # Group checkering alternates by group, not by row.
        app.prefs.result_table_group_checkering = True
        rw.apply_checkering()
        assert rw.resultsView.alternatingRowColors() is False
        model = rw.resultsModel
        palette = rw.resultsView.palette()
        first_dupe_row = 1  # second row overall: a dupe in group 0
        next_group_dupe_row = len(groups[0]) + 1  # a dupe in group 1
        bg_first = model.data(model.index(first_dupe_row, 1), Qt.ItemDataRole.BackgroundRole)
        bg_next = model.data(model.index(next_group_dupe_row, 1), Qt.ItemDataRole.BackgroundRole)
        assert bg_first is not None
        assert bg_first.color() == palette.color(QPalette.ColorRole.Base)
        assert bg_next is not None
        assert bg_next.color() == palette.color(QPalette.ColorRole.AlternateBase)
    finally:
        app.prefs.result_table_group_checkering = False
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        for savename in ("ResultTable", "ResultTableStandard", "ResultTableMusic", "ResultTablePicture"):
            for name in column_names:
                settings.remove(f"{savename}.Columns.{name}")
        settings.sync()
        qapp.processEvents()


def test_close_results_tab_confirms_unsaved_results(qapp, monkeypatch, tmp_path):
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
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        main_window = app.main_window
        # Be on the Directories tab while closing Results, as reported.
        main_window.showTab(app.directories_dialog)
        qapp.processEvents()
        app.model.results.is_modified = True

        responses = iter([False, True])
        prompts = []
        monkeypatch.setattr(app, "confirm", lambda title, msg: prompts.append((title, msg)) or next(responses))

        results_index = main_window.indexOfWidget(app.resultWindow)
        assert results_index >= 0
        main_window.onTabCloseRequested(results_index)
        qapp.processEvents()
        # Declining keeps the tab (and the modified flag) so results can be saved.
        assert main_window.indexOfWidget(app.resultWindow) >= 0
        assert app.model.results.is_modified is True
        assert prompts
        assert "unsaved results" in prompts[0][1].lower()

        main_window.onTabCloseRequested(results_index)
        qapp.processEvents()
        # Confirming closes the tab and clears the flag, so starting a new
        # scan will not warn about results that can no longer be saved.
        assert main_window.indexOfWidget(app.resultWindow) < 0
        assert app.model.results.is_modified is False
    finally:
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        qapp.processEvents()


def test_compare_popup_enabled_for_picture_files_in_standard_mode(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    from dupeguru.core.tests.base import NamedObject

    def display_info(self, group, delta):
        return {
            "name": self.name,
            "folder_path": str(self.folder_path),
            "size": "1",
            "extension": self.extension,
            "dimensions": "0 x 0",
            "exif_timestamp": "",
            "mtime": "---",
            "percentage": "100",
            "dupe_count": "0",
            "words": "",
        }

    monkeypatch.setattr(NamedObject, "get_display_info", display_info)

    from dupeguru.core.engine import Group, Match
    from dupeguru.qt.app import DupeGuru

    app = DupeGuru()
    try:
        for filename, content in (
            ("ref.png", b"ref"),
            ("dupe.png", b"dupe"),
            ("notes.txt", b"reference text\n"),
            ("other.txt", b"selected text\n"),
        ):
            (tmp_path / filename).write_bytes(content)
        pic_ref = NamedObject("ref.png", folder=str(tmp_path))
        pic_dupe = NamedObject("dupe.png", folder=str(tmp_path))
        txt_ref = NamedObject("notes.txt", folder=str(tmp_path))
        txt_dupe = NamedObject("other.txt", folder=str(tmp_path))
        pic_group = Group()
        pic_group.add_match(Match(pic_ref, pic_dupe, 100))
        txt_group = Group()
        txt_group.add_match(Match(txt_ref, txt_dupe, 100))
        app.model._recreate_result_table()
        app.model.results.groups = [pic_group, txt_group]
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        rw = app.resultWindow
        assert app.model.app_mode == 0  # Standard

        def select_named(name):
            for row in range(len(app.model.result_table)):
                if app.model.result_table[row]._dupe.name == name:
                    rw.resultsView.selectRow(row)
                    break
            qapp.processEvents()

        # Picture selection: Compare is enabled and Enter opens the pop-up.
        select_named("dupe.png")
        assert rw.actionCompare.isEnabled()
        rw.resultsActivated()
        qapp.processEvents()
        assert rw._compare_dialog is not None

        # Navigation must skip non-picture groups/files in Standard mode.
        picture_rows = rw._compare_rows()
        assert all(app.model.results.get_group_of_duplicate(dupe) is not None for dupe, _ref in picture_rows)
        assert all(str(dupe.name).endswith(".png") for dupe, _ref in picture_rows)
        assert all(
            rw._is_picture_file(app.model.results.get_group_of_duplicate(dupe).ref) for dupe, _ref in picture_rows
        )
        assert rw._compare_current_dupe.name == "dupe.png"
        # There are no further picture dupes, so next/previous must skip
        # the text group instead of navigating into it.
        assert rw._compareNavigate("next") is False
        assert rw._compare_current_dupe.name == "dupe.png"
        assert rw._compareNavigate("previous") is False
        assert rw._compare_current_dupe.name == "dupe.png"
        rw._compare_dialog.closeButton.click()
        qapp.processEvents()
        assert rw._compare_dialog is None

        # A text selection: Compare is disabled again.
        select_named("other.txt")
        assert not rw.actionCompare.isEnabled()

        # Details pane alignment in Standard mode: minimum size like the
        # other modes, checkering follows the preference, and the
        # attribute header fits its longest name.
        select_named("dupe.png")
        details = app.details_dialog
        assert details.minimumSize().height() >= 250
        assert details.tableView.alternatingRowColors() is True
        app.prefs.result_table_checkering = False
        details.update_options()
        assert details.tableView.alternatingRowColors() is False
        app.prefs.result_table_checkering = True
        details.update_options()
        from PyQt6.QtGui import QFontMetrics

        vheader = details.tableView.verticalHeader()
        texts = [details.tableModel.model.row(i)[0] for i in range(details.tableModel.model.row_count())]
        assert texts
        widest = max(QFontMetrics(vheader.font()).horizontalAdvance(text) for text in texts)
        assert vheader.width() >= widest + 8
    finally:
        app.prefs.result_table_checkering = True
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        qapp.processEvents()


def test_text_file_double_click_runs_enabled_tools(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        desktop,
        "special_folder_path",
        lambda special_folder, portable=False: str(tmp_path / "appdata"),
    )
    from dupeguru.core.tests.base import NamedObject

    def display_info(self, group, delta):
        return {
            "name": self.name,
            "folder_path": str(self.folder_path),
            "size": "1",
            "extension": self.extension,
            "dimensions": "0 x 0",
            "exif_timestamp": "",
            "mtime": "---",
            "percentage": "100",
            "dupe_count": "0",
            "words": "",
        }

    monkeypatch.setattr(NamedObject, "get_display_info", display_info)

    from dupeguru.core.engine import Group, Match
    from dupeguru.core.external_tools import ExternalTool
    from dupeguru.qt.app import DupeGuru

    (tmp_path / "notes.txt").write_text("reference text\n")
    (tmp_path / "other.txt").write_text("selected text\n")
    txt_ref = NamedObject("notes.txt", folder=str(tmp_path))
    txt_dupe = NamedObject("other.txt", folder=str(tmp_path))
    group = Group()
    group.add_match(Match(txt_ref, txt_dupe, 100))
    app = DupeGuru()
    try:
        app.model._recreate_result_table()
        app.model.results.groups = [group]
        app.model._recreate_result_table()
        app.show_results_window()
        qapp.processEvents()
        rw = app.resultWindow
        for row in range(len(app.model.result_table)):
            if app.model.result_table[row]._dupe.name == "other.txt":
                rw.resultsView.selectRow(row)
                break
        qapp.processEvents()

        # Double-clicking a text file runs the first enabled tool (the diff
        # tool, which comes first), passing the selected file and reference.
        app.diff_tool = ExternalTool("Diff Tool", "diffcmd %a %A", is_diff=True)
        app.external_tools = [ExternalTool("Echo", "echo %a %A")]
        calls = []
        monkeypatch.setattr(
            "dupeguru.qt.result_window.subprocess.Popen",
            lambda argv, cwd=None, start_new_session=False: calls.append((argv, cwd)),
        )
        rw.resultsActivated()
        qapp.processEvents()
        assert calls
        argv, _cwd = calls[0]
        assert argv[0] == "diffcmd"
        assert argv[1].endswith("other.txt")
        assert argv[2].endswith("notes.txt")

        # Console mode opens the output text-box dialog instead of Popen.
        console_calls = []

        class FakeConsoleDialog:
            def __init__(self, parent, title, argv, working_directory=None):
                console_calls.append((title, argv, working_directory))

            def setAttribute(self, attribute):
                pass

            def show(self):
                pass

        monkeypatch.setattr("dupeguru.qt.result_window.ToolConsoleDialog", FakeConsoleDialog)
        calls.clear()
        rw._run_external_tool(ExternalTool("Show", "echo %a", console=True))
        assert not calls
        assert len(console_calls) == 1
        title, argv, _cwd = console_calls[0]
        assert title == "Show"
        assert argv[0] == "echo"
        assert argv[1].endswith("other.txt")
    finally:
        app.model.results.is_modified = False
        if app.details_dialog is not None:
            app.details_dialog.close()
        if app.resultWindow is not None:
            app.resultWindow.close()
        if app.main_window is not None:
            app.main_window.close()
        qapp.processEvents()


def test_tool_console_dialog_streams_output_and_closes_on_escape(qapp):
    import sys

    from PyQt6.QtCore import QEvent, QSettings, Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    from dupeguru.qt.tool_console import ToolConsoleDialog

    settings = QSettings()
    settings.remove("ToolConsoleSize")
    settings.sync()
    dialog = ToolConsoleDialog(None, "Echo", [sys.executable, "-c", "print('console output')"])
    dialog.resize(820, 510)
    dialog.show()
    qapp.processEvents()
    assert dialog._process.waitForFinished(5000)
    qapp.processEvents()
    assert "console output" in dialog.output_edit.toPlainText()
    assert dialog.closeButton.text() == "Close"
    QApplication.sendEvent(
        dialog,
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier),
    )
    qapp.processEvents()
    assert not dialog.isVisible()
    # The next console restores the previous window size.
    dialog2 = ToolConsoleDialog(None, "Echo", [sys.executable, "-c", "print('second')"])
    assert (dialog2.width(), dialog2.height()) == (820, 510)
    dialog2.show()
    qapp.processEvents()
    assert dialog2._process.waitForFinished(5000)
    qapp.processEvents()
    assert "second" in dialog2.output_edit.toPlainText()
    dialog2.closeButton.click()
    qapp.processEvents()
    assert not dialog2.isVisible()
    settings.remove("ToolConsoleSize")
    settings.sync()


def test_kde_auto_extension_default(tmp_path):
    import sys

    from dupeguru.qt import util

    if not sys.platform.startswith("linux"):
        return
    cfg = tmp_path / "kdeglobals"
    cfg.write_text(
        "[General]\n"
        "foo=bar\n\n"
        "[KFileDialog Settings]\n"
        "Automatically select filename extension=false\n"
        "Show hidden files=true\n"
    )
    assert util.ensure_kde_auto_extension_default(str(tmp_path)) is True
    text = cfg.read_text()
    assert "Automatically select filename extension=true" in text
    assert "Show hidden files=true" in text
    assert "foo=bar" in text
    # Already enabled: no write.
    assert util.ensure_kde_auto_extension_default(str(tmp_path)) is False

    # Missing key in the section is inserted as enabled.
    cfg.write_text("[KFileDialog Settings]\nShow hidden files=false\n")
    assert util.ensure_kde_auto_extension_default(str(tmp_path)) is True
    assert "Automatically select filename extension=true" in cfg.read_text()

    # No KFileDialog section: leave the file untouched.
    cfg.write_text("[General]\nfoo=bar\n")
    assert util.ensure_kde_auto_extension_default(str(tmp_path)) is False
    assert cfg.read_text() == "[General]\nfoo=bar\n"


def test_results_context_menu_offers_numbered_tools_and_overflow(qapp, monkeypatch, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QAction

    from dupeguru.core.external_tools import ExternalTool

    calls = []

    class FakeMenu:
        def __init__(self, parent=None):
            self._actions = []
            self.submenus = {}
            self.key_actions = {}

        def addAction(self, action):
            if isinstance(action, str):
                action = QAction(action)
            self._actions.append(action)
            return action

        def actions(self):
            return self._actions

        def addMenu(self, title):
            menu = FakeMenu()
            self.submenus[title] = menu
            return menu

        def register_key_action(self, action, key):
            self.key_actions[key] = action

        def add_key_action(self, action, key):
            self._actions.append(action)
            self.register_key_action(action, key)

        def addSeparator(self):
            pass

        def exec(self, pos):
            calls.append(self)

    class FakeResultWindow:
        def __init__(self):
            self.app = type("A", (), {})()
            self._view_selected_dupes = lambda: [object()]
            self._can_compare_popup = lambda: False
            self._enabled_tools = lambda: [ExternalTool(f"Tool{i}", f"cmd{i} %a") for i in range(1, 12)]
            self._compare_target = lambda: ("dupe", "group")
            self.actionCompare = QAction("Compare")
            self.actionOpenSelected = QAction("Open")
            self.actionRevealSelected = QAction("Reveal")
            self.actionSelectAll = QAction("Select All")
            self.actionMarkSelected = QAction("Mark Selected")
            self.actionCopyFilename = QAction("Copy filename")
            self.actionCopyFullPath = QAction("Copy full path")
            self.actionCopyParentDir = QAction("Copy parent dir")
            self.actionActions = type("Actions", (), {"menu": lambda _self: FakeMenu()})()

    from dupeguru.qt.result_window import ResultWindow

    monkeypatch.setattr("dupeguru.qt.result_window.ResultContextMenu", FakeMenu)
    rw = FakeResultWindow()
    ResultWindow.showContextMenu(rw, (0, 0))
    menu = calls[-1]
    direct = [action for action in menu.actions() if action.text().startswith("Open with")]
    assert [action.text() for action in direct[:3]] == ["Open with Tool1", "Open with Tool2", "Open with Tool3"]
    assert len(direct) == 9
    assert direct[0].text() == "Open with Tool1"
    assert direct[-1].text() == "Open with Tool9"
    # Digits 1-9 are registered as menu key accelerators like F/P/D.
    for position in range(9):
        key = int(Qt.Key.Key_1) + position
        assert menu.key_actions[key] is direct[position]
    overflow = menu.submenus["Open with ..."]
    assert [action.text() for action in overflow.actions()] == ["Open with Tool10", "Open with Tool11"]


def test_result_context_menu_digit_shortcut_triggers_tool(qapp):
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QAction, QKeyEvent
    from PyQt6.QtWidgets import QApplication

    from dupeguru.qt.result_window import ResultContextMenu

    menu = ResultContextMenu()
    triggered = []
    action = QAction("Open with Tool1", menu)
    action.triggered.connect(lambda: triggered.append(True))
    menu.add_key_action(action, int(Qt.Key.Key_1))
    key_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_1, Qt.KeyboardModifier.NoModifier, "1")
    QApplication.sendEvent(menu, key_event)
    qapp.processEvents()
    assert triggered == [True]
