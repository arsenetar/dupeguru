# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from html import escape

from PyQt6.QtCore import QSize, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QResizeEvent
from PyQt6.QtWidgets import QFrame, QGridLayout, QLabel, QScrollArea, QSizePolicy

from dupeguru.hscommon.trans import trget
from dupeguru.qt.details_dialog import DetailsDialog as DetailsDialogBase
from dupeguru.qt.pe.image_viewer import ScrollAreaController, ScrollAreaImageViewer, ViewerToolBar

tr = trget("ui")

_KIND_ABBREVIATIONS = {
    "jpeg": "JPG",
    "jpg": "JPG",
    "png": "PNG",
    "gif": "GIF",
    "bmp": "BMP",
    "tif": "TIFF",
    "tiff": "TIFF",
    "webp": "WEBP",
    "heic": "HEIC",
    "heif": "HEIF",
    "hif": "HEIF",
    "avif": "AVIF",
    "jxl": "JXL",
}


class DetailsDialog(DetailsDialogBase):
    def __init__(self, parent, app):
        self.vController = None
        super().__init__(parent, app)

    def _setupUi(self):
        self._swapped_sides = False
        self.setWindowTitle(tr("Details"))
        self.resize(502, 502)
        self.setMinimumSize(QSize(250, 250))
        self.tableView = None
        self.topFrame = EmittingFrame()
        self.topFrame.setFrameShape(QFrame.Shape.StyledPanel)
        self.horizontalLayout = QGridLayout()
        # Minimum width for the toolbar in the middle:
        self.horizontalLayout.setColumnMinimumWidth(1, 10)
        self.horizontalLayout.setContentsMargins(0, 0, 0, 0)
        self.horizontalLayout.setColumnStretch(0, 32)
        # Smaller value for the toolbar in the middle to avoid excessive resize
        self.horizontalLayout.setColumnStretch(1, 2)
        self.horizontalLayout.setColumnStretch(2, 32)
        # This avoids toolbar getting incorrectly partially hidden when window resizes
        self.horizontalLayout.setRowStretch(0, 1)
        self.horizontalLayout.setRowStretch(1, 0)
        self.horizontalLayout.setRowStretch(2, 0)
        self.horizontalLayout.setSpacing(1)  # probably not important

        self.referenceImageViewer = ScrollAreaImageViewer(self, "referenceImage")
        self.horizontalLayout.addWidget(self.referenceImageViewer, 0, 0)
        # Use a specific type of controller depending on the underlying viewer type
        self.vController = ScrollAreaController(self)

        self.verticalToolBar = ViewerToolBar(self, self.vController)
        self.verticalToolBar.setOrientation(Qt.Orientation.Vertical)
        self.horizontalLayout.addWidget(self.verticalToolBar, 0, 1, 1, 1, Qt.AlignmentFlag.AlignCenter)

        self.selectedImageViewer = ScrollAreaImageViewer(self, "selectedImage")
        self.horizontalLayout.addWidget(self.selectedImageViewer, 0, 2)

        self.referenceSummaryLabel = self._make_summary_label(1, 0)
        self.selectedSummaryLabel = self._make_summary_label(1, 2)
        self.referenceExifLabel = self._make_summary_label(2, 0)
        self.selectedExifLabel = self._make_summary_label(2, 2)
        self.referenceExifLabel.setVisible(False)
        self.selectedExifLabel.setVisible(False)

        self.topFrame.setLayout(self.horizontalLayout)
        # Late population needed here for connections to the toolbar
        self.vController.setupViewers(self.selectedImageViewer, self.referenceImageViewer)
        # One global slider for the whole pane (instead of a slider only on
        # the old bottom table) when the dock/floating height is too small
        # for the images plus summary lines.
        self.scrollArea = QScrollArea(self)
        self.scrollArea.setWidgetResizable(True)
        self.scrollArea.setFrameShape(QFrame.Shape.NoFrame)
        self.scrollArea.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scrollArea.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scrollArea.setWidget(self.topFrame)
        self.setWidget(self.scrollArea)
        self.topFrame.resized.connect(self.resizeEvent)
        self._update_header_title()

    def _header_title(self, width=None):
        """Build the Details title with Reference/Selected aligned over images.

        The title bar only supports a single left-aligned string, so pad
        between "Details", "Reference" and "Selected" with spaces computed
        from the current pane width and font metrics so each label sits over
        the middle of its image column.
        """
        if width is None:
            width = self.width()
        details = tr("Details")
        left_label = tr("Selected") if self._swapped_sides else tr("Reference")
        right_label = tr("Reference") if self._swapped_sides else tr("Selected")
        metrics = self.fontMetrics()
        # A single space measures as 4px, but Qt lays out a run of spaces with
        # subpixel spacing (~4.4px each), so use the real per-space advance of
        # a run; multiplying a rounded single-space width drifts by tens of
        # pixels for wide panes.
        space_advance = metrics.horizontalAdvance(" " * 1000) / 1000.0
        if space_advance <= 0:
            space_advance = 1.0
        left_center = self.referenceImageViewer.mapTo(self, self.referenceImageViewer.rect().center()).x()
        right_center = self.selectedImageViewer.mapTo(self, self.selectedImageViewer.rect().center()).x()
        if left_center <= 0 or right_center <= left_center:
            left_center = width * 0.25
            right_center = width * 0.75
        left_width = metrics.horizontalAdvance(left_label)
        right_width = metrics.horizontalAdvance(right_label)
        text = details
        cursor = 4 + metrics.horizontalAdvance(details)
        max_end = max(0, width - 24)  # leave room for the title bar button
        for label, label_width, target_center in (
            (left_label, left_width, left_center),
            (right_label, right_width, right_center),
        ):
            desired_start = target_center - label_width / 2
            gap = max(space_advance, desired_start - cursor)
            space_count = max(1, round(gap / space_advance))
            if cursor + metrics.horizontalAdvance(" " * space_count) + label_width > max_end:
                available = max(0, max_end - cursor - label_width)
                space_count = max(1, int(available / space_advance))
            spaces = " " * space_count
            text += spaces + label
            cursor += metrics.horizontalAdvance(spaces) + label_width
        return text

    def _update_header_title(self):
        if not hasattr(self, "referenceImageViewer") or not hasattr(self, "selectedImageViewer"):
            return
        title = self._header_title()
        if self.windowTitle() != title:
            self.setWindowTitle(title)

    def _make_summary_label(self, row, column):
        label = QLabel("", self)
        label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        label.setWordWrap(False)
        label.setTextFormat(Qt.TextFormat.RichText)
        # Let elision (not the label's text size hint) decide the width so
        # long paths cannot widen the whole pane and clip the other image.
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.horizontalLayout.addWidget(label, row, column)
        return label

    @staticmethod
    def _kind_abbreviation(extension):
        ext = (extension or "").lower()
        return _KIND_ABBREVIATIONS.get(ext, ext.upper())

    @staticmethod
    def _dupe_count_text(file_obj, group):
        if file_obj is None or group is None or len(group) == 0:
            return ""
        try:
            index = list(group).index(file_obj) + 1
        except ValueError:
            return ""
        return f"{index}/{len(group)}"

    def _summary_line1(self, file_obj, data, max_width=0, metrics=None):
        if file_obj is None:
            return ""
        folder_path = data.get("folder_path") or str(file_obj.path.parent)
        filename = str(data.get("name") or file_obj.name)
        if folder_path in ("", "."):
            path_prefix = ""
        elif folder_path == "/":
            path_prefix = "/"
        else:
            path_prefix = f"{folder_path}/"
            if metrics is not None and max_width > 0:
                parts = [part for part in folder_path.split("/") if part]
                while len(parts) > 1 and metrics.horizontalAdvance(f"{path_prefix}{filename}") > max_width:
                    parts = parts[1:]
                    path_prefix = "…/" + "/".join(parts) + "/"
        return f"{escape(path_prefix)}{escape(filename)}"

    def _summary_line2(self, file_obj, data, group):
        if file_obj is None:
            return ""
        dupe_count = self._dupe_count_text(file_obj, group)
        kind = self._kind_abbreviation(data.get("extension") or getattr(file_obj, "extension", ""))
        size = data.get("size", "---")
        size_text = f"{size} (KB)" if size not in ("", "---") else size
        dimensions = str(data.get("dimensions", "---")).replace(" x ", "×")
        modification = data.get("mtime", "---")
        match = data.get("percentage", "---")
        match_text = f"{match}%" if match not in ("", "---") else match
        values = [value for value in (dupe_count, kind, size_text, dimensions, modification, match_text) if value]
        return " · ".join(escape(str(value)) for value in values)

    @staticmethod
    def _exif_line(data):
        timestamp = data.get("exif_timestamp", "") if data else ""
        return f"{tr('EXIF time')} {timestamp}" if timestamp else ""

    def _update_summary(self):
        try:
            reference_file, selected_file, group = self.model.summary_files()
            reference_data, selected_data = self.model.summary_data()
        except AttributeError:
            reference_file = selected_file = group = None
            reference_data = selected_data = {}
        self.referenceSummaryLabel.setText(
            self._summary_line1(
                reference_file,
                reference_data,
                self.referenceSummaryLabel.width(),
                self.referenceSummaryLabel.fontMetrics(),
            )
            + (
                "<br>" + self._summary_line2(reference_file, reference_data, group)
                if reference_file is not None
                else ""
            )
        )
        self.selectedSummaryLabel.setText(
            self._summary_line1(
                selected_file,
                selected_data,
                self.selectedSummaryLabel.width(),
                self.selectedSummaryLabel.fontMetrics(),
            )
            + ("<br>" + self._summary_line2(selected_file, selected_data, group) if selected_file is not None else "")
        )
        reference_exif = self._exif_line(reference_data) if reference_file is not None else ""
        selected_exif = self._exif_line(selected_data) if selected_file is not None else ""
        self.referenceExifLabel.setText(escape(reference_exif))
        self.selectedExifLabel.setText(escape(selected_exif))
        self.referenceExifLabel.setVisible(bool(reference_exif))
        self.selectedExifLabel.setVisible(bool(selected_exif))

    def _clear_summary(self):
        for label in (
            self.referenceSummaryLabel,
            self.selectedSummaryLabel,
            self.referenceExifLabel,
            self.selectedExifLabel,
        ):
            label.setText("")
        self.referenceExifLabel.setVisible(False)
        self.selectedExifLabel.setVisible(False)

    def _update(self):
        if self.vController is None:  # Not yet constructed!
            return
        if not self.app.model.selected_dupes:
            # No item from the model, disable and clear everything.
            self.vController.resetViewersState()
            self._clear_summary()
            return
        dupe = self.app.model.selected_dupes[0]
        group = self.app.model.results.get_group_of_duplicate(dupe)
        if group is None:
            self.vController.resetViewersState()
            self._clear_summary()
            return
        ref = group.ref
        self.vController.updateView(ref, dupe, group)
        self._update_summary()

    # --- Override
    @pyqtSlot(QResizeEvent)
    def resizeEvent(self, event):
        self.ensure_same_sizes()
        if hasattr(self, "referenceSummaryLabel"):
            self._update_summary()
        self._update_header_title()
        if self.vController is None or not self.vController.bestFit:
            return
        # Only update the scaled down pixmaps
        self.vController.updateBothImages()

    def show(self):
        DetailsDialogBase.show(self)
        self.ensure_same_sizes()
        self._update()
        self._update_header_title()

    def showEvent(self, event):
        super().showEvent(event)
        # A docked (embedded) pane becomes visible together with the
        # results window without going through show(); refresh here so
        # the images for the current selection are loaded.
        self._update()

    def ensure_same_sizes(self):
        # HACK This ensures same size while shrinking. One viewer might be
        # 1 pixel wider due to the toolbar in the middle, so resizing in the
        # GridLayout's engine leads to not enough space left for the other.
        # This works when expanding but it's ugly:
        if self.referenceImageViewer.size().width() > self.selectedImageViewer.size().width():
            self.referenceImageViewer.resize(self.selectedImageViewer.size())
        elif self.selectedImageViewer.size().width() > self.referenceImageViewer.size().width():
            self.selectedImageViewer.resize(self.referenceImageViewer.size())

    @staticmethod
    def _swap_label_contents(first, second):
        first_text, second_text = first.text(), second.text()
        first_visible, second_visible = first.isVisible(), second.isVisible()
        first.setText(second_text)
        second.setText(first_text)
        first.setVisible(second_visible)
        second.setVisible(first_visible)

    def swap_side_labels(self, swapped):
        self._swapped_sides = bool(swapped)
        self._update_header_title()
        self._swap_label_contents(self.referenceSummaryLabel, self.selectedSummaryLabel)
        self._swap_label_contents(self.referenceExifLabel, self.selectedExifLabel)

    # model --> view
    def refresh(self):
        DetailsDialogBase.refresh(self)
        if self.isVisible():
            self._update()


class EmittingFrame(QFrame):
    """Emits a signal whenever is resized"""

    resized = pyqtSignal(QResizeEvent)

    def resizeEvent(self, event):
        self.resized.emit(event)
