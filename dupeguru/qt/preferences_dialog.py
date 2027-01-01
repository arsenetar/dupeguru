# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import os
from enum import Flag, auto

from PyQt6.QtCore import QSize, Qt, pyqtSlot
from PyQt6.QtGui import QColor, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpacerItem,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from dupeguru.core.app import AppMode
from dupeguru.core.external_tools import ExternalTool, load_diff_tool, load_tools, save_diff_tool, save_tools
from dupeguru.hscommon import desktop, plat
from dupeguru.hscommon.plat import ISLINUX
from dupeguru.hscommon.trans import trget
from dupeguru.qt.preferences import Preferences, get_langnames
from dupeguru.qt.tools_panel import ToolsPanel
from dupeguru.qt.util import horizontal_wrap, move_to_screen_center

tr = trget("ui")


class Sections(Flag):
    """Filter blocks of preferences when reset or loaded"""

    GENERAL = auto()
    DISPLAY = auto()
    ADVANCED = auto()
    DEBUG = auto()
    TOOLS = auto()
    ALL = GENERAL | DISPLAY | ADVANCED | DEBUG | TOOLS


class PreferencesDialogBase(QDialog):
    APP_MODE: int | None = None

    def __init__(self, parent, app, **kwargs):
        flags = Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowSystemMenuHint
        super().__init__(parent, flags, **kwargs)
        self.app = app
        self.supportedLanguages = dict(sorted(get_langnames().items(), key=lambda item: item[1]))
        self._setupUi()

        self.filterHardnessSlider.valueChanged["int"].connect(self.filterHardnessLabel.setNum)
        self.debug_location_label.linkActivated.connect(desktop.open_path)
        self.buttonBox.clicked.connect(self.buttonClicked)
        self.buttonBox.accepted.connect(self.accept)
        self.buttonBox.rejected.connect(self.reject)

    def _setupFilterHardnessBox(self):
        self.filterHardnessHLayout = QHBoxLayout()
        self.filterHardnessLabel = QLabel(self)
        self.filterHardnessLabel.setText(tr("Filter Hardness:"))
        self.filterHardnessLabel.setMinimumSize(QSize(0, 0))
        self.filterHardnessHLayout.addWidget(self.filterHardnessLabel)
        self.filterHardnessVLayout = QVBoxLayout()
        self.filterHardnessVLayout.setSpacing(0)
        self.filterHardnessHLayoutSub1 = QHBoxLayout()
        self.filterHardnessHLayoutSub1.setSpacing(12)
        self.filterHardnessSlider = QSlider(self)
        size_policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        size_policy.setHorizontalStretch(0)
        size_policy.setVerticalStretch(0)
        size_policy.setHeightForWidth(self.filterHardnessSlider.sizePolicy().hasHeightForWidth())
        self.filterHardnessSlider.setSizePolicy(size_policy)
        self.filterHardnessSlider.setMinimum(1)
        self.filterHardnessSlider.setMaximum(100)
        self.filterHardnessSlider.setTracking(True)
        self.filterHardnessSlider.setOrientation(Qt.Orientation.Horizontal)
        self.filterHardnessHLayoutSub1.addWidget(self.filterHardnessSlider)
        self.filterHardnessLabel = QLabel(self)
        self.filterHardnessLabel.setText("100")
        self.filterHardnessLabel.setMinimumSize(QSize(21, 0))
        self.filterHardnessHLayoutSub1.addWidget(self.filterHardnessLabel)
        self.filterHardnessVLayout.addLayout(self.filterHardnessHLayoutSub1)
        self.filterHardnessHLayoutSub2 = QHBoxLayout()
        self.filterHardnessHLayoutSub2.setContentsMargins(-1, 0, -1, -1)
        self.moreResultsLabel = QLabel(self)
        self.moreResultsLabel.setText(tr("More Results"))
        self.filterHardnessHLayoutSub2.addWidget(self.moreResultsLabel)
        spacer_item = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.filterHardnessHLayoutSub2.addItem(spacer_item)
        self.fewerResultsLabel = QLabel(self)
        self.fewerResultsLabel.setText(tr("Fewer Results"))
        self.filterHardnessHLayoutSub2.addWidget(self.fewerResultsLabel)
        self.filterHardnessVLayout.addLayout(self.filterHardnessHLayoutSub2)
        self.filterHardnessHLayout.addLayout(self.filterHardnessVLayout)

    def _setupBottomPart(self):
        # The bottom part of the pref panel is always the same in all editions.
        self.copyMoveLabel = QLabel(self)
        self.copyMoveLabel.setText(tr("Copy and Move:"))
        self.widgetsVLayout.addWidget(self.copyMoveLabel)
        self.copyMoveDestinationComboBox = QComboBox(self)
        self.copyMoveDestinationComboBox.addItem(tr("Right in destination"))
        self.copyMoveDestinationComboBox.addItem(tr("Recreate relative path"))
        self.copyMoveDestinationComboBox.addItem(tr("Recreate absolute path"))
        self.widgetsVLayout.addWidget(self.copyMoveDestinationComboBox)
        self.customCommandLabel = QLabel(self)
        # xgettext: placeholders:%d:%r
        self.customCommandLabel.setText(tr("Custom Command (arguments: %d for dupe, %r for ref):"))
        self.widgetsVLayout.addWidget(self.customCommandLabel)
        self.customCommandEdit = QLineEdit(self)
        self.widgetsVLayout.addWidget(self.customCommandEdit)

    def _setupDisplayPage(self):
        self.ui_groupbox = QGroupBox("&" + tr("General Interface"))
        layout = QVBoxLayout()
        self.languageLabel = QLabel(tr("Language:"), self)
        self.languageComboBox = QComboBox(self)
        for lang_code, lang_str in self.supportedLanguages.items():
            self.languageComboBox.addItem(lang_str, userData=lang_code)
        layout.addLayout(horizontal_wrap([self.languageLabel, self.languageComboBox, None]))
        self._setupAddCheckbox(
            "tabs_default_pos",
            tr("Use default position for tab bar (requires restart)"),
        )
        self.tabs_default_pos.setToolTip(
            tr(
                "Place the tab bar below the main menu instead of next to it\n\
On MacOS, the tab bar will fill up the window's width instead."
            )
        )
        layout.addWidget(self.tabs_default_pos)
        self._setupAddCheckbox(
            "use_native_dialogs",
            tr("Use native OS dialogs"),
        )
        self.use_native_dialogs.setToolTip(
            tr(
                "For actions such as file/folder selection use the OS native dialogs.\n\
Some native dialogs have limited functionality."
            )
        )
        layout.addWidget(self.use_native_dialogs)
        self._setupAddCheckbox(
            "result_table_checkering",
            tr("Checkering in Results table"),
        )
        self.result_table_checkering.setToolTip(
            tr("Alternate row background colors in the Results table, like in the Directories list.")
        )
        layout.addWidget(self.result_table_checkering)
        if plat.ISWINDOWS:
            self._setupAddCheckbox("use_dark_style", tr("Use dark style"))
            layout.addWidget(self.use_dark_style)
        self.ui_groupbox.setLayout(layout)
        self.displayVLayout.addWidget(self.ui_groupbox)

        gridlayout = QGridLayout()
        gridlayout.setColumnStretch(2, 2)
        formlayout = QFormLayout()
        result_groupbox = QGroupBox("&" + tr("Result Table"))
        self.fontSizeSpinBox = QSpinBox()
        self.fontSizeSpinBox.setMinimum(5)
        formlayout.addRow(tr("Font size:"), self.fontSizeSpinBox)
        self._setupAddCheckbox("reference_bold_font", tr("Use bold font for references"))
        formlayout.addRow(self.reference_bold_font)
        self._setupAddCheckbox("result_table_group_checkering", tr("Group checkering"))
        self.result_table_group_checkering.setToolTip(
            tr("Alternate background colors between duplicate groups instead of every row.")
        )
        formlayout.addRow(self.result_table_group_checkering)
        self.result_table_checkering.toggled.connect(self.result_table_group_checkering.setEnabled)
        self.result_table_group_checkering.setEnabled(False)

        self.result_table_ref_foreground_color = ColorPickerButton(self)
        formlayout.addRow(tr("Reference foreground color:"), self.result_table_ref_foreground_color)
        self.result_table_ref_background_color = ColorPickerButton(self)
        formlayout.addRow(tr("Reference background color:"), self.result_table_ref_background_color)
        self.result_table_delta_foreground_color = ColorPickerButton(self)
        formlayout.addRow(tr("Delta foreground color:"), self.result_table_delta_foreground_color)
        formlayout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        # Keep same vertical spacing as parent layout for consistency
        formlayout.setVerticalSpacing(self.displayVLayout.spacing())
        gridlayout.addLayout(formlayout, 0, 0)
        result_groupbox.setLayout(gridlayout)
        self.displayVLayout.addWidget(result_groupbox)

        details_groupbox = QGroupBox("&" + tr("Details Window"))
        self.details_groupbox_layout = QVBoxLayout()
        self._setupAddCheckbox(
            "details_dialog_titlebar_enabled",
            tr("Show the title bar and can be docked"),
        )
        self.details_dialog_titlebar_enabled.setToolTip(
            tr(
                "While the title bar is hidden, \
use the modifier key to drag the floating window around"
            )
            if ISLINUX
            else tr("The title bar can only be disabled while the window is docked")
        )
        self.details_groupbox_layout.addWidget(self.details_dialog_titlebar_enabled)
        gridlayout = QGridLayout()
        formlayout = QFormLayout()
        self.details_table_delta_foreground_color = ColorPickerButton(self)
        # Padding on the right side and space between label and widget to keep it somewhat consistent across themes
        gridlayout.setColumnStretch(1, 1)
        formlayout.setHorizontalSpacing(50)
        formlayout.addRow(tr("Delta foreground color:"), self.details_table_delta_foreground_color)
        gridlayout.addLayout(formlayout, 0, 0)
        self.details_groupbox_layout.addLayout(gridlayout)
        details_groupbox.setLayout(self.details_groupbox_layout)
        self.displayVLayout.addWidget(details_groupbox)

    def _setup_advanced_page(self):
        tab_label = QLabel(
            tr(
                "These options are for advanced users or for very specific situations, \
most users should not have to modify these."
            ),
            wordWrap=True,
        )
        self.advanced_vlayout.addWidget(tab_label)
        self._setupAddCheckbox("include_exists_check_box", tr("Include existence check after scan completion"))
        self.advanced_vlayout.addWidget(self.include_exists_check_box)
        self._setupAddCheckbox("rehash_ignore_mtime_box", tr("Ignore difference in mtime when loading cached digests"))
        self.advanced_vlayout.addWidget(self.rehash_ignore_mtime_box)
        worker_form = QFormLayout()
        self.max_workers_spinbox = QSpinBox(self)
        self.max_workers_spinbox.setRange(0, max(1, os.cpu_count() or 1))
        self.max_workers_spinbox.setSpecialValueText(tr("Automatic"))
        self.max_workers_spinbox.setToolTip(
            tr("Maximum number of worker processes used for picture analysis (Automatic uses all CPU cores).")
        )
        worker_form.addRow(tr("Picture analysis workers:"), self.max_workers_spinbox)
        self.advanced_vlayout.addLayout(worker_form)

        cache_group = QGroupBox(tr("Cache databases"))
        cache_layout = QVBoxLayout()
        cache_label = QLabel(
            tr(
                "Picture analysis blocks and file hashes are cached in databases in the application data folder. "
                "Clearing a cache forces the corresponding data to be recomputed on the next scan."
            ),
            wordWrap=True,
        )
        cache_layout.addWidget(cache_label)
        cache_buttons = QHBoxLayout()
        self.clearPictureCacheButton = QPushButton(tr("Clear Picture Cache"))
        self.clearPictureCacheButton.setToolTip(
            tr("Delete the cached picture analysis blocks and cached picture matches.")
        )
        self.clearPictureCacheButton.clicked.connect(self.clearPictureCacheTriggered)
        cache_buttons.addWidget(self.clearPictureCacheButton)
        self.clearHashCacheButton = QPushButton(tr("Clear File Hash Cache"))
        self.clearHashCacheButton.setToolTip(tr("Delete cached file hashes used by Contents scans."))
        self.clearHashCacheButton.clicked.connect(self.clearHashCacheTriggered)
        cache_buttons.addWidget(self.clearHashCacheButton)
        cache_layout.addLayout(cache_buttons)
        cache_group.setLayout(cache_layout)
        self.advanced_vlayout.addWidget(cache_group)
        self._setupDebugSection()

    def _setupDebugSection(self):
        self.debug_group = QGroupBox(tr("Debug"))
        debug_layout = QVBoxLayout()
        self._setupAddCheckbox("debugModeBox", tr("Debug mode (restart required)"), self.debug_group)
        self._setupAddCheckbox("profile_scan_box", tr("Profile scan operation"), self.debug_group)
        self.profile_scan_box.setToolTip(
            tr(
                "Profile the scan operation and write stage timings to the debug log and a .profile file "
                "for optimization."
            )
        )
        debug_layout.addWidget(self.debugModeBox)
        debug_layout.addWidget(self.profile_scan_box)
        self.debug_location_label = QLabel(
            # xgettext: safe-html
            tr('Logs located in: <a href="{}">{}</a>').format(self.app.model.appdata, self.app.model.appdata),
            wordWrap=True,
        )
        debug_layout.addWidget(self.debug_location_label)
        self.debug_group.setLayout(debug_layout)
        self.advanced_vlayout.addWidget(self.debug_group)

    def _cache_operation_running(self):
        progress_window = getattr(self.app.model, "progress_window", None)
        return bool(getattr(progress_window, "_job_running", False))

    def clearPictureCacheTriggered(self):
        title = tr("Clear Picture Cache")
        if self._cache_operation_running():
            QMessageBox.information(
                self,
                title,
                tr("Wait for the current operation to finish before clearing the cache."),
            )
            return
        if not self.app.confirm(
            title,
            tr(
                "Do you really want to clear the picture analysis cache? "
                "Pictures will be analyzed again on the next scan."
            ),
            QMessageBox.StandardButton.No,
        ):
            return
        self.app.model.clear_picture_cache()
        QMessageBox.information(self, title, tr("Picture analysis cache cleared."))

    def clearHashCacheTriggered(self):
        title = tr("Clear File Hash Cache")
        if self._cache_operation_running():
            QMessageBox.information(
                self,
                title,
                tr("Wait for the current operation to finish before clearing the cache."),
            )
            return
        if not self.app.confirm(
            title,
            tr("Do you really want to clear the file hash cache? Files will be hashed again on the next scan."),
            QMessageBox.StandardButton.No,
        ):
            return
        self.app.model.clear_hash_cache()
        QMessageBox.information(self, title, tr("File hash cache cleared."))

    def _setupPictureDownscaleCheckbox(self, layout=None, parent=None):
        if layout is None:
            layout = self.widgetsVLayout
        self._setupAddCheckbox("use_jpeg_downscale_box", tr("Use faster picture downscale"), parent)
        self.use_jpeg_downscale_box.setToolTip(
            tr(
                "Decode supported pictures at reduced resolution for faster analysis. "
                "Results near the threshold may differ by ~1%."
            )
        )
        layout.addWidget(self.use_jpeg_downscale_box)

    def _setupAddCheckbox(self, name, label, parent=None):
        if parent is None:
            parent = self
        cb = QCheckBox(parent)
        cb.setText(label)
        setattr(self, name, cb)

    def _setupPreferenceWidgets(self):
        # Edition-specific
        pass

    def _setupUi(self):
        self.setWindowTitle(tr("Options"))
        self.setSizeGripEnabled(False)
        self.setModal(True)
        self.mainVLayout = QVBoxLayout(self)
        self.tabwidget = QTabWidget()
        self.page_general = QWidget()
        self.page_display = QWidget()
        self.page_advanced = QWidget()
        self.widgetsVLayout = QVBoxLayout()
        self.page_general.setLayout(self.widgetsVLayout)
        self.displayVLayout = QVBoxLayout()
        self.displayVLayout.setSpacing(5)  # arbitrary value, might conflict with style
        self.page_display.setLayout(self.displayVLayout)
        self.advanced_vlayout = QVBoxLayout()
        self.page_advanced.setLayout(self.advanced_vlayout)
        mode = self.APP_MODE
        if mode is None:
            mode = getattr(self.app.model, "app_mode", AppMode.STANDARD)
        mode_name = {
            AppMode.STANDARD: tr("Standard"),
            AppMode.MUSIC: tr("Music"),
            AppMode.PICTURE: tr("Picture"),
        }.get(mode, tr("Standard"))
        self.generalModeLabel = QLabel(
            tr("Specific to Application Mode: {}. This page will change for other modes.").format(mode_name),
            self.page_general,
        )
        self.generalModeLabel.setWordWrap(True)
        self.widgetsVLayout.addWidget(self.generalModeLabel)
        self._setupPreferenceWidgets()
        self._setupDisplayPage()
        self._setup_advanced_page()
        self.page_tools = QWidget()
        tools_layout = QVBoxLayout(self.page_tools)
        tools_layout.setContentsMargins(0, 0, 0, 0)
        self.tools_panel = ToolsPanel(self.page_tools)
        tools_layout.addWidget(self.tools_panel)
        self.buttonBox = QDialogButtonBox(self)
        self.buttonBox.setStandardButtons(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        self.mainVLayout.addWidget(self.tabwidget)
        self.mainVLayout.addWidget(self.buttonBox)
        self.layout().setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self.tabwidget.addTab(self.page_general, tr("General"))
        self.tabwidget.addTab(self.page_display, tr("Display"))
        self.tabwidget.addTab(self.page_tools, tr("Tools"))
        self.tabwidget.addTab(self.page_advanced, tr("Advanced"))
        self.displayVLayout.addStretch(0)
        self.widgetsVLayout.addStretch(0)
        self.advanced_vlayout.addStretch(0)

    def _load(self, prefs, setchecked, section):
        # Edition-specific
        pass

    def _save(self, prefs, ischecked):
        # Edition-specific
        pass

    def load(self, prefs=None, section=Sections.ALL):
        if prefs is None:
            prefs = self.app.prefs

        def setchecked(cb, b):
            cb.setCheckState(Qt.CheckState.Checked if b else Qt.CheckState.Unchecked)

        if section & Sections.GENERAL:
            self.filterHardnessSlider.setValue(prefs.filter_hardness)
            self.filterHardnessLabel.setNum(prefs.filter_hardness)
            setchecked(self.mixFileKindBox, prefs.mix_file_kind)
            setchecked(self.useRegexpBox, prefs.use_regexp)
            setchecked(self.removeEmptyFoldersBox, prefs.remove_empty_folders)
            setchecked(self.ignoreHardlinkMatches, prefs.ignore_hardlink_matches)
            self.copyMoveDestinationComboBox.setCurrentIndex(prefs.destination_type)
            self.customCommandEdit.setText(prefs.custom_command)
            setchecked(self.use_jpeg_downscale_box, prefs.use_jpeg_downscale)
        if section & Sections.DISPLAY:
            setchecked(self.reference_bold_font, prefs.reference_bold_font)
            setchecked(self.tabs_default_pos, prefs.tabs_default_pos)
            setchecked(self.use_native_dialogs, prefs.use_native_dialogs)
            if plat.ISWINDOWS:
                setchecked(self.use_dark_style, prefs.use_dark_style)
            setchecked(self.result_table_checkering, prefs.result_table_checkering)
            setchecked(self.result_table_group_checkering, prefs.result_table_group_checkering)
            self.result_table_group_checkering.setEnabled(prefs.result_table_checkering)
            setchecked(
                self.details_dialog_titlebar_enabled,
                prefs.details_dialog_titlebar_enabled,
            )
            self.fontSizeSpinBox.setValue(prefs.tableFontSize)
            self.details_table_delta_foreground_color.setColor(prefs.details_table_delta_foreground_color)
            self.result_table_ref_foreground_color.setColor(prefs.result_table_ref_foreground_color)
            self.result_table_ref_background_color.setColor(prefs.result_table_ref_background_color)
            self.result_table_delta_foreground_color.setColor(prefs.result_table_delta_foreground_color)
            try:
                selected_lang = self.supportedLanguages[self.app.prefs.language]
            except KeyError:
                selected_lang = self.supportedLanguages["en"]
            self.languageComboBox.setCurrentText(selected_lang)
        if section & Sections.ADVANCED:
            setchecked(self.rehash_ignore_mtime_box, prefs.rehash_ignore_mtime)
            setchecked(self.include_exists_check_box, prefs.include_exists_check)
            self.max_workers_spinbox.setValue(prefs.max_workers)
        if section & Sections.DEBUG:
            setchecked(self.debugModeBox, prefs.debug_mode)
            setchecked(self.profile_scan_box, prefs.profile_scan)
        if section & Sections.TOOLS:
            # A fresh Preferences (reset-to-defaults) shares the same settings
            # file, so detect that case and start from an empty tool list
            # with the default (auto-detecting) diff tool.
            if prefs is not self.app.prefs:
                self.tools_panel.set_tools([], ExternalTool(name="Diff Tool", command="", is_diff=True))
            else:
                self.tools_panel.set_tools(
                    load_tools(self.app.prefs._settings), load_diff_tool(self.app.prefs._settings)
                )
        self._load(prefs, setchecked, section)

    def save(self):
        prefs = self.app.prefs
        prefs.filter_hardness = self.filterHardnessSlider.value()

        def ischecked(cb):
            return cb.checkState() == Qt.CheckState.Checked

        prefs.mix_file_kind = ischecked(self.mixFileKindBox)
        prefs.use_regexp = ischecked(self.useRegexpBox)
        prefs.remove_empty_folders = ischecked(self.removeEmptyFoldersBox)
        prefs.ignore_hardlink_matches = ischecked(self.ignoreHardlinkMatches)
        prefs.rehash_ignore_mtime = ischecked(self.rehash_ignore_mtime_box)
        prefs.include_exists_check = ischecked(self.include_exists_check_box)
        prefs.use_jpeg_downscale = ischecked(self.use_jpeg_downscale_box)
        prefs.max_workers = self.max_workers_spinbox.value()
        prefs.debug_mode = ischecked(self.debugModeBox)
        prefs.profile_scan = ischecked(self.profile_scan_box)
        prefs.reference_bold_font = ischecked(self.reference_bold_font)
        prefs.details_dialog_titlebar_enabled = ischecked(self.details_dialog_titlebar_enabled)
        prefs.details_table_delta_foreground_color = self.details_table_delta_foreground_color.color
        prefs.result_table_ref_foreground_color = self.result_table_ref_foreground_color.color
        prefs.result_table_ref_background_color = self.result_table_ref_background_color.color
        prefs.result_table_delta_foreground_color = self.result_table_delta_foreground_color.color
        prefs.destination_type = self.copyMoveDestinationComboBox.currentIndex()
        prefs.custom_command = str(self.customCommandEdit.text())
        prefs.tableFontSize = self.fontSizeSpinBox.value()
        prefs.tabs_default_pos = ischecked(self.tabs_default_pos)
        prefs.use_native_dialogs = ischecked(self.use_native_dialogs)
        prefs.result_table_checkering = ischecked(self.result_table_checkering)
        prefs.result_table_group_checkering = ischecked(self.result_table_group_checkering)
        if plat.ISWINDOWS:
            prefs.use_dark_style = ischecked(self.use_dark_style)
        lang_code = self.languageComboBox.currentData()
        old_lang_code = self.app.prefs.language
        if old_lang_code not in self.supportedLanguages.keys():
            old_lang_code = "en"
        if lang_code != old_lang_code:
            QMessageBox.information(
                self,
                "",
                tr("dupeGuru has to restart for language changes to take effect."),
            )
        self.app.prefs.language = lang_code
        self._save(prefs, ischecked)
        save_tools(self.tools_panel.tools(), prefs._settings)
        save_diff_tool(self.tools_panel.diff_tool(), prefs._settings)

    def resetToDefaults(self, section_to_update):
        self.load(Preferences(), section_to_update)

    # --- Events
    def buttonClicked(self, button):
        role = self.buttonBox.buttonRole(button)
        if role == QDialogButtonBox.ButtonRole.ResetRole:
            current_tab = self.tabwidget.currentWidget()
            section_to_update = Sections.ALL
            if current_tab is self.page_general:
                section_to_update = Sections.GENERAL
            if current_tab is self.page_display:
                section_to_update = Sections.DISPLAY
            if current_tab is self.page_advanced:
                section_to_update = Sections.ADVANCED | Sections.DEBUG
            if current_tab is self.page_tools:
                section_to_update = Sections.TOOLS
            self.resetToDefaults(section_to_update)

    def showEvent(self, event):
        # have to do this here as the frameGeometry is not correct until shown
        move_to_screen_center(self)
        super().showEvent(event)


class ColorPickerButton(QPushButton):
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent
        self.color = None
        self.clicked.connect(self.onClicked)

    @pyqtSlot()
    def onClicked(self):
        color = QColorDialog.getColor(
            self.color if self.color is not None else QColor(Qt.GlobalColor.white), self.parent
        )
        self.setColor(color)

    def setColor(self, color):
        size = QSize(16, 16)
        px = QPixmap(size)
        if color is None:
            size.width = 0
            size.height = 0
        elif not color.isValid():
            return
        else:
            self.color = color
            px.fill(color)
        self.setIcon(QIcon(px))
