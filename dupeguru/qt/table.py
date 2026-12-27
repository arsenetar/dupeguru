# Created By: Virgil Dupras
# Created On: 2009-11-01
# Copyright 2015 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import typing

from PyQt6.QtCore import (
    QAbstractTableModel,
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    Qt,
)

from dupeguru.qt.column import Column, Columns


class Table(QAbstractTableModel):
    # Flags you want when index.isValid() is False. In those cases, _getFlags() is never called.
    INVALID_INDEX_FLAGS = Qt.ItemFlag.ItemIsEnabled
    COLUMNS: typing.List[Column] = []

    def __init__(self, model, view, **kwargs):
        super().__init__(**kwargs)
        self.model = model
        self.view = view
        self.view.setModel(self)
        self.model.view = self
        if hasattr(self.model, "_columns"):
            self._columns = Columns(self.model._columns, self.COLUMNS, view.horizontalHeader())

        self.view.selectionModel().selectionChanged[(QItemSelection, QItemSelection)].connect(self.selectionChanged)

    def _updateModelSelection(self):
        # Takes the selection on the view's side and update the model with it.
        # an _updateViewSelection() call will normally result in an _updateModelSelection() call.
        # to avoid infinite loops, we check that the selection will actually change before calling
        # model.select()
        new_indexes = [modelIndex.row() for modelIndex in self.view.selectionModel().selectedRows()]
        if new_indexes != self.model.selected_indexes:
            self.model.select(new_indexes)

    def _updateViewSelection(self):
        # Takes the selection on the model's side and update the view with it.
        new_selection = QItemSelection()
        column_count = self.columnCount(QModelIndex())
        for index in self.model.selected_indexes:
            new_selection.select(self.createIndex(index, 0), self.createIndex(index, column_count - 1))
        self.view.selectionModel().select(new_selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        if len(new_selection.indexes()):
            current_index = new_selection.indexes()[0]
            self.view.selectionModel().setCurrentIndex(current_index, QItemSelectionModel.SelectionFlag.Current)
            self.view.scrollTo(current_index)

    # --- Data Model methods
    # Virtual
    def _getData(self, row, column, role):
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            attrname = column.name
            return row.get_cell_value(attrname)
        elif role == Qt.ItemDataRole.TextAlignmentRole:
            return column.alignment
        return None

    # Virtual
    def _getFlags(self, row, column):
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if row.can_edit_cell(column.name):
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    # Virtual
    def _setData(self, row, column, value, role):
        if role == Qt.ItemDataRole.EditRole:
            attrname = column.name
            if attrname == "from":
                attrname = "from_"
            setattr(row, attrname, value)
            return True
        return False

    def columnCount(self, index):
        columns = getattr(self.model, "_columns", None)
        return columns.columns_count() if columns is not None else 0

    def data(self, index, role):
        if not index.isValid():
            return None
        columns = getattr(self.model, "_columns", None)
        if columns is None:
            return None
        row = self.model[index.row()]
        column = columns.column_by_index(index.column())
        return self._getData(row, column, role)

    def flags(self, index):
        if not index.isValid():
            return self.INVALID_INDEX_FLAGS
        columns = getattr(self.model, "_columns", None)
        if columns is None:
            return self.INVALID_INDEX_FLAGS
        row = self.model[index.row()]
        column = columns.column_by_index(index.column())
        return self._getFlags(row, column)

    def headerData(self, section, orientation, role):
        if orientation != Qt.Orientation.Horizontal:
            return None
        columns = getattr(self.model, "_columns", None)
        if columns is None or section >= columns.columns_count():
            return None
        column = columns.column_by_index(section)
        if role == Qt.ItemDataRole.DisplayRole:
            return column.display
        elif role == Qt.ItemDataRole.TextAlignmentRole:
            return column.alignment
        else:
            return None

    def revert(self):
        self.model.cancel_edits()

    def rowCount(self, index):
        if index.isValid():
            return 0
        try:
            return len(self.model)
        except TypeError:
            return 0

    def setData(self, index, value, role):
        if not index.isValid():
            return False
        columns = getattr(self.model, "_columns", None)
        if columns is None:
            return False
        row = self.model[index.row()]
        column = columns.column_by_index(index.column())
        return self._setData(row, column, value, role)

    def sort(self, section, order):
        columns = getattr(self.model, "_columns", None)
        if columns is None:
            return
        column = columns.column_by_index(section)
        attrname = column.name
        self.model.sort_by(attrname, desc=order == Qt.SortOrder.DescendingOrder)

    def submit(self):
        self.model.save_edits()
        return True

    # --- Events
    def selectionChanged(self, selected, deselected):
        self._updateModelSelection()

    # --- model --> view
    def refresh(self):
        self.beginResetModel()
        self.endResetModel()
        self._updateViewSelection()

    def show_selected_row(self):
        if self.model.selected_index is not None:
            self.view.showRow(self.model.selected_index)

    def start_editing(self):
        self.view.editSelected()

    def stop_editing(self):
        self.view.setFocus()  # enough to stop editing

    def update_selection(self):
        self._updateViewSelection()
