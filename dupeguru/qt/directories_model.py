# Created By: Virgil Dupras
# Created On: 2009-04-25
# Copyright 2015 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from PyQt6.QtCore import QItemSelection, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QBrush, QPalette
from PyQt6.QtWidgets import (
    QAbstractItemDelegate,
    QApplication,
    QComboBox,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
)

from dupeguru.hscommon.trans import trget
from dupeguru.qt.tree_model import RefNode, TreeModel
from dupeguru.qt.util import REFERENCE_GREEN

tr = trget("ui")

HEADERS = [tr("Name"), tr("State")]
STATES = [tr("Normal"), tr("Reference"), tr("Excluded")]


class DirectoriesDelegate(QStyledItemDelegate):
    def createEditor(self, parent, option, index):
        editor = QComboBox(parent)
        editor.addItems(STATES)
        editor.setMaxVisibleItems(len(STATES))
        editor.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        view = editor.view()
        view.setTextElideMode(Qt.TextElideMode.ElideNone)
        metrics = editor.fontMetrics()
        content_width = max(metrics.horizontalAdvance(state) for state in STATES) + 56
        view.setMinimumWidth(content_width)
        row_height = max(view.sizeHintForRow(0), metrics.height() + 16)
        view.setMinimumHeight(row_height * len(STATES) + 2 * view.frameWidth() + 8)
        editor._commit_requested = False
        editor.activated.connect(lambda _index, ed=editor: self._commit_editor(ed))
        view.clicked.connect(lambda index, ed=editor: self._popup_item_clicked(ed, index))
        return editor

    def _popup_item_clicked(self, editor, index):
        if getattr(editor, "_commit_requested", False):
            return
        try:
            editor.setCurrentIndex(index.row())
        except RuntimeError:
            return
        self._commit_editor(editor)

    def _commit_editor(self, editor):
        if getattr(editor, "_commit_requested", False):
            return
        editor._commit_requested = True
        try:
            editor.hidePopup()
        except RuntimeError:
            return
        self.commitData.emit(editor)
        self.closeEditor.emit(editor, QAbstractItemDelegate.EndEditHint.NoHint)

    def paint(self, painter, option, index):
        if index.column() == 1:
            self.initStyleOption(option, index)
            opt = QStyleOptionViewItem(option)
            if opt.state & QStyle.StateFlag.State_Selected:
                foreground = index.data(Qt.ItemDataRole.ForegroundRole)
                if isinstance(foreground, QBrush) and foreground.color().isValid():
                    opt.palette.setColor(QPalette.ColorRole.HighlightedText, foreground.color())
            QApplication.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
            return
        super().paint(painter, option, index)

    def setEditorData(self, editor, index):
        value = index.model().data(index, Qt.ItemDataRole.EditRole)
        editor.setCurrentIndex(value if value is not None else 0)
        editor.showPopup()

    def setModelData(self, editor, model, index):
        value = editor.currentIndex()
        model.setData(index, value, Qt.ItemDataRole.EditRole)

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect)


class DirectoriesModel(TreeModel):
    MIME_TYPE_FORMAT = "text/uri-list"

    def __init__(self, model, view, **kwargs):
        super().__init__(**kwargs)
        self.model = model
        self.model.view = self
        self.view = view
        self.view.setModel(self)

        self.view.selectionModel().selectionChanged[(QItemSelection, QItemSelection)].connect(self.selectionChanged)

    def _create_node(self, ref, row):
        return RefNode(self, None, ref, row)

    def _get_children(self):
        return list(self.model)

    def columnCount(self, parent=None):  # noqa: B008 -- Qt override idiom
        return 2

    def data(self, index, role):
        if not index.isValid():
            return None
        node = index.internalPointer()
        ref = node.ref
        if role == Qt.ItemDataRole.DisplayRole:
            if index.column() == 0:
                return ref.name
            else:
                return STATES[ref.state]
        elif role == Qt.ItemDataRole.EditRole and index.column() == 1:
            return ref.state
        elif role == Qt.ItemDataRole.ForegroundRole:
            state = ref.state
            if state == 1:
                return QBrush(REFERENCE_GREEN)
            elif state == 2:
                return QBrush(Qt.GlobalColor.red)
        return None

    def dropMimeData(self, mime_data, action, row, column, parent_index):
        # the data in mimeData is urlencoded **in utf-8**
        if not mime_data.hasFormat(self.MIME_TYPE_FORMAT):
            return False
        data = bytes(mime_data.data(self.MIME_TYPE_FORMAT)).decode("ascii")
        urls = data.split("\r\n")
        paths = [QUrl(url).toLocalFile() for url in urls if url]
        for path in paths:
            self.model.add_directory(path)
        self.foldersAdded.emit(paths)
        self.reset()
        return True

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled
        result = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDropEnabled
        if index.column() == 1:
            result |= Qt.ItemFlag.ItemIsEditable
        return result

    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole and section < len(HEADERS):
            return HEADERS[section]
        return None

    def mimeTypes(self):
        return [self.MIME_TYPE_FORMAT]

    def setData(self, index, value, role):
        if not index.isValid() or role != Qt.ItemDataRole.EditRole or index.column() != 1:
            return False
        node = index.internalPointer()
        ref = node.ref
        ref.state = value
        return True

    def supportedDropActions(self):
        # Normally, the correct action should be ActionLink, but the drop doesn't work. It doesn't
        # work with ActionMove either. So screw that, and accept anything.
        return Qt.DropAction.ActionMask

    # --- Events
    def selectionChanged(self, selected, deselected):
        new_nodes = [modelIndex.internalPointer().ref for modelIndex in self.view.selectionModel().selectedRows()]
        self.model.selected_nodes = new_nodes

    # --- Signals
    foldersAdded = pyqtSignal(list)

    # --- model --> view
    def refresh(self):
        self.reset()

    def refresh_states(self):
        self.refreshData()
