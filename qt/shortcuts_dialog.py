# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from typing import Dict

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from hscommon.trans import trget
from qt import shortcuts

tr = trget("ui")


class ShortcutsDialog(QDialog):
    """Lists every action with its shortcut, for the user to change. Nothing changes until OK,
    which is refused while two actions share a shortcut."""

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowTitleHint | Qt.WindowSystemMenuHint)
        self.setWindowTitle(tr("Keyboard Shortcuts"))
        self.resize(560, 520)
        self._items = shortcuts.all_shortcuts()
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                tr(
                    "Click a shortcut and press the keys to give the action. "
                    "Clear Selected leaves an action without one."
                )
            )
        )
        self.table = QTableWidget(len(self._items), 3, self)
        self.table.setHorizontalHeaderLabels([tr("Action"), tr("Shortcut"), tr("Default")])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.editors = {}
        for row, item in enumerate(self._items):
            name_cell = QTableWidgetItem(item.text)
            name_cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(row, 0, name_cell)
            editor = QKeySequenceEdit(QKeySequence(shortcuts.current(item.name)), self.table)
            editor.keySequenceChanged.connect(self._limit_to_one_chord)
            self.table.setCellWidget(row, 1, editor)
            self.editors[item.name] = editor
            default_cell = QTableWidgetItem(QKeySequence(item.default).toString(QKeySequence.NativeText))
            default_cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(row, 2, default_cell)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        layout.addWidget(self.table)

        row_buttons = QHBoxLayout()
        self.clearButton = QPushButton(tr("Clear Selected"))
        self.clearButton.clicked.connect(self.clear_selected)
        self.resetButton = QPushButton(tr("Reset All to Defaults"))
        self.resetButton.clicked.connect(self.reset_all)
        row_buttons.addWidget(self.clearButton)
        row_buttons.addWidget(self.resetButton)
        row_buttons.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row_buttons.addWidget(buttons)
        layout.addLayout(row_buttons)

    def _limit_to_one_chord(self, sequence):
        # QKeySequenceEdit keeps recording up to four chords; menus show and use the first
        if sequence.count() > 1:
            self.sender().setKeySequence(QKeySequence(sequence[0]))

    def chosen(self) -> Dict[str, str]:
        """The shortcut shown for each action, as text QKeySequence reads back."""
        return {name: editor.keySequence().toString() for name, editor in self.editors.items()}

    def clear_selected(self):
        for index in self.table.selectionModel().selectedRows():
            self.editors[self._items[index.row()].name].clear()

    def reset_all(self):
        for item in self._items:
            self.editors[item.name].setKeySequence(QKeySequence(item.default))

    def accept(self):
        clashes = shortcuts.conflicts(self.chosen())
        if clashes:
            lines = [
                tr("{keys}: {actions}").format(
                    keys=QKeySequence(keys).toString(QKeySequence.NativeText), actions=", ".join(texts)
                )
                for keys, texts in clashes.items()
            ]
            QMessageBox.warning(
                self,
                tr("Keyboard Shortcuts"),
                tr("These shortcuts are given to more than one action:") + "\n\n" + "\n".join(lines),
            )
            return
        super().accept()
