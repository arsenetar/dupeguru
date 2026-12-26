# Created By: Virgil Dupras
# Created On: 2011-09-06
# Copyright 2015 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from PyQt5.QtCore import (
    Qt,
    QMimeData,
    QByteArray,
    QAbstractTableModel,
    QModelIndex,
    QItemSelection,
    QItemSelectionModel,
    QRect,
    QTimer,
)
from PyQt5.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QComboBox,
    QListView,
    QTreeView,
    QHeaderView,
    QCheckBox,
    QDialogButtonBox,
    QAbstractItemView,
    QLabel,
    QStyle,
    QStyleOptionHeader,
    QSplitter,
    QWidget,
    QApplication,
    QSizePolicy,
    QWIDGETSIZE_MAX,
)

from hscommon.trans import trget
from qt.selectable_list import ComboboxModel, ListviewModel
from qt.util import horizontal_spacer, vertical_spacer
from core.gui.prioritize_dialog import PrioritizeDialog as PrioritizeDialogModel

tr = trget("ui")

MIME_INDEXES = "application/dupeguru.rowindexes"

DEFAULT_SIZE = (700, 400)
# The criteria list's right-hand neighbour, the list of chosen criteria, keeps at least this
# much of its width when the dialog widens to show long folder paths: the smaller of these.
MIN_PRIORITIZATIONS_WIDTH = 300
MIN_PRIORITIZATIONS_SHARE = 1 / 3
# Rows of folders the list shows at least, the dialog growing as needed.
MIN_FOLDER_ROWS = 5
# Lengths in pixels at 100% scaling, scaled to the dialog's screen (_px()).
# Past the count column's label and padding, for the default width of the column.
COUNT_COLUMN_EXTRA = 1
MIN_COLUMN_WIDTH = 27
# Below both sides of the splitter, and below everything: they leave 11 px from the lists to the
# checkboxes, and from the lower checkbox to the bottom of the dialog.
LISTS_BOTTOM_MARGIN = 3
DIALOG_BOTTOM_MARGIN = 8


class PrioritizationList(ListviewModel):
    def flags(self, index):
        if not index.isValid():
            return Qt.ItemIsEnabled | Qt.ItemIsDropEnabled
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled

    # --- Drag & Drop
    def dropMimeData(self, mime_data, action, row, column, parent_index):
        if not mime_data.hasFormat(MIME_INDEXES):
            return False
        # Since we only drop in between items, parentIndex must be invalid, and we use the row arg
        # to know where the drop took place.
        if parent_index.isValid():
            return False
        # "When row and column are -1 it means that the dropped data should be considered as
        # dropped directly on parent."
        # Moving items to row -1 would put them before the last item. Fix the row to drop the
        # dragged items after the last item.
        if row < 0:
            row = len(self.model) - 1
        str_mime_data = bytes(mime_data.data(MIME_INDEXES)).decode()
        indexes = list(map(int, str_mime_data.split(",")))
        self.model.move_indexes(indexes, row)
        self.view.selectionModel().clearSelection()
        return True

    def mimeData(self, indexes):
        rows = {str(index.row()) for index in indexes}
        data = ",".join(rows)
        mime_data = QMimeData()
        mime_data.setData(MIME_INDEXES, QByteArray(data.encode()))
        return mime_data

    def mimeTypes(self):
        return [MIME_INDEXES]

    def supportedDropActions(self):
        return Qt.MoveAction


class CriteriaTable(QAbstractTableModel):
    """The criteria of the selected category, after a column of file counts when the category
    counts its files (Folder). The core dialog owns the order: sorting asks it to sort."""

    COUNT_COLUMN = 0

    def __init__(self, dialog_model, view, **kwargs):
        super().__init__(**kwargs)
        self._updating = False
        self.dialog_model = dialog_model
        self.model = dialog_model.criteria_list
        self.view = view
        self.view.setModel(self)
        self.model.view = self
        self.view.selectionModel().selectionChanged.connect(self._selection_changed)

    def has_counts(self) -> bool:
        return self.dialog_model.criteria_file_counts is not None

    def _value_column(self) -> int:
        return 1 if self.has_counts() else 0

    # --- Override
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.model)

    def columnCount(self, parent=QModelIndex()):
        if parent.isValid():
            return 0
        return 2 if self.has_counts() else 1

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        if index.column() == self._value_column():
            if role == Qt.DisplayRole:
                return self.model[index.row()]
        elif role == Qt.DisplayRole:
            return self.dialog_model.criteria_file_counts[index.row()]
        elif role == Qt.TextAlignmentRole:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal or role != Qt.DisplayRole or not self.has_counts():
            return None
        return tr("# of files") if section == self.COUNT_COLUMN else tr("Folder Path")

    # --- model --> view
    def refresh(self):
        self._updating = True
        self.beginResetModel()
        self.endResetModel()
        self._updating = False
        self.update_selection()

    def update_selection(self):
        selection = QItemSelection()
        for row in self.model.selected_indexes:
            selection.select(self.index(row, 0), self.index(row, self.columnCount() - 1))
        selection_model = self.view.selectionModel()
        selection_model.select(selection, QItemSelectionModel.ClearAndSelect)
        if self.model.selected_indexes:
            current = self.index(self.model.selected_indexes[0], 0)
            selection_model.setCurrentIndex(current, QItemSelectionModel.NoUpdate)
            self.view.scrollTo(current)

    # --- view --> model
    def _selection_changed(self, selected, deselected):
        if self._updating:
            return
        rows = [index.row() for index in self.view.selectionModel().selectedRows()]
        if rows != self.model.selected_indexes:
            self.model.select(rows)


class PrioritizeDialog(QDialog):
    def __init__(self, parent, app, **kwargs):
        flags = Qt.CustomizeWindowHint | Qt.WindowTitleHint | Qt.WindowSystemMenuHint
        super().__init__(parent, flags, **kwargs)
        self.prefs = app.prefs
        # Set while the dialog sizes the columns itself, so that only the user's resizing of the
        # count column is remembered.
        self._sizing_columns = False
        # Set while the dialog sets the sort indicator itself, which isn't a request to sort.
        self._setting_sort = False
        self._shown_category = None
        self._auto_sized = False
        self._default_splitter_sizes = None
        # The scaling (logical DPI) the dialog's lengths were worked out for; None until shown.
        self._dpi = None
        self._screen_check = QTimer(self)
        self._screen_check.setSingleShot(True)
        self._screen_check.setInterval(300)
        self._screen_check.timeout.connect(self._check_screen)
        self._setupUi()
        self.model = PrioritizeDialogModel(app=app.model)
        self.model.count_files_in_subfolders = self.prefs.prioritize_count_subfolders
        self.categoryList = ComboboxModel(model=self.model.category_list, view=self.categoryCombobox)
        self.criteriaTable = CriteriaTable(self.model, self.criteriaListView)
        self.prioritizationList = PrioritizationList(
            model=self.model.prioritization_list, view=self.prioritizationListView
        )
        header = self.criteriaListView.header()
        self.criteriaTable.modelAboutToBeReset.connect(self._criteria_about_to_change)
        self.criteriaTable.modelReset.connect(self._criteria_changed)
        header.sectionResized.connect(self._column_resized)
        header.sortIndicatorChanged.connect(self._sort_requested)
        # The vertical scrollbar comes and goes with the dialog's height, and the left side's
        # maximum width with it.
        self.criteriaListView.verticalScrollBar().rangeChanged.connect(self._limit_left_side)
        self.countSubfoldersCheckbox.setChecked(self.prefs.prioritize_count_subfolders)
        self.autoSizeCheckbox.setChecked(self.prefs.prioritize_auto_size_folder)
        self.countSubfoldersCheckbox.toggled.connect(self._count_subfolders_toggled)
        self.autoSizeCheckbox.toggled.connect(self._auto_size_toggled)
        self.model.view = self

        self.addCriteriaButton.clicked.connect(self.model.add_selected)
        self.criteriaListView.doubleClicked.connect(self.model.add_selected)
        self.removeCriteriaButton.clicked.connect(self.model.remove_selected)
        self.prioritizationListView.doubleClicked.connect(self.model.remove_selected)
        self.buttonBox.accepted.connect(self.accept)
        self.buttonBox.rejected.connect(self.reject)

    def _setupUi(self):
        self.setWindowTitle(tr("Re-Prioritize duplicates"))
        self.resize(*DEFAULT_SIZE)

        # widgets
        msg = tr(
            "Add criteria to the right box and click OK to send the dupes that correspond the "
            "best to these criteria to their respective group's "
            "reference position. Read the help file for more information."
        )
        self.promptLabel = QLabel(msg)
        self.promptLabel.setWordWrap(True)
        self.categoryCombobox = QComboBox()
        self.criteriaListView = QTreeView()
        self.criteriaListView.setRootIsDecorated(False)
        self.criteriaListView.setItemsExpandable(False)
        self.criteriaListView.setUniformRowHeights(True)
        self.criteriaListView.setAllColumnsShowFocus(True)
        self.criteriaListView.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.criteriaListView.setSelectionMode(QAbstractItemView.ExtendedSelection)
        header = self.criteriaListView.header()
        header.setSectionsMovable(False)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        # Size the columns to all of their rows, not only those in view.
        header.setResizeContentsPrecision(-1)
        self.countSubfoldersCheckbox = QCheckBox(tr("Include files in subfolders"))
        self.countSubfoldersCheckbox.setToolTip(
            tr("Count the files in each folder's subfolders too: a folder's criterion applies to them as well.")
        )
        self.autoSizeCheckbox = QCheckBox(tr("Auto-size window when Folder selected"))
        self.addCriteriaButton = QPushButton(self.style().standardIcon(QStyle.SP_ArrowRight), "")
        self.removeCriteriaButton = QPushButton(self.style().standardIcon(QStyle.SP_ArrowLeft), "")
        self.prioritizationListView = QListView()
        self.prioritizationListView.setAcceptDrops(True)
        self.prioritizationListView.setDragEnabled(True)
        self.prioritizationListView.setDragDropMode(QAbstractItemView.InternalMove)
        self.prioritizationListView.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.prioritizationListView.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.buttonBox = QDialogButtonBox()
        self.buttonBox.setStandardButtons(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)

        # layout
        self.mainLayout = QVBoxLayout(self)
        self.mainLayout.addWidget(self.promptLabel)
        self.splitter = QSplitter()
        sp = self.splitter.sizePolicy()
        sp.setVerticalPolicy(QSizePolicy.Expanding)
        self.splitter.setSizePolicy(sp)
        self.leftSide = QWidget()
        self.leftWidgetsLayout = QVBoxLayout()
        self.leftWidgetsLayout.addWidget(self.categoryCombobox)
        self.leftWidgetsLayout.addWidget(self.criteriaListView)
        self.leftSide.setLayout(self.leftWidgetsLayout)
        self.splitter.addWidget(self.leftSide)
        self.rightSide = QWidget()
        self.rightWidgetsLayout = QHBoxLayout()
        self.addRemoveButtonsLayout = QVBoxLayout()
        self.addRemoveButtonsLayout.addItem(vertical_spacer())
        self.addRemoveButtonsLayout.addWidget(self.addCriteriaButton)
        self.addRemoveButtonsLayout.addWidget(self.removeCriteriaButton)
        self.addRemoveButtonsLayout.addItem(vertical_spacer())
        self.rightWidgetsLayout.addLayout(self.addRemoveButtonsLayout)
        self.rightWidgetsLayout.addWidget(self.prioritizationListView)
        self.rightSide.setLayout(self.rightWidgetsLayout)
        self.splitter.addWidget(self.rightSide)
        self.mainLayout.addWidget(self.splitter)
        # Beside the buttons rather than in the left side, whose width would then be at least
        # that of the longer label, or, wrapped, not tall enough for the list: a splitter doesn't
        # pass a wrapped label's height on to the dialog.
        self.bottomLayout = QHBoxLayout()
        self.folderOptionsLayout = QVBoxLayout()
        self.folderOptionsLayout.addWidget(self.countSubfoldersCheckbox)
        self.folderOptionsLayout.addWidget(self.autoSizeCheckbox)
        self.bottomLayout.addLayout(self.folderOptionsLayout)
        self.bottomLayout.addItem(horizontal_spacer())
        self.bottomLayout.addWidget(self.buttonBox, 0, Qt.AlignBottom)
        self.mainLayout.addLayout(self.bottomLayout)

    # --- Criteria list
    def _criteria_about_to_change(self):
        # The model reset sizes the columns anew, and that isn't the user's resizing either.
        self._sizing_columns = True

    def _criteria_changed(self):
        counts = self.criteriaTable.has_counts()
        self.criteriaListView.setHeaderHidden(not counts)
        self.countSubfoldersCheckbox.setVisible(counts)
        self.autoSizeCheckbox.setVisible(counts)
        category_changed = self.model.category is not self._shown_category
        self._shown_category = self.model.category
        if category_changed and counts:
            # The order the category gives is ascending by folder; it isn't remembered.
            self._setting_sort = True
            self.criteriaListView.header().setSortIndicator(1, Qt.AscendingOrder)
            self._setting_sort = False
        self._size_columns()
        self._set_list_minimum_height()
        if category_changed:
            self._fit_window()

    def _set_list_minimum_height(self):
        # With its header and scrollbar, the folder list could otherwise be left a row or none
        # in the default size when the font is large (high DPI).
        view = self.criteriaListView
        height = 0
        if self.criteriaTable.has_counts() and self.criteriaTable.rowCount():
            scrollbar = self.style().pixelMetric(QStyle.PM_ScrollBarExtent)
            rows = min(MIN_FOLDER_ROWS, self.criteriaTable.rowCount())
            height = 2 * view.frameWidth() + view.header().sizeHint().height() + scrollbar
            height += rows * view.sizeHintForRow(0)
        view.setMinimumHeight(height)

    def _content_width(self, column: int) -> int:
        view = self.criteriaListView
        header = view.header()
        # Not header.sectionSizeHint(): it keeps room beside the label for the sort arrow, which
        # the Windows style draws above the label instead. The style's label rectangle gives the
        # padding the label really gets, which PM_HeaderMargin understates at high DPI.
        option = QStyleOptionHeader()
        # What header.initStyleOption() does, which can't be called here: it is protected, and
        # PyQt builds that don't expose protected methods (Fedora's, for one) allow them only on
        # objects created from Python, while the view creates its header. Calling it raises
        # "RuntimeError: no access to protected functions or signals for objects not created
        # from Python" when the Folder category is chosen.
        option.initFrom(header)
        option.state = QStyle.State_Raised
        option.orientation = header.orientation()
        if header.orientation() == Qt.Horizontal:
            option.state |= QStyle.State_Horizontal
        if header.isEnabled():
            option.state |= QStyle.State_Enabled
        option.section = column
        option.text = self.criteriaTable.headerData(column, Qt.Horizontal) or ""
        option.rect = QRect(0, 0, 1000, header.sizeHint().height())
        label_rect = header.style().subElementRect(QStyle.SE_HeaderLabel, option, header)
        padding = option.rect.width() - label_rect.width()
        label_width = header.fontMetrics().horizontalAdvance(option.text) + padding
        return max(view.sizeHintForColumn(column), label_width)

    def _list_width(self) -> int:
        """The folder list's width with both columns at their own width."""
        view = self.criteriaListView
        header = view.header()
        width = 2 * view.frameWidth() + header.sectionSize(0) + header.sectionSize(1)
        if view.verticalScrollBar().maximum() > 0:
            width += self.style().pixelMetric(QStyle.PM_ScrollBarExtent)
        return width

    def _limit_left_side(self, *args):
        # A wider window widens the list of chosen criteria rather than the folder list past
        # its columns, which would only add blank space.
        maximum = QWIDGETSIZE_MAX
        if self.criteriaTable.has_counts():
            margins = self.leftWidgetsLayout.contentsMargins()
            maximum = max(
                self.leftSide.minimumSizeHint().width(), self._list_width() + margins.left() + margins.right()
            )
        self.leftSide.setMaximumWidth(maximum)

    def _size_columns(self):
        header = self.criteriaListView.header()
        self._sizing_columns = True
        try:
            counts = self.criteriaTable.has_counts()
            # With one column, it spans the list; with the folders, the paths keep their width,
            # and the list scrolls sideways when they don't fit.
            header.setStretchLastSection(not counts)
            if counts:
                # The remembered width is kept as at 100% scaling, so that it fits on any screen.
                width = self._px(self.prefs.prioritize_count_column_width)
                if not width:
                    width = self._content_width(0) + self._px(COUNT_COLUMN_EXTRA)
                header.setSectionResizeMode(0, QHeaderView.Interactive)
                header.resizeSection(0, width)
                # The paths' width is the longest path's; only the count column is the user's.
                header.setSectionResizeMode(1, QHeaderView.Fixed)
                header.resizeSection(1, self._content_width(1))
            else:
                header.setSectionResizeMode(0, QHeaderView.Interactive)
        finally:
            self._sizing_columns = False
        self._limit_left_side()

    def _column_resized(self, logical_index, old_size, new_size):
        if self._sizing_columns or logical_index != 0 or not self.criteriaTable.has_counts():
            return
        # Qt resizes the column itself too, to a new minimum width for one; only the user's drag
        # (or double-click) of its edge, made with the button down, is a width to remember.
        if QApplication.mouseButtons() & Qt.LeftButton:
            self.prefs.prioritize_count_column_width = max(1, round(new_size * 96 / self.logicalDpiY()))
        self._limit_left_side()

    def _sort_requested(self, logical_index, order):
        if not self._setting_sort:
            self.model.sort_criteria(
                by_count=logical_index == CriteriaTable.COUNT_COLUMN, descending=order == Qt.DescendingOrder
            )

    def _count_subfolders_toggled(self, checked):
        self.prefs.prioritize_count_subfolders = checked
        self.model.set_count_files_in_subfolders(checked)
        # The counts may be wider or narrower.
        self._fit_window()

    def _auto_size_toggled(self, checked):
        self.prefs.prioritize_auto_size_folder = checked
        self._fit_window()

    # --- Scaling
    def _px(self, length: int) -> int:
        """``length``, given in pixels at 100% scaling, in pixels on the dialog's screen."""
        return round(length * self.logicalDpiY() / 96)

    def _apply_scaled_lengths(self):
        self._sizing_columns = True
        try:
            self.criteriaListView.header().setMinimumSectionSize(self._px(MIN_COLUMN_WIDTH))
        finally:
            self._sizing_columns = False
        for layout in (self.leftWidgetsLayout, self.rightWidgetsLayout):
            margins = layout.contentsMargins()
            margins.setBottom(self._px(LISTS_BOTTOM_MARGIN))
            layout.setContentsMargins(margins)
        margins = self.mainLayout.contentsMargins()
        margins.setBottom(self._px(DIALOG_BOTTOM_MARGIN))
        self.mainLayout.setContentsMargins(margins)

    def moveEvent(self, event):
        super().moveEvent(event)
        if self._dpi is not None:
            self._screen_check.start()

    def _check_screen(self):
        # After some drags between screens of different scaling, Qt keeps the dialog on the
        # screen it left, and with it that screen's fonts and lengths. The screen under its
        # centre once it stops moving is the one it is on.
        window = self.windowHandle()
        screen = QApplication.screenAt(self.frameGeometry().center())
        if window is not None and screen is not None and screen is not window.screen():
            window.setScreen(screen)

    def _screen_changed(self, screen):
        # From the screen, not the dialog: the dialog's fonts may follow only after this signal.
        dpi = round(screen.logicalDotsPerInchY())
        if dpi == self._dpi:
            return
        # Windows resizes the dialog by the ratio of the two screens' scaling right after this
        # signal, the fonts having changed already, but within the minimum size and with the
        # column widths and the folder list's maximum width worked out for the old screen. So
        # the sizes are taken now, before that resize, and set again once the lengths that
        # depend on the screen are worked out anew.
        ratio = dpi / self._dpi
        self._dpi = dpi
        # Not below the default size, which the dialog opens at whatever the screen's scaling.
        size = (
            max(DEFAULT_SIZE[0], round(self.width() * ratio)),
            max(DEFAULT_SIZE[1], round(self.height() * ratio)),
        )
        splitter_sizes = [round(length * ratio) for length in self.splitter.sizes()]
        if self._default_splitter_sizes:
            self._default_splitter_sizes = [round(length * ratio) for length in self._default_splitter_sizes]
        QTimer.singleShot(0, lambda: self._rescale(size, splitter_sizes))

    def _rescale(self, size, splitter_sizes):
        self._apply_scaled_lengths()
        self._size_columns()
        self._set_list_minimum_height()
        self.splitter.updateGeometry()
        self.mainLayout.activate()
        self.resize(*size)
        QTimer.singleShot(0, lambda: self._restore_splitter(splitter_sizes))

    def _restore_splitter(self, sizes):
        # As a share: the dialog may have been kept at its default size rather than scaled.
        total = sum(self.splitter.sizes())
        left = min(round(total * sizes[0] / max(1, sum(sizes))), self.leftSide.maximumWidth())
        self.splitter.setSizes([left, total - left])
        if self._auto_sized:
            self._fit_window()

    # --- Window size
    def showEvent(self, event):
        super().showEvent(event)
        if self._dpi is None:
            self._dpi = self.logicalDpiY()
            self.windowHandle().screenChanged.connect(self._screen_changed)
            # Built before it had a screen, the dialog took the primary screen's scaling.
            self._apply_scaled_lengths()
            self._size_columns()
            self._set_list_minimum_height()
        if self._default_splitter_sizes is None:
            # The splitter has its first sizes once the shown dialog is laid out.
            QTimer.singleShot(0, self._remember_splitter_sizes)

    def _remember_splitter_sizes(self):
        self._default_splitter_sizes = self.splitter.sizes()

    def _available_geometry(self):
        # The screen the dialog is on, not the one Qt last placed it on, which a move by hand
        # may not have updated yet.
        screen = QApplication.screenAt(self.frameGeometry().center()) or self.screen()
        return screen.availableGeometry()

    def _fit_window(self):
        if not self.isVisible():
            return
        if self.criteriaTable.has_counts() and self.autoSizeCheckbox.isChecked():
            self._auto_size()
        elif self._auto_sized:
            self._set_size(*DEFAULT_SIZE)
            if self._default_splitter_sizes:
                QTimer.singleShot(0, lambda: self.splitter.setSizes(self._default_splitter_sizes))
            self._auto_sized = False

    def _auto_size(self):
        """Size the dialog to show every row of the criteria list at full width, within the
        screen: the list of chosen criteria gives up width down to its minimum, and the dialog
        doesn't shrink below its default size."""
        view = self.criteriaListView
        header = view.header()
        scrollbar = self.style().pixelMetric(QStyle.PM_ScrollBarExtent)
        screen = self._available_geometry()
        frame = self.frameGeometry()
        max_width = screen.width() - (frame.width() - self.width())
        max_height = screen.height() - (frame.height() - self.height())
        rows = self.criteriaTable.rowCount()
        list_width = 2 * view.frameWidth() + header.sectionSize(0) + header.sectionSize(1)
        list_height = 2 * view.frameWidth() + header.sizeHint().height()
        if rows:
            list_height += rows * view.sizeHintForRow(0)

        height = max(DEFAULT_SIZE[1], self.height() - view.height() + list_height)
        scrolls_down = scrolls_across = False
        if height > max_height:
            height = max_height
            list_width += scrollbar
            scrolls_down = True
        # Everything across the dialog but the criteria list, at the right side's present width.
        beside_list = self.width() - view.width()
        right = self.rightSide.width()
        width = max(DEFAULT_SIZE[0], beside_list + list_width)
        if width > max_width:
            width = max_width
            beside_right_list = right - self.prioritizationListView.width()
            min_list = min(MIN_PRIORITIZATIONS_WIDTH, int(width * MIN_PRIORITIZATIONS_SHARE))
            right = max(beside_right_list + min_list, right - (beside_list + list_width - width))
            if beside_list - self.rightSide.width() + right + list_width > width:
                # The criteria list scrolls sideways.
                height = min(max_height, height + scrollbar)
                scrolls_across = True
        self._set_size(width, height)
        splitter_room = self.splitter.width() - self.splitter.handleWidth() + width - self.width()
        # Set once the resize has reached the splitter, which would otherwise share the new width
        # between both sides.
        sizes = [splitter_room - right, right]
        # A list sized to fit exactly keeps scrollbars it had while smaller: each takes the room
        # whose lack keeps the other shown. So those it won't need are off until it is laid out.
        if not scrolls_down:
            view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        if not scrolls_across:
            view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        QTimer.singleShot(0, lambda: self._set_auto_size_splitter(sizes))
        self._auto_sized = True

    def _set_auto_size_splitter(self, sizes):
        self.splitter.setSizes(sizes)
        QTimer.singleShot(0, self._restore_scrollbars)

    def _restore_scrollbars(self):
        self.criteriaListView.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.criteriaListView.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)

    def _set_size(self, width: int, height: int) -> None:
        """Resize the dialog around its centre, kept on its screen."""
        # Showing or hiding the checkboxes, and the folder list's minimum height, change the
        # dialog's minimum size only once its layouts run, which would otherwise come after
        # this resize and limit it. The splitter passes its sides' change on only when told.
        self.splitter.updateGeometry()
        self.mainLayout.activate()
        screen = self._available_geometry()
        frame = self.frameGeometry()
        target = QRect(0, 0, width + frame.width() - self.width(), height + frame.height() - self.height())
        target.moveCenter(frame.center())
        target.moveLeft(max(screen.left(), min(target.left(), screen.right() - target.width() + 1)))
        target.moveTop(max(screen.top(), min(target.top(), screen.bottom() - target.height() + 1)))
        self.resize(width, height)
        self.move(target.topLeft())
