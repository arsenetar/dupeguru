# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from dupeguru.hscommon.trans import tr


class ProgressWindow:
    def __init__(self, parent, model):
        self._window = None
        self.parent = parent
        self.model = model
        model.view = self
        # We don't have access to QProgressDialog's labels directly, so we se the model label's view
        # to self and we'll refresh them together.
        self.model.jobdesc_textfield.view = self
        self.model.progressdesc_textfield.view = self

    # --- Callbacks
    def refresh(self):  # Labels
        if self._window is not None:
            title = self.model.jobdesc_textfield.text
            self._window.setWindowTitle(title)
            self._title_label.setText(title)
            self._label.setText(self.model.progressdesc_textfield.text)

    def set_stages(self, stages):
        if self._window is None:
            return
        stages = list(stages)
        if stages == self._stages:
            return
        old_count = len(self._stage_labels)
        self._stages = stages
        while len(self._stage_labels) < len(stages):
            label = QLabel("", self._window)
            self._stages_layout.addWidget(label)
            self._stage_labels.append(label)
        for index, label in enumerate(self._stage_labels):
            if index < len(stages):
                label.setText(stages[index])
                label.setVisible(True)
                font = label.font()
                font.setBold(index == len(stages) - 1)
                label.setFont(font)
            else:
                label.setVisible(False)
        self._label.setVisible(not stages)
        if not stages:
            self.refresh()
        # Only resize when a stage line is added/removed; updating the text of
        # existing lines must not make the dialog jump around.
        if len(stages) != old_count:
            self._window.adjustSize()

    def set_progress(self, last_progress):
        if self._window is not None:
            if last_progress < 0:
                self._progress_bar.setRange(0, 0)
            else:
                self._progress_bar.setRange(0, 100)
            self._progress_bar.setValue(last_progress)

    def set_paused(self, paused):
        if self._window is not None:
            self._pause_button.setText(tr("Resume") if paused else tr("Pause"))

    def show(self):
        flags = Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowSystemMenuHint
        self._window = QDialog(self.parent, flags)
        self._setup_ui()
        self.refresh()
        self.set_stages(self.model.get_stage_lines())
        self.set_paused(self.model.job_paused)
        self._window.adjustSize()
        self._window.setModal(True)
        self._timer = QTimer(self._window)
        self._timer.timeout.connect(self.model.pulse)
        self._window.show()
        self._timer.start(500)

    def _setup_ui(self):
        self._window.setFixedWidth(520)
        self._stages = []
        self._stage_labels = []
        vertical_layout = QVBoxLayout(self._window)
        self._title_label = QLabel("", self._window)
        self._title_label.setWordWrap(True)
        title_font = self._title_label.font()
        title_font.setBold(True)
        self._title_label.setFont(title_font)
        vertical_layout.addWidget(self._title_label)
        self._stages_layout = QVBoxLayout()
        vertical_layout.addLayout(self._stages_layout)
        self._label = QLabel("", self._window)
        self._label.setWordWrap(True)
        vertical_layout.addWidget(self._label)
        self._progress_bar = QProgressBar(self._window)
        self._progress_bar.setRange(0, 100)
        vertical_layout.addWidget(self._progress_bar)
        buttons_layout = QHBoxLayout()
        self._pause_button = QPushButton(tr("Pause"), self._window)
        self._pause_button.clicked.connect(self.toggle_pause)
        buttons_layout.addWidget(self._pause_button)
        self._cancel_button = QPushButton(tr("Cancel"), self._window)
        self._cancel_button.clicked.connect(self.cancel)
        buttons_layout.addWidget(self._cancel_button)
        vertical_layout.addLayout(buttons_layout)

    def toggle_pause(self):
        self.set_paused(self.model.toggle_pause())

    def cancel(self):
        if self._window is not None:
            confirm_dialog = QMessageBox(
                QMessageBox.Icon.Question,
                tr("Cancel?"),
                tr("Are you sure you want to cancel? All progress will be lost."),
                QMessageBox.StandardButton.No | QMessageBox.StandardButton.Yes,
                self._window,
            )
            confirm_dialog.setDefaultButton(QMessageBox.StandardButton.No)
            result = confirm_dialog.exec()
            if result != QMessageBox.StandardButton.Yes:
                return
        self.close()

    def _restore_parent_menus(self):
        # While this modal dialog is active, desktop global-menu integration
        # (e.g. KDE/macOS native menu bar) switches away from the main
        # window's menu bar. When the dialog closes it does not always
        # switch back (menus stay gone until restart), so rebuild the host
        # window's menu bar actions to force re-registration.
        parent = self.parent
        window = parent.window() if parent is not None else None
        if window is None:
            return
        try:
            window.activateWindow()
            update_menu_bar = getattr(window, "updateMenuBar", None)
            get_current_index = getattr(window, "getCurrentIndex", None)
            if callable(update_menu_bar) and callable(get_current_index):
                index = get_current_index()
                if index >= 0:
                    update_menu_bar(index)
                return
            menu_bar = window.menuBar()
            if menu_bar is not None:
                actions = menu_bar.actions()
                for action in actions:
                    menu_bar.removeAction(action)
                for action in actions:
                    menu_bar.addAction(action)
        except Exception:
            pass  # menu restoration must never break scan completion

    def close(self):
        # it seems it is possible for close to be called without a corresponding
        # show, only perform a close if there is a window to close
        if self._window is not None:
            self._timer.stop()
            del self._timer
            self._window.close()
            self._window.setParent(None)
            self._window = None
            self.model.cancel()
            # Deferred: at this point a stacked modal dialog (e.g. the
            # "Cancel?" confirmation, whose title desktop integration
            # adopts while it is active) may still be closing. Rebuilding
            # the host menu bar next tick, once the main window is active
            # again, ensures the integration re-registers the right menu
            # bar instead of the closing dialog's (empty) one.
            QTimer.singleShot(0, self._restore_parent_menus)
