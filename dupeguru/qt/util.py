# Created By: Virgil Dupras
# Created On: 2011-02-01
# Copyright 2015 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import io
import logging
import os
import os.path as op
import shutil
import sqlite3
import sys
from pathlib import Path

from PyQt6.QtCore import QSettings, QStandardPaths
from PyQt6.QtGui import QAction, QColor, QGuiApplication, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QMessageBox,
    QSizePolicy,
    QSpacerItem,
)

from dupeguru.core.util import executable_folder
from dupeguru.hscommon.plat import ISWINDOWS
from dupeguru.hscommon.util import first, sanitize_log_text

# Green used for reference rows/folders. Blue clashed with the default
# selection highlight color and was too dark on dark themes.
REFERENCE_GREEN = QColor(46, 204, 113)
SETTINGS_FILENAME = "settings.ini"


def move_to_screen_center(widget):
    frame = widget.frameGeometry()
    if QGuiApplication.screenAt(frame.center()) is None:
        # if center not on any screen use default screen
        screen = QGuiApplication.screens()[0].availableGeometry()
    else:
        screen = QGuiApplication.screenAt(frame.center()).availableGeometry()
    # moves to center of screen if partially off screen
    if screen.contains(frame) is False:
        # make sure the frame is not larger than screen
        # resize does not seem to take frame size into account (move does)
        widget.resize(frame.size().boundedTo(screen.size() - (frame.size() - widget.size())))
        frame = widget.frameGeometry()
        frame.moveCenter(screen.center())
        widget.move(frame.topLeft())


def vertical_spacer(size=None):
    if size:
        return QSpacerItem(1, size, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    else:
        return QSpacerItem(1, 1, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.MinimumExpanding)


def horizontal_spacer(size=None):
    if size:
        return QSpacerItem(size, 1, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    else:
        return QSpacerItem(1, 1, QSizePolicy.Policy.MinimumExpanding, QSizePolicy.Policy.Fixed)


def horizontal_wrap(widgets):
    """Wrap all widgets in `widgets` in a horizontal layout.

    If, instead of placing a widget in your list, you place an int or None, an horizontal spacer
    with the width corresponding to the int will be placed (0 or None means an expanding spacer).
    """
    layout = QHBoxLayout()
    for widget in widgets:
        if widget is None or isinstance(widget, int):
            layout.addItem(horizontal_spacer(size=widget))
        else:
            layout.addWidget(widget)
    return layout


def create_actions(actions, target):
    # actions are list of (name, shortcut, icon, desc, func)
    for name, shortcut, icon, desc, func in actions:
        action = QAction(target)
        if icon:
            action.setIcon(QIcon(QPixmap(":/" + icon)))
        if shortcut:
            action.setShortcut(shortcut)
        action.setText(desc)
        action.triggered.connect(func)
        setattr(target, name, action)


def set_accel_keys(menu):
    actions = menu.actions()
    titles = [a.text() for a in actions]
    available_characters = {c.lower() for s in titles for c in s if c.isalpha()}
    for action in actions:
        text = action.text()
        c = first(c for c in text if c.lower() in available_characters)
        if c is None:
            continue
        i = text.index(c)
        newtext = text[:i] + "&" + text[i:]
        available_characters.remove(c.lower())
        action.setText(newtext)


def get_appdata(portable=False):
    if portable:
        return op.join(executable_folder(), "data")
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    if not base:
        base = QStandardPaths.standardLocations(QStandardPaths.StandardLocation.AppDataLocation)[0]
    return op.join(base, "dupeguru")


def get_config_dir():
    """Directory for config and default file dialogs (cross-platform)."""
    if op.isfile(op.join(executable_folder(), SETTINGS_FILENAME)):
        return executable_folder()
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation)
    if not base:
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    return op.join(base, "dupeguru")


def ensure_config_dir():
    path = get_config_dir()
    os.makedirs(path, exist_ok=True)  # NOSONAR(S8707) app-owned config path
    return path


_KDE_SECTION = "[KFileDialog Settings]"
_KDE_AUTO_EXTENSION_KEY = "Automatically select filename extension"


def _find_kde_setting(lines):
    section_index = None
    key_index = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section_index = index if stripped == _KDE_SECTION else None
            continue
        if section_index is not None and "=" in line:
            key = line.split("=", 1)[0].strip()
            if key == _KDE_AUTO_EXTENSION_KEY:
                key_index = index
                break
    return section_index, key_index


def _enable_kde_auto_extension(lines, section_index, key_index):
    if key_index is not None:
        line = lines[key_index]
        body = line.rstrip("\r\n")
        ending = line[len(body) :]
        key, _sep, value = body.partition("=")
        if value.strip().lower() == "true":
            return False
        lines[key_index] = f"{key}=true{ending}"
        return True
    if section_index is None:
        return False
    header = lines[section_index]
    newline = header[len(header.rstrip("\r\n")) :] or "\n"
    lines.insert(section_index + 1, f"{_KDE_AUTO_EXTENSION_KEY}=true{newline}")
    return True


def ensure_kde_auto_extension_default(config_dir=None):
    """Enable KDE's 'Automatically select filename extension' by default.

    KDE's native QFileDialog reads this from ``kdeglobals``. When the
    [KFileDialog Settings] section exists and the option is false (or
    missing), set it to true so save dialogs start with extension
    auto-selection enabled. Other settings and formatting are preserved.
    Returns True when the file was changed.
    """
    if not sys.platform.startswith("linux"):
        return False
    if config_dir is None:
        config_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation)
    if not config_dir:
        return False
    path = op.join(config_dir, "kdeglobals")
    if not op.isfile(path):
        return False
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return False
    lines = text.splitlines(keepends=True)
    section_index, key_index = _find_kde_setting(lines)
    if not _enable_kde_auto_extension(lines, section_index, key_index):
        return False
    try:
        Path(path).write_text("".join(lines), encoding="utf-8")
    except OSError:
        return False
    return True


def _legacy_data_dir():
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return op.join(base, "Hardcoded Software", "dupeGuru")


def _legacy_config_dir():
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation)
    return op.join(base, "Hardcoded Software")


def _dir_has_entries(path):
    if not op.isdir(path):
        return False
    try:
        return any(os.scandir(path))
    except OSError:
        return False


def _copy_lowercase_names(source, destination):
    os.makedirs(destination, exist_ok=True)
    for entry in os.listdir(source):
        src = op.join(source, entry)
        dst = op.join(destination, entry.lower())
        if op.isdir(src):
            _copy_lowercase_names(src, dst)
        else:
            shutil.copy2(src, dst)


def copy_legacy_data(old_data, old_config, new_data, new_config):
    """Copy legacy Hardcoded Software files into the new dupeguru folders."""
    for source, destination in ((old_data, new_data), (old_config, new_config)):
        if op.isdir(source):
            _copy_lowercase_names(source, destination)


def migrate_lowercase_config_file():
    """Rename the previous camel-case QSettings file to lowercase."""
    config_dir = get_config_dir()
    old_path = op.join(config_dir, "dupeGuru.conf")
    new_path = op.join(config_dir, "dupeguru.conf")
    try:
        entries = os.listdir(config_dir)
    except OSError:
        return
    # Check the directory entries rather than Path.exists(): on case-insensitive
    # filesystems both names refer to the same file, so exists() would report
    # the lowercase name as already present and skip the rename.
    if "dupeGuru.conf" in entries and "dupeguru.conf" not in entries:
        try:
            os.rename(old_path, new_path)  # NOSONAR(S8707) app-owned config path
        except OSError:
            pass


CACHE_DATABASE_TABLES = {
    "hash_cache.db": "files",
    "cached_pictures.db": "pictures",
    "cached_pictures_draft.db": "pictures",
}


def _cache_database_info(path, table):
    """Return (row count, schema version) for a cache database without modifying it."""
    if not op.isfile(path):
        return 0, 0
    count = 0
    version = 0
    try:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            try:
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.Error:
                count = 0
            try:
                row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
                version = row[0] if row and row[0] is not None else 0
            except sqlite3.Error:
                version = 0
        finally:
            conn.close()
    except (OSError, sqlite3.Error):
        return 0, 0
    return count, version


def _relocate_cache_database(source, destination, table):
    os.makedirs(op.dirname(destination), exist_ok=True)  # NOSONAR(S8707) app-owned data path
    if not op.exists(destination):
        shutil.move(source, destination)
        return
    source_count, source_version = _cache_database_info(source, table)
    destination_count, destination_version = _cache_database_info(destination, table)
    if source_count > destination_count and source_version >= destination_version:
        os.replace(destination, destination + ".bak")  # NOSONAR(S8707) app-owned data path
        shutil.move(source, destination)
        return
    stale_destination = destination + ".from-config.bak"
    if op.exists(stale_destination):
        os.remove(stale_destination)  # NOSONAR(S8707) app-owned data path
    shutil.move(source, stale_destination)


def relocate_config_cache_databases():
    """Move cache databases mistakenly placed in the config folder to the data folder.

    The hash and picture caches live in the application data folder. If a user
    copies ``*.db`` files into the config folder (for example when transferring
    caches manually), scans would otherwise ignore those copies and create a
    second set of databases in the data folder. Relocate the known cache
    databases on startup, before the model opens any of them. If a destination
    database already exists, keep the more populated compatible database active
    and preserve the other one next to it as a ``.bak`` file.
    """
    config_dir = get_config_dir()
    data_dir = get_appdata()
    if op.abspath(config_dir) == op.abspath(data_dir):
        return False
    relocated = False
    for filename, table in CACHE_DATABASE_TABLES.items():
        source = op.join(config_dir, filename)
        if not op.isfile(source):
            continue
        destination = op.join(data_dir, filename)
        try:
            _relocate_cache_database(source, destination, table)
            relocated = True
        except OSError as e:
            logging.warning("Couldn't relocate cache database (%s)", type(e).__name__)
    return relocated


def offer_legacy_data_migration(parent=None):
    """Offer to copy data/config from the legacy Hardcoded Software dirs."""
    old_data = _legacy_data_dir()
    old_config = _legacy_config_dir()
    new_data = get_appdata()
    new_config = get_config_dir()
    if not (_dir_has_entries(old_data) or _dir_has_entries(old_config)):
        return False
    if _dir_has_entries(new_data) or _dir_has_entries(new_config):
        return False
    msg = (
        "Old dupeGuru data was found in:\n"
        f"{old_data}\n{old_config}\n\n"
        "Copy all files to the new locations?\n"
        f"{new_data}\n{new_config}"
    )
    answer = QMessageBox.question(
        parent,
        "Migrate dupeGuru data",
        msg,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.Yes,
    )
    if answer != QMessageBox.StandardButton.Yes:
        return False
    try:
        copy_legacy_data(old_data, old_config, new_data, new_config)
    except OSError as e:
        QMessageBox.warning(parent, "Migration failed", str(e))
        return False
    return True


class SanitizeLogFilter(logging.Filter):
    """Remove filesystem paths from debug.log records for privacy."""

    def filter(self, record):
        try:
            message = record.getMessage()
        except Exception:
            message = None
        if message is not None:
            sanitized = sanitize_log_text(message)
            if sanitized != message:
                record.msg = sanitized
                record.args = ()
        if record.exc_info:
            formatter = logging.Formatter()
            record.exc_text = sanitize_log_text(formatter.formatException(record.exc_info))
            record.exc_info = None
        return True


class SysWrapper(io.IOBase):
    def write(self, s):
        if s.strip():  # don't log empty stuff
            logging.warning(s)


def setup_qt_logging(level=logging.WARNING, log_to_stdout=False):
    # Under Qt, we log in "debug.log" in appdata. Moreover, when under cx_freeze, we have a
    # problem because sys.stdout and sys.stderr are None, so we need to replace them with a
    # wrapper that logs with the logging module.
    appdata = get_appdata()
    if not op.exists(appdata):
        os.makedirs(appdata)
    # Setup logging
    # Have to use full configuration over basicConfig as FileHandler encoding was not being set.
    filename = op.join(appdata, "debug.log") if not log_to_stdout else None
    log = logging.getLogger()
    log.setLevel(level)
    handler = logging.FileHandler(filename, "a", "utf-8")
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    handler.setFormatter(formatter)
    handler.addFilter(SanitizeLogFilter())
    log.addHandler(handler)
    if sys.stderr is None:  # happens under a cx_freeze environment
        sys.stderr = SysWrapper()
    if sys.stdout is None:
        sys.stdout = SysWrapper()


def escape_amp(s):
    # Returns `s` with escaped ampersand (& --> &&). QAction text needs to have & escaped because
    # that character is used to define "accel keys".
    return s.replace("&", "&&")


def create_qsettings():
    # Create a QSettings instance with the correct arguments.
    config_location = op.join(executable_folder(), SETTINGS_FILENAME)
    if op.isfile(config_location):
        settings = QSettings(config_location, QSettings.Format.IniFormat)
        settings.setValue("Portable", True)
    elif ISWINDOWS:
        # On windows use an ini file in the appdata folder instead of registry if possible as it
        # makes it easier for a user to clear it out when there are issues.
        settings = QSettings(op.join(get_appdata(), SETTINGS_FILENAME), QSettings.Format.IniFormat)
        settings.setValue("Portable", False)
    else:
        settings = QSettings()
        settings.setValue("Portable", False)
    return settings
