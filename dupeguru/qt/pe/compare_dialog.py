# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from dupeguru.hscommon.util import format_size


class CompareDialog(QDialog):
    """Temporary fullscreen side-by-side image comparison dialog."""

    def __init__(self, parent, app, navigation_callback=None):
        super().__init__(parent)
        self.app = app
        self._navigation_callback = navigation_callback
        self.setWindowTitle("Compare")
        self.setStyleSheet("QDialog { background-color: black; color: white; }")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._referencePixmap = QPixmap()
        self._selectedPixmap = QPixmap()
        self._reference_file = None
        self._selected_file = None
        self._group = None

        layout = QVBoxLayout(self)
        labels_layout = QHBoxLayout()
        self.closeButton = QPushButton("×", self)
        self.closeButton.setToolTip("Close (Esc)")
        self.closeButton.setAccessibleName("Close")
        self.closeButton.setFixedSize(36, 36)
        self.closeButton.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.closeButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.closeButton.setStyleSheet(
            "QPushButton { background: transparent; color: white; border: 1px solid #666666; "
            "border-radius: 4px; font-size: 20px; } "
            "QPushButton:hover { background: #333333; }"
        )
        self.closeButton.clicked.connect(self.close)
        self.referenceLabel = QLabel("Reference", self)
        self.selectedLabel = QLabel("Selected", self)
        for label in (self.referenceLabel, self.selectedLabel):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet("color: white; font-weight: bold;")
            labels_layout.addWidget(label, 1)
        labels_layout.addWidget(self.closeButton, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        layout.addLayout(labels_layout)

        viewers_layout = QHBoxLayout()
        self.referenceViewer, self.referenceSummaryLabel = self._make_viewer_column(viewers_layout)
        self.selectedViewer, self.selectedSummaryLabel = self._make_viewer_column(viewers_layout)
        layout.addLayout(viewers_layout, 1)

    def _make_viewer_column(self, parent_layout):
        column_layout = QVBoxLayout()
        viewer = QLabel(self)
        viewer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        viewer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        viewer.setMinimumSize(0, 0)
        column_layout.addWidget(viewer, 1)
        summary_label = QLabel("", self)
        summary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        summary_label.setWordWrap(False)
        summary_label.setStyleSheet("color: white;")
        column_layout.addWidget(summary_label)
        parent_layout.addLayout(column_layout, 1)
        return viewer, summary_label

    def set_navigation_callback(self, callback):
        self._navigation_callback = callback

    def set_pictures(self, reference, selected=None, group=None):
        self._reference_file = reference
        self._selected_file = selected
        self._group = group
        self._referencePixmap = self._load_pixmap(reference)
        self._selectedPixmap = self._load_pixmap(selected) if selected is not None else QPixmap()
        self._update_pixmaps()
        self._update_summaries()

    @staticmethod
    def _load_pixmap(file_or_path):
        if file_or_path is None:
            return QPixmap()
        return QPixmap(str(getattr(file_or_path, "path", file_or_path)))

    @staticmethod
    def _dupe_count_text(file_obj, group):
        if file_obj is None or group is None:
            return ""
        try:
            return f"{list(group).index(file_obj) + 1}/{len(group)}"
        except (TypeError, ValueError):
            return ""

    @staticmethod
    def _match_percentage_text(file_obj, group):
        if file_obj is None or group is None:
            return ""
        try:
            match = group.get_match_of(file_obj)
            percentage = match.percentage if match is not None else group.percentage
            return f"{int(round(float(percentage)))}%"
        except Exception:
            return ""

    @classmethod
    def _file_summary(cls, file_obj, group=None):
        if file_obj is None:
            return ""
        path = getattr(file_obj, "path", file_obj)
        name = getattr(file_obj, "name", None) or Path(str(path)).name
        parts = [str(name)]
        try:
            dimensions = getattr(file_obj, "dimensions", None)
        except Exception:
            dimensions = None
        if not dimensions or dimensions == (0, 0):
            try:
                from dupeguru.core.pe.image import get_dimensions

                dimensions = get_dimensions(path)
            except Exception:
                dimensions = None
        if dimensions and len(dimensions) == 2 and dimensions != (0, 0):
            parts.append(f"{dimensions[0]}×{dimensions[1]}")
        try:
            size = getattr(file_obj, "size", None)
        except Exception:
            size = None
        if size:
            parts.append(format_size(int(size), 2))
        count_text = cls._dupe_count_text(file_obj, group)
        if count_text:
            parts.append(count_text)
        match_text = cls._match_percentage_text(file_obj, group)
        if match_text:
            parts.append(match_text)
        return " · ".join(parts)

    @staticmethod
    def _elided_text(label, text):
        if not text or label.width() <= 0:
            return text
        return label.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, label.width())

    def _summary_group(self):
        if self._group is not None:
            return self._group
        if self.app is not None:
            try:
                return self.app.model.results.get_group_of_duplicate(self._reference_file)
            except Exception:
                return None
        return None

    def _update_summaries(self):
        group = self._summary_group()
        self.referenceSummaryLabel.setText(
            self._elided_text(self.referenceSummaryLabel, self._file_summary(self._reference_file, group))
        )
        self.selectedSummaryLabel.setText(
            self._elided_text(self.selectedSummaryLabel, self._file_summary(self._selected_file, group))
        )

    def _scaled_pixmap(self, pixmap, label):
        if pixmap.isNull() or label.width() <= 0 or label.height() <= 0:
            return pixmap
        return pixmap.scaled(
            label.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    def _update_pixmaps(self):
        if self._referencePixmap.isNull():
            self.referenceViewer.clear()
        else:
            self.referenceViewer.setPixmap(self._scaled_pixmap(self._referencePixmap, self.referenceViewer))
        if self._selectedPixmap.isNull():
            self.selectedViewer.clear()
        else:
            self.selectedViewer.setPixmap(self._scaled_pixmap(self._selectedPixmap, self.selectedViewer))

    def _navigate(self, action):
        if self._navigation_callback is not None:
            self._navigation_callback(action)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_pixmaps()
        self._update_summaries()

    def showEvent(self, event):
        super().showEvent(event)
        self._update_pixmaps()
        self._update_summaries()
        self.setFocus()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0:
            delta = event.pixelDelta().y()
        if delta > 0:
            self._navigate("previous")
            event.accept()
        elif delta < 0:
            self._navigate("next")
            event.accept()
        else:
            super().wheelEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Left):
            self._navigate("previous")
            event.accept()
            return
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Right):
            self._navigate("next")
            event.accept()
            return
        if key == Qt.Key.Key_PageUp:
            self._navigate("previous_page")
            event.accept()
            return
        if key == Qt.Key.Key_PageDown:
            self._navigate("next_page")
            event.accept()
            return
        if key == Qt.Key.Key_Home:
            self._navigate("home")
            event.accept()
            return
        if key == Qt.Key.Key_End:
            self._navigate("end")
            event.accept()
            return
        super().keyPressEvent(event)
