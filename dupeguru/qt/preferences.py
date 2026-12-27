# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2016 Hardcoded Software
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

from PyQt6.QtCore import QObject, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication, QDockWidget

from dupeguru.core.app import AppMode
from dupeguru.core.scanner import ScanType
from dupeguru.hscommon import trans
from dupeguru.hscommon.plat import ISLINUX, ISWINDOWS
from dupeguru.hscommon.util import tryint
from dupeguru.qt.util import REFERENCE_GREEN, create_qsettings


def get_langnames():
    tr = trans.trget("ui")
    return {
        "ar": tr("Arabic"),
        "cs": tr("Czech"),
        "de": tr("German"),
        "el": tr("Greek"),
        "en": tr("English"),
        "es": tr("Spanish"),
        "fr": tr("French"),
        "ga": tr("Irish"),
        "hy": tr("Armenian"),
        "it": tr("Italian"),
        "ja": tr("Japanese"),
        "ko": tr("Korean"),
        "ms": tr("Malay"),
        "nb": tr("Norwegian Bokmål"),
        "nl": tr("Dutch"),
        "pl": tr("Polish"),
        "pt_BR": tr("Brazilian"),
        "ru": tr("Russian"),
        "tr": tr("Turkish"),
        "uk": tr("Ukrainian"),
        "vi": tr("Vietnamese"),
        "zh_CN": tr("Chinese (Simplified)"),
        "zh_TW": tr("Chinese (Traditional)"),
    }


def _normalize_for_serialization(v):
    # QSettings doesn't consider set/tuple as "native" typs for serialization, so if we don't
    # change them into a list, we get a weird serialized QVariant value which isn't a very
    # "portable" value.
    if isinstance(v, (set, tuple)):
        v = list(v)
    if isinstance(v, list):
        v = [_normalize_for_serialization(item) for item in v]
    return v


def _adjust_after_deserialization(v):
    # In some cases, when reading from prefs, we end up with strings that are supposed to be
    # bool or int. Convert these.
    if isinstance(v, list):
        return [_adjust_after_deserialization(sub) for sub in v]
    if isinstance(v, str):
        # might be bool or int, try them
        if v == "true":
            return True
        elif v == "false":
            return False
        else:
            return tryint(v, v)
    return v


def _deserialize_dock_area(value):
    # QSettings can return Qt6 enum values as plain ints (or strings from older configs).
    if isinstance(value, Qt.DockWidgetArea):
        return value
    if isinstance(value, str):
        member = getattr(Qt.DockWidgetArea, value, None)
        if member is not None:
            return member
    try:
        return Qt.DockWidgetArea(int(value))
    except (TypeError, ValueError):
        return Qt.DockWidgetArea.BottomDockWidgetArea


class PreferencesBase(QObject):
    prefsChanged = pyqtSignal()

    def __init__(self):
        QObject.__init__(self)
        self.reset()
        self._settings = create_qsettings()

    def _load_values(self, settings):
        # Implemented in subclasses
        pass

    def get_rect(self, name, default=None):
        r = self.get_value(name, default)
        if r is not None:
            return QRect(*r)
        else:
            return None

    def get_value(self, name, default=None):
        if self._settings.contains(name):
            result = _adjust_after_deserialization(self._settings.value(name))
            if result is not None:
                return result
            else:
                # If result is None, but still present in self._settings, it usually means a value
                # like "@Invalid".
                return default
        else:
            return default

    def load(self):
        self.reset()
        self._load_values(self._settings)

    def reset(self):
        # Implemented in subclasses
        pass

    def _save_values(self, settings):
        # Implemented in subclasses
        pass

    def save(self):
        self._save_values(self._settings)
        self._settings.sync()

    def set_rect(self, name, r):
        # About QRect conversion:
        # I think Qt supports putting basic structures like QRect directly in QSettings, but I prefer not
        # to rely on it and stay with generic structures.
        if isinstance(r, QRect):
            rect_as_list = [r.x(), r.y(), r.width(), r.height()]
            self.set_value(name, rect_as_list)

    def set_value(self, name, value):
        self._settings.setValue(name, _normalize_for_serialization(value))

    def saveGeometry(self, name, widget):
        # We save geometry under a 7-sized int array: first item is a flag
        # for whether the widget is maximized, second item is a flag for whether
        # the widget is docked, third item is a Qt::DockWidgetArea enum value,
        # and the other 4 are (x, y, w, h).
        m = 1 if widget.isMaximized() else 0
        d = 1 if isinstance(widget, QDockWidget) and not widget.isFloating() else 0
        area = _deserialize_dock_area(widget.parent.dockWidgetArea(widget) if d else 0)
        r = widget.geometry()
        rect_as_list = [r.x(), r.y(), r.width(), r.height()]
        self.set_value(name, [m, d, area.value] + rect_as_list)

    def restoreGeometry(self, name, widget):
        geometry = self.get_value(name)
        if geometry and len(geometry) == 7:
            m, d, area, x, y, w, h = geometry
            if m:
                widget.setWindowState(Qt.WindowState.WindowMaximized)
            else:
                r = QRect(x, y, w, h)
                widget.setGeometry(r)
                if isinstance(widget, QDockWidget):
                    # Inform of the previous dock state and the area used
                    return bool(d), _deserialize_dock_area(area)
        return False, Qt.DockWidgetArea.NoDockWidgetArea


class Preferences(PreferencesBase):
    @staticmethod
    def _default_background_color():
        app = QApplication.instance()
        if app is not None:
            return app.palette().color(QPalette.ColorRole.Base)
        return QColor(Qt.GlobalColor.white)

    def _set_match_rotation(self, value):
        """Set the maximum picture rotation to match ("off"/"90"/"180"/"all").

        The legacy boolean ``match_rotated`` is kept in sync: True meant all
        eight orientations, so it maps to "all".
        """
        if value is True:
            rotation = "all"
        elif value is False or value is None:
            rotation = "off"
        elif isinstance(value, int):
            rotation = {0: "off", 1: "90", 2: "180", 3: "all", 90: "90", 180: "180", 360: "all"}.get(value, "off")
        else:
            text = str(value).strip().lower()
            rotation = {
                "off": "off",
                "none": "off",
                "false": "off",
                "0": "off",
                "90": "90",
                "±90": "90",
                "180": "180",
                "all": "all",
                "true": "all",
                "360": "all",
            }.get(text, "off")
        self.match_rotation = rotation
        self.match_rotated = rotation != "off"

    @property
    def match_rotation_mode(self):
        return {"off": 0, "90": 1, "180": 2, "all": 3}.get(getattr(self, "match_rotation", "off"), 0)

    def _load_platform_values(self, get):
        # The dark-style option only exists (and is only applied) on Windows;
        # elsewhere the platform theme is used as-is, so don't persist the key.
        if ISWINDOWS:
            self.use_dark_style = get("UseDarkStyle", False)
        else:
            self.use_dark_style = False
            if self._settings.contains("UseDarkStyle"):
                self._settings.remove("UseDarkStyle")
        # On Windows and MacOS, use internal icons by default
        self.details_dialog_override_theme_icons = (
            get("DetailsDialogOverrideThemeIcons", self.details_dialog_override_theme_icons) if ISLINUX else True
        )

    def _load_rotation(self, get):
        rotation = get("MatchRotation", None)
        if rotation is None:
            # Legacy boolean: True allowed all eight orientations.
            rotation = get("MatchRotated", False)
        self._set_match_rotation(rotation)

    def _snapshot_result_column_widths(self):
        # Snapshot saved result-column widths as of this load. Later saves
        # during the session (recreated result windows) must not change
        # whether the saved widths count as user-customized.
        self._result_column_saved_widths = {}
        for key in self._settings.allKeys():
            parts = key.split(".")
            if len(parts) == 3 and parts[0].startswith("ResultTable") and parts[1] == "Columns":
                value = self._settings.value(key)
                if isinstance(value, dict) and "width" in value:
                    self._result_column_saved_widths[(parts[0], parts[2])] = value["width"]

    def _apply_default_migrations(self, get):
        if not get("DefaultsMigration2", False):
            # One-time migration to the new defaults for configs saved by
            # earlier builds: reference rows use the default background
            # color instead of light gray, and details start embedded.
            # The marker saved below lets users change these afterwards.
            if self.result_table_ref_background_color == QColor(Qt.GlobalColor.lightGray):
                self.result_table_ref_background_color = self._default_background_color()
            self.details_dialog_embedded = True
        if not get("DefaultsMigration3", False):
            # One-time migration from the old pure-blue reference foreground.
            if self.result_table_ref_foreground_color == QColor(Qt.GlobalColor.blue):
                self.result_table_ref_foreground_color = REFERENCE_GREEN
        if not get("DefaultsMigration4", False):
            # One-time migration from the interim lighter blue to green;
            # green does not clash with the selection highlight color.
            if self.result_table_ref_foreground_color in (
                QColor(Qt.GlobalColor.blue),
                QColor(100, 170, 255),
            ):
                self.result_table_ref_foreground_color = REFERENCE_GREEN

    def _load_values(self, settings):
        get = self.get_value
        self.filter_hardness = get("FilterHardness", self.filter_hardness)
        self.max_workers = get("MaxWorkers", self.max_workers)
        self.use_jpeg_downscale = get("UsePictureDownscale", self.use_jpeg_downscale)
        self.mix_file_kind = get("MixFileKind", self.mix_file_kind)
        self.ignore_hardlink_matches = get("IgnoreHardlinkMatches", self.ignore_hardlink_matches)
        self.use_regexp = get("UseRegexp", self.use_regexp)
        self.remove_empty_folders = get("RemoveEmptyFolders", self.remove_empty_folders)
        self.rehash_ignore_mtime = get("RehashIgnoreMTime", self.rehash_ignore_mtime)
        self.include_exists_check = get("IncludeExistsCheck", self.include_exists_check)
        self.debug_mode = get("DebugMode", self.debug_mode)
        self.profile_scan = get("ProfileScan", self.profile_scan)
        self.destination_type = get("DestinationType", self.destination_type)
        self.custom_command = get("CustomCommand", self.custom_command)
        self.language = trans.normalize_language_code(get("Language", self.language))
        if not self.language and trans.installed_lang:
            self.language = trans.installed_lang
        self.portable = get("Portable", False)
        self._load_platform_values(get)
        self.use_native_dialogs = get("UseNativeDialogs", True)

        self.tableFontSize = get("TableFontSize", self.tableFontSize)
        self.reference_bold_font = get("ReferenceBoldFont", self.reference_bold_font)
        self.details_dialog_titlebar_enabled = get("DetailsDialogTitleBarEnabled", self.details_dialog_titlebar_enabled)
        self.details_dialog_embedded = get("DetailsDialogEmbedded", self.details_dialog_embedded)
        self.details_table_delta_foreground_color = get(
            "DetailsTableDeltaForegroundColor", self.details_table_delta_foreground_color
        )
        self.details_dialog_viewers_show_scrollbars = get(
            "DetailsDialogViewersShowScrollbars", self.details_dialog_viewers_show_scrollbars
        )

        self.result_table_ref_foreground_color = get(
            "ResultTableRefForegroundColor", self.result_table_ref_foreground_color
        )
        self.result_table_ref_background_color = get(
            "ResultTableRefBackgroundColor", self.result_table_ref_background_color
        )
        self.result_table_delta_foreground_color = get(
            "ResultTableDeltaForegroundColor", self.result_table_delta_foreground_color
        )

        self.resultWindowIsMaximized = get("ResultWindowIsMaximized", self.resultWindowIsMaximized)
        self.resultWindowRect = self.get_rect("ResultWindowRect", self.resultWindowRect)
        self.mainWindowIsMaximized = get("MainWindowIsMaximized", self.mainWindowIsMaximized)
        self.mainWindowRect = self.get_rect("MainWindowRect", self.mainWindowRect)
        self.directoriesWindowRect = self.get_rect("DirectoriesWindowRect", self.directoriesWindowRect)

        self.recentResults = get("RecentResults", self.recentResults)
        self.recentDirectories = get("RecentDirectories", self.recentDirectories)
        self.recentFolders = get("RecentFolders", self.recentFolders)
        self.tabs_default_pos = get("TabsDefaultPosition", self.tabs_default_pos)
        self.word_weighting = get("WordWeighting", self.word_weighting)
        self.match_similar = get("MatchSimilar", self.match_similar)
        self.ignore_small_files = get("IgnoreSmallFiles", self.ignore_small_files)
        self.small_file_threshold = get("SmallFileThreshold", self.small_file_threshold)
        self.ignore_large_files = get("IgnoreLargeFiles", self.ignore_large_files)
        self.large_file_threshold = get("LargeFileThreshold", self.large_file_threshold)
        self.big_file_partial_hashes = get("BigFilePartialHashes", self.big_file_partial_hashes)
        self.big_file_size_threshold = get("BigFileSizeThreshold", self.big_file_size_threshold)
        self.scan_tag_track = get("ScanTagTrack", self.scan_tag_track)
        self.scan_tag_artist = get("ScanTagArtist", self.scan_tag_artist)
        self.scan_tag_album = get("ScanTagAlbum", self.scan_tag_album)
        self.scan_tag_title = get("ScanTagTitle", self.scan_tag_title)
        self.scan_tag_genre = get("ScanTagGenre", self.scan_tag_genre)
        self.scan_tag_year = get("ScanTagYear", self.scan_tag_year)
        self.match_scaled = get("MatchScaled", self.match_scaled)
        self._load_rotation(get)
        self.result_table_checkering = get("ResultTableCheckering", self.result_table_checkering)
        self.result_table_group_checkering = get("ResultTableGroupCheckering", self.result_table_group_checkering)
        self._snapshot_result_column_widths()
        self._apply_default_migrations(get)

    def reset(self):
        self.filter_hardness = 95
        self.max_workers = 0
        self.use_jpeg_downscale = True
        self.mix_file_kind = True
        self.use_regexp = False
        self.ignore_hardlink_matches = False
        self.remove_empty_folders = False
        self.rehash_ignore_mtime = False
        self.include_exists_check = True
        self.debug_mode = False
        self.profile_scan = False
        self.destination_type = 1
        self.custom_command = ""
        self.language = trans.installed_lang if trans.installed_lang else ""
        self.use_dark_style = False
        self.use_native_dialogs = True

        self.tableFontSize = QApplication.font().pointSize()
        self.reference_bold_font = True
        self.details_dialog_titlebar_enabled = True
        self.details_dialog_embedded = True
        self.details_table_delta_foreground_color = QColor(250, 20, 20)  # red
        # By default use internal icons on platforms other than Linux for now
        self.details_dialog_override_theme_icons = False if not ISLINUX else True
        self.details_dialog_viewers_show_scrollbars = True
        self.result_table_ref_foreground_color = REFERENCE_GREEN
        self.result_table_ref_background_color = self._default_background_color()
        self.result_table_checkering = True
        self.result_table_group_checkering = False
        self.result_table_delta_foreground_color = QColor(255, 142, 40)  # orange
        self.resultWindowIsMaximized = False
        self.resultWindowRect = None
        self.directoriesWindowRect = None
        self.mainWindowRect = None
        self.mainWindowIsMaximized = False
        self.recentResults = []
        self.recentDirectories = []
        self.recentFolders = []

        self.tabs_default_pos = True
        self.word_weighting = True
        self.match_similar = False
        self.ignore_small_files = True
        self.small_file_threshold = 10  # KB
        self.ignore_large_files = False
        self.large_file_threshold = 1000  # MB
        self.big_file_partial_hashes = False
        self.big_file_size_threshold = 100  # MB
        self.scan_tag_track = False
        self.scan_tag_artist = True
        self.scan_tag_album = True
        self.scan_tag_title = True
        self.scan_tag_genre = False
        self.scan_tag_year = False
        self.match_scaled = False
        self._set_match_rotation("off")

    def _save_values(self, settings):
        set_ = self.set_value
        set_("FilterHardness", self.filter_hardness)
        set_("MaxWorkers", self.max_workers)
        set_("UsePictureDownscale", self.use_jpeg_downscale)
        set_("MixFileKind", self.mix_file_kind)
        set_("IgnoreHardlinkMatches", self.ignore_hardlink_matches)
        set_("UseRegexp", self.use_regexp)
        set_("RemoveEmptyFolders", self.remove_empty_folders)
        set_("RehashIgnoreMTime", self.rehash_ignore_mtime)
        set_("IncludeExistsCheck", self.include_exists_check)
        set_("DebugMode", self.debug_mode)
        set_("ProfileScan", self.profile_scan)
        set_("DestinationType", self.destination_type)
        set_("CustomCommand", self.custom_command)
        set_("Language", self.language)
        set_("Portable", self.portable)
        if ISWINDOWS:
            set_("UseDarkStyle", self.use_dark_style)
        set_("DefaultsMigration2", True)
        set_("DefaultsMigration3", True)
        set_("DefaultsMigration4", True)
        set_("UseNativeDialogs", self.use_native_dialogs)

        set_("TableFontSize", self.tableFontSize)
        set_("ReferenceBoldFont", self.reference_bold_font)
        set_("DetailsDialogTitleBarEnabled", self.details_dialog_titlebar_enabled)
        set_("DetailsDialogEmbedded", self.details_dialog_embedded)
        set_("DetailsDialogOverrideThemeIcons", self.details_dialog_override_theme_icons)
        set_("DetailsDialogViewersShowScrollbars", self.details_dialog_viewers_show_scrollbars)
        set_("DetailsTableDeltaForegroundColor", self.details_table_delta_foreground_color)
        set_("ResultTableRefForegroundColor", self.result_table_ref_foreground_color)
        set_("ResultTableRefBackgroundColor", self.result_table_ref_background_color)
        set_("ResultTableCheckering", self.result_table_checkering)
        set_("ResultTableGroupCheckering", self.result_table_group_checkering)
        set_("ResultTableDeltaForegroundColor", self.result_table_delta_foreground_color)
        set_("ResultWindowIsMaximized", self.resultWindowIsMaximized)
        set_("MainWindowIsMaximized", self.mainWindowIsMaximized)
        self.set_rect("ResultWindowRect", self.resultWindowRect)
        self.set_rect("MainWindowRect", self.mainWindowRect)
        self.set_rect("DirectoriesWindowRect", self.directoriesWindowRect)
        set_("RecentResults", self.recentResults)
        set_("RecentDirectories", self.recentDirectories)
        set_("RecentFolders", self.recentFolders)

        set_("TabsDefaultPosition", self.tabs_default_pos)
        set_("WordWeighting", self.word_weighting)
        set_("MatchSimilar", self.match_similar)
        set_("IgnoreSmallFiles", self.ignore_small_files)
        set_("SmallFileThreshold", self.small_file_threshold)
        set_("IgnoreLargeFiles", self.ignore_large_files)
        set_("LargeFileThreshold", self.large_file_threshold)
        set_("BigFilePartialHashes", self.big_file_partial_hashes)
        set_("BigFileSizeThreshold", self.big_file_size_threshold)
        set_("ScanTagTrack", self.scan_tag_track)
        set_("ScanTagArtist", self.scan_tag_artist)
        set_("ScanTagAlbum", self.scan_tag_album)
        set_("ScanTagTitle", self.scan_tag_title)
        set_("ScanTagGenre", self.scan_tag_genre)
        set_("ScanTagYear", self.scan_tag_year)
        set_("MatchScaled", self.match_scaled)
        set_("MatchRotated", self.match_rotated)
        set_("MatchRotation", self.match_rotation)

    # scan_type is special because we save it immediately when we set it.
    def get_scan_type(self, app_mode):
        if app_mode == AppMode.PICTURE:
            return self.get_value("ScanTypePicture", ScanType.FUZZYBLOCK)
        elif app_mode == AppMode.MUSIC:
            return self.get_value("ScanTypeMusic", ScanType.TAG)
        else:
            return self.get_value("ScanTypeStandard", ScanType.CONTENTS)

    def set_scan_type(self, app_mode, value):
        if app_mode == AppMode.PICTURE:
            self.set_value("ScanTypePicture", value)
        elif app_mode == AppMode.MUSIC:
            self.set_value("ScanTypeMusic", value)
        else:
            self.set_value("ScanTypeStandard", value)
