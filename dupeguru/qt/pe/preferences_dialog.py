# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html


from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel

from dupeguru.core.app import AppMode
from dupeguru.core.scanner import ScanType
from dupeguru.hscommon.plat import ISLINUX
from dupeguru.hscommon.trans import trget
from dupeguru.qt.preferences_dialog import PreferencesDialogBase

tr = trget("ui")


class PreferencesDialog(PreferencesDialogBase):
    APP_MODE = AppMode.PICTURE

    def _setupPreferenceWidgets(self):
        self._setupFilterHardnessBox()
        self.widgetsVLayout.addLayout(self.filterHardnessHLayout)
        self._setupAddCheckbox("matchScaledBox", tr("Match pictures of different dimensions"))
        self.widgetsVLayout.addWidget(self.matchScaledBox)
        self.matchRotationLayout = QHBoxLayout()
        self.matchRotationLabel = QLabel(tr("Match rotated pictures (max rotation):"), self)
        self.matchRotationLayout.addWidget(self.matchRotationLabel)
        self.matchRotationComboBox = QComboBox(self)
        for label, value in (
            (tr("Off"), "off"),
            (tr("Up to 90°"), "90"),
            (tr("Up to 180°"), "180"),
            (tr("All orientations"), "all"),
        ):
            self.matchRotationComboBox.addItem(label, userData=value)
        self.matchRotationComboBox.setToolTip(
            tr(
                "Maximum rotation allowed between matched pictures. "
                "Up to 90° matches photos rotated a quarter turn either way; "
                "All orientations also matches mirrored pictures and is slower."
            )
        )
        self.matchRotationLayout.addWidget(self.matchRotationComboBox)
        self.matchRotationLayout.addStretch(1)
        self.widgetsVLayout.addLayout(self.matchRotationLayout)
        self._setupAddCheckbox("mixFileKindBox", tr("Can mix file kind"))
        self.widgetsVLayout.addWidget(self.mixFileKindBox)
        self._setupAddCheckbox("useRegexpBox", tr("Use regular expressions when filtering"))
        self.widgetsVLayout.addWidget(self.useRegexpBox)
        self._setupAddCheckbox("removeEmptyFoldersBox", tr("Remove empty folders on delete or move"))
        self.widgetsVLayout.addWidget(self.removeEmptyFoldersBox)
        self._setupAddCheckbox(
            "ignoreHardlinkMatches",
            tr("Ignore duplicates hardlinking to the same file"),
        )
        self.widgetsVLayout.addWidget(self.ignoreHardlinkMatches)
        self._setupPictureDownscaleCheckbox()

        self._setupBottomPart()

    def _setupDisplayPage(self):
        super()._setupDisplayPage()
        self._setupAddCheckbox("details_dialog_override_theme_icons", tr("Override theme icons in viewer toolbar"))
        self.details_dialog_override_theme_icons.setToolTip(
            tr("Use our own internal icons instead of those provided by the theme engine")
        )
        # Prevent changing this on platforms where themes are unpredictable
        self.details_dialog_override_theme_icons.setEnabled(False if not ISLINUX else True)
        # Insert these right after the title bar option
        index = self.details_groupbox_layout.indexOf(self.details_dialog_titlebar_enabled)
        self.details_groupbox_layout.insertWidget(index + 1, self.details_dialog_override_theme_icons)
        self._setupAddCheckbox("details_dialog_viewers_show_scrollbars", tr("Show scrollbars in image viewers"))
        self.details_dialog_viewers_show_scrollbars.setToolTip(
            tr(
                "When the image displayed doesn't fit the viewport, \
show scrollbars to span the view around"
            )
        )
        self.details_groupbox_layout.insertWidget(index + 2, self.details_dialog_viewers_show_scrollbars)

    def _load(self, prefs, setchecked, section):
        setchecked(self.matchScaledBox, prefs.match_scaled)
        rotation_index = self.matchRotationComboBox.findData(getattr(prefs, "match_rotation", "off"))
        if rotation_index >= 0:
            self.matchRotationComboBox.setCurrentIndex(rotation_index)

        # Update UI state based on selected scan type
        scan_type = prefs.get_scan_type(AppMode.PICTURE)
        fuzzy_scan = scan_type == ScanType.FUZZYBLOCK
        self.filterHardnessSlider.setEnabled(fuzzy_scan)
        setchecked(self.details_dialog_override_theme_icons, prefs.details_dialog_override_theme_icons)
        setchecked(self.details_dialog_viewers_show_scrollbars, prefs.details_dialog_viewers_show_scrollbars)

    def _save(self, prefs, ischecked):
        prefs.match_scaled = ischecked(self.matchScaledBox)
        prefs._set_match_rotation(self.matchRotationComboBox.currentData())

        prefs.details_dialog_override_theme_icons = ischecked(self.details_dialog_override_theme_icons)
        prefs.details_dialog_viewers_show_scrollbars = ischecked(self.details_dialog_viewers_show_scrollbars)
