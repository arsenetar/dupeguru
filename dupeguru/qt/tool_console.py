# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License for more details.

"""A simple output window for Console-mode external tools."""

from PyQt6.QtCore import QProcess, QSize, Qt
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from dupeguru.hscommon.trans import trget
from dupeguru.qt.util import create_qsettings

tr = trget("ui")


class ToolConsoleDialog(QDialog):
    """Run a tool command and stream its combined output into a text box.

    The window stays open after the process finishes so the output can be
    read; close it with Esc or the Close button.
    """

    def __init__(self, parent, title, argv, working_directory=None):
        super().__init__(parent)
        self.setWindowTitle(tr("{} - Console").format(title))
        self.resize(700, 450)
        self._settings = create_qsettings()
        self._restore_size()
        self.setModal(False)

        layout = QVBoxLayout(self)
        self.output_edit = QPlainTextEdit(self)
        self.output_edit.setReadOnly(True)
        self.output_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.output_edit.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(self.output_edit, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.closeButton = QPushButton(tr("Close"), self)
        self.closeButton.clicked.connect(self.close)
        buttons.addWidget(self.closeButton)
        layout.addLayout(buttons)

        self._process = QProcess(self)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._process.setProgram(argv[0])
        self._process.setArguments(argv[1:])
        if working_directory:
            self._process.setWorkingDirectory(str(working_directory))
        self._process.readyReadStandardOutput.connect(self._append_output)
        self._process.errorOccurred.connect(self._process_error)
        self._process.finished.connect(self._process_finished)
        self._process.start()

    def _restore_size(self) -> None:
        try:
            stored = self._settings.value("ToolConsoleSize")
        except Exception:
            return
        if isinstance(stored, QSize) and stored.isValid():
            self.resize(stored)
            return
        if isinstance(stored, (list, tuple)) and len(stored) == 2:
            try:
                width, height = int(stored[0]), int(stored[1])
            except (TypeError, ValueError):
                return
            if width > 0 and height > 0:
                self.resize(width, height)

    def _save_size(self) -> None:
        self._settings.setValue("ToolConsoleSize", [self.width(), self.height()])
        self._settings.sync()

    def _append_output(self) -> None:
        data = bytes(self._process.readAllStandardOutput())
        if data:
            self.output_edit.insertPlainText(data.decode("utf-8", errors="replace"))
            self.output_edit.ensureCursorVisible()

    def _process_error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.output_edit.appendPlainText(
                tr("Could not start {}: {}").format(self._process.program(), self._process.errorString())
            )

    def _process_finished(self, exit_code, exit_status) -> None:
        self._append_output()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self._save_size()
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
            self._process.waitForFinished(1000)
        super().closeEvent(event)
