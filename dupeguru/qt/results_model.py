# Created By: Virgil Dupras
# Created On: 2009-04-23
# Copyright 2015 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from PyQt6.QtCore import QEvent, QModelIndex, QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPalette
from PyQt6.QtWidgets import QStyle, QStyledItemDelegate, QTableView

from dupeguru.qt.table import Table


class SearchHighlightDelegate(QStyledItemDelegate):
    """Paint the matched substring of search hits with a strong highlight."""

    highlight_color = QColor(255, 213, 77)

    def _highlight_info(self, opt, index):
        model = index.model()
        regex = getattr(model, "search_regex", None)
        if regex is None or index.row() not in getattr(model, "search_matches", set()):
            return None
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if not isinstance(text, str) or not regex.search(text):
            return None
        font = index.data(Qt.ItemDataRole.FontRole)
        if not isinstance(font, QFont):
            font = opt.font
        metrics = QFontMetrics(font)
        left_margin = 2
        available_width = max(0, opt.rect.width() - left_margin * 2)
        display_text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, available_width)
        if not regex.search(display_text):
            return None
        return regex, font, metrics, display_text, left_margin

    def _paint_background(self, painter, opt, index):
        if opt.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(opt.rect, opt.palette.highlight())
            return
        background = index.data(Qt.ItemDataRole.BackgroundRole)
        if isinstance(background, QBrush) and background.color().isValid():
            painter.fillRect(opt.rect, background)
        else:
            painter.fillRect(opt.rect, opt.palette.base())

    def _text_color(self, opt, index):
        foreground = index.data(Qt.ItemDataRole.ForegroundRole)
        if isinstance(foreground, QBrush) and foreground.color().isValid():
            return foreground.color()
        return opt.palette.color(QPalette.ColorRole.Text)

    def _paint_matches(self, painter, opt, metrics, regex, display_text, text_color, baseline, x):
        position = 0
        for match in regex.finditer(display_text):
            if match.start() > position:
                segment = display_text[position : match.start()]
                painter.setPen(text_color)
                painter.drawText(x, baseline, segment)
                x += metrics.horizontalAdvance(segment)
            segment = match.group(0)
            if segment:
                segment_width = metrics.horizontalAdvance(segment)
                painter.fillRect(QRect(x, opt.rect.top(), segment_width, opt.rect.height()), self.highlight_color)
                painter.setPen(QColor(0, 0, 0))
                painter.drawText(x, baseline, segment)
                x += segment_width
            position = match.end()
        if position < len(display_text):
            painter.setPen(text_color)
            painter.drawText(x, baseline, display_text[position:])

    def paint(self, painter, opt, index):
        info = self._highlight_info(opt, index)
        if info is None:
            return super().paint(painter, opt, index)
        regex, font, metrics, display_text, left_margin = info
        painter.save()
        self._paint_background(painter, opt, index)
        painter.setFont(font)
        text_color = self._text_color(opt, index)
        baseline = opt.rect.center().y() + (metrics.ascent() - metrics.descent()) // 2
        x = opt.rect.left() + left_margin
        self._paint_matches(painter, opt, metrics, regex, display_text, text_color, baseline, x)
        painter.restore()


class ResultsModel(Table):
    def __init__(self, app, view, **kwargs):
        model = app.model.result_table
        super().__init__(model, view, **kwargs)
        view.horizontalHeader().setSortIndicator(1, Qt.SortOrder.AscendingOrder)
        font = view.font()
        font.setPointSize(app.prefs.tableFontSize)
        view.setFont(font)
        fm = QFontMetrics(font)
        view.verticalHeader().setDefaultSectionSize(fm.height() + 2)
        self._configure_marked_column()

        app.willSavePrefs.connect(self.appWillSavePrefs)
        self.prefs = app.prefs
        self.search_matches = set()
        self.search_regex = None
        self._search_pattern = None
        self.search_highlight_color = QColor(255, 220, 90, 130)
        self._group_parity_by_id = {}
        self._row_index_by_id = {}
        self._applying_widths = False
        self._name_path_at_defaults = False
        self._default_widths_applied = False
        self._has_custom_column_widths = self._detect_custom_column_widths()
        self._rebuild_group_parity()
        self.apply_checkering()
        header = view.horizontalHeader()
        header.sectionResized.connect(self._on_section_resized)
        view.viewport().installEventFilter(self)
        if not self._has_custom_column_widths:
            if view.viewport().width() > 0:
                self.apply_default_column_widths()
            else:
                QTimer.singleShot(0, self.apply_default_column_widths)

    def _configure_marked_column(self):
        """Keep the checkbox-only column narrow on every style/DPI.

        Qt's header default minimum section size is based on the font and
        can be much wider than a checkbox, so lower it and size the marked
        column from the style's checkbox indicator width.
        """
        header = self.view.horizontalHeader()
        indicator = self.view.style().pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, self.view)
        marked_width = max(20, indicator + 4)
        header.setMinimumSectionSize(marked_width)
        columns = getattr(self.model, "_columns", None)
        if columns is None:
            return
        marked_column = columns.coldata.get("marked")
        if marked_column is None:
            return
        marked_column.default_width = marked_width
        marked_column.width = marked_width
        marked_column.fixed_width = marked_width
        header.resizeSection(marked_column.logical_index, marked_width)

    # --- Checkering/group backgrounds
    def _rebuild_group_parity(self):
        self._group_parity_by_id = {}
        self._row_index_by_id = {id(row): index for index, row in enumerate(self.model)}
        groups = getattr(getattr(self.model, "app", None), "results", None)
        group_list = getattr(groups, "groups", None) if groups is not None else None
        if group_list:
            self._group_parity_by_id = {id(group): index % 2 for index, group in enumerate(group_list)}

    def refresh(self):
        self._rebuild_group_parity()
        super().refresh()

    def apply_checkering(self):
        checkering = bool(getattr(self.prefs, "result_table_checkering", False))
        group_checkering = checkering and bool(getattr(self.prefs, "result_table_group_checkering", False))
        # Group checkering paints its own backgrounds via BackgroundRole;
        # plain alternating row colors handle the non-group mode.
        self.view.setAlternatingRowColors(checkering and not group_checkering)
        if self.rowCount(QModelIndex()) and self.columnCount(QModelIndex()):
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(self.rowCount(QModelIndex()) - 1, self.columnCount(QModelIndex()) - 1),
            )

    def _group_background(self, row):
        if not (
            getattr(self.prefs, "result_table_checkering", False)
            and getattr(self.prefs, "result_table_group_checkering", False)
        ):
            return None
        parity = self._group_parity_by_id.get(id(getattr(row, "_group", None)), 0)
        role = QPalette.ColorRole.AlternateBase if parity else QPalette.ColorRole.Base
        return QBrush(self.view.palette().color(role))

    def _row_background(self, row):
        """Background for a row, keeping reference rows in the checkering.

        A reference row only overrides the checkering colors when its
        configured background differs from the default background color;
        otherwise it takes the plain/group stripe color like every other
        row, so the pattern does not break at each group boundary.
        """
        palette = self.view.palette()
        ref_background = self.prefs.result_table_ref_background_color
        if row.isref and ref_background != palette.color(QPalette.ColorRole.Base):
            return QBrush(ref_background)
        group_background = self._group_background(row)
        if group_background is not None:
            return group_background
        if getattr(self.prefs, "result_table_checkering", False):
            index = self._row_index_by_id.get(id(row))
            if index is not None:
                role = QPalette.ColorRole.AlternateBase if index % 2 else QPalette.ColorRole.Base
                return QBrush(palette.color(role))
        if row.isref:
            return QBrush(ref_background)
        return None

    # --- Default column widths
    def _detect_custom_column_widths(self):
        """True when widths saved at load time differ from static defaults."""
        columns = getattr(self.model, "_columns", None)
        if columns is None:
            return False
        static_defaults = {col.attrname: col.default_width for col in self.COLUMNS}
        savename = getattr(columns, "savename", "ResultTable")
        saved_widths = getattr(self.prefs, "_result_column_saved_widths", None)
        if saved_widths is None:
            saved_widths = {}
            for column in columns.column_list:
                saved = self.prefs.get_value(f"{savename}.Columns.{column.name}")
                if isinstance(saved, dict) and "width" in saved:
                    saved_widths[(savename, column.name)] = saved["width"]
        return any(
            width and width != static_defaults.get(column.name)
            for column in columns.column_list
            if column.default_visible
            for width in [saved_widths.get((savename, column.name))]
            if column.name != "marked"
        )

    def _header_fit_width(self, column):
        # Header text plus margins/grip only. QHeaderView.sectionSizeHint
        # additionally reserves sort-arrow space on every column, which
        # wastes ~10% of the width in small windows.
        header = self.view.horizontalHeader()
        text_width = QFontMetrics(header.font()).horizontalAdvance(column.display or column.name)
        style = header.style()
        margin = style.pixelMetric(QStyle.PixelMetric.PM_HeaderMargin, None, header)
        grip = style.pixelMetric(QStyle.PixelMetric.PM_HeaderGripMargin, None, header)
        return max(text_width + 2 * margin + grip + 4, header.minimumSectionSize())

    def _fit_column_names(self, columns):
        # Every default-visible column other than Marked/Name/Folder is
        # fitted to its header (Size, Dimensions, Match %, Duration, ...),
        # matching the Picture-mode arrangement in all modes.
        return {
            column.name
            for column in columns.column_list
            if column.default_visible and column.name not in ("marked", "name", "folder_path")
        }

    def _fixed_width_total(self, columns, header, fit_columns):
        fixed_total = 0
        for column in columns.column_list:
            if header.isSectionHidden(column.logical_index):
                continue
            if column.name in fit_columns:
                width = self._header_fit_width(column)
                column.default_width = width
                fixed_total += width
            elif column.name not in ("name", "folder_path"):
                fixed_total += header.sectionSize(column.logical_index)
        return fixed_total

    def _name_path_widths(self, columns, header, remaining):
        name_column = columns.coldata.get("name")
        path_column = columns.coldata.get("folder_path")
        name_visible = name_column is not None and not header.isSectionHidden(name_column.logical_index)
        path_visible = path_column is not None and not header.isSectionHidden(path_column.logical_index)
        widths = {}
        if name_visible and path_visible:
            min_name = self._header_fit_width(name_column)
            min_path = self._header_fit_width(path_column)
            name_width = (remaining * 2) // 3
            name_width = max(min_name, min(name_width, max(min_name, remaining - min_path)))
            path_width = max(min_path, remaining - name_width)
            widths[name_column.logical_index] = name_width
            widths[path_column.logical_index] = path_width
        elif name_visible:
            widths[name_column.logical_index] = remaining
        elif path_visible:
            widths[path_column.logical_index] = remaining
        return widths

    def _apply_fit_widths(self, columns, header, fit_columns):
        for column in columns.column_list:
            if column.name in fit_columns and not header.isSectionHidden(column.logical_index):
                header.resizeSection(column.logical_index, column.default_width)

    def apply_default_column_widths(self, force=False):
        """Fit default-visible columns to their headers; split the rest
        between Filename and Folder, with priority (2:1) to Filename."""
        if self._applying_widths:
            return
        if self._has_custom_column_widths and not force:
            return
        header = self.view.horizontalHeader()
        viewport_width = self.view.viewport().width()
        if viewport_width <= 0:
            return
        columns = getattr(self.model, "_columns", None)
        if columns is None:
            return
        fit_columns = self._fit_column_names(columns)
        self._applying_widths = True
        try:
            fixed_total = self._fixed_width_total(columns, header, fit_columns)
            remaining = max(0, viewport_width - fixed_total)
            widths = self._name_path_widths(columns, header, remaining)
            self._apply_fit_widths(columns, header, fit_columns)
            for logical_index, width in widths.items():
                header.resizeSection(logical_index, width)
        finally:
            self._applying_widths = False
        self._default_widths_applied = True
        self._name_path_at_defaults = True
        if force:
            self._has_custom_column_widths = False

    def _on_section_resized(self, logical_index, old_size, new_size):
        if self._applying_widths:
            return
        columns = getattr(self.model, "_columns", None)
        if columns is None:
            return
        column = columns.column_by_index(logical_index)
        if column.name not in ("name", "folder_path"):
            return
        partner_name = "folder_path" if column.name == "name" else "name"
        partner = columns.coldata.get(partner_name)
        if partner is None:
            return
        header = self.view.horizontalHeader()
        if header.isSectionHidden(partner.logical_index):
            return
        # Dragging the Filename|Folder border redistributes width between
        # those two columns only; all other columns keep their widths.
        target = max(header.minimumSectionSize(), header.sectionSize(partner.logical_index) - (new_size - old_size))
        self._applying_widths = True
        try:
            header.resizeSection(partner.logical_index, target)
        finally:
            self._applying_widths = False
        self._name_path_at_defaults = False
        self._has_custom_column_widths = True

    def eventFilter(self, obj, event):
        try:
            viewport = self.view.viewport()
        except RuntimeError:
            return False
        if obj == viewport and event.type() == QEvent.Type.Resize:
            if self._applying_widths:
                # Resizing sections can toggle a scrollbar and change the
                # viewport width while widths are being applied. Reapply once
                # the current pass finishes so the columns still fill it.
                QTimer.singleShot(0, self.apply_default_column_widths)
            elif self._name_path_at_defaults or (
                not self._default_widths_applied and not self._has_custom_column_widths
            ):
                self.apply_default_column_widths()
        return super().eventFilter(obj, event)

    def find_matching_rows(self, regex):
        if regex is None:
            return []
        matches = []
        for row_index in range(len(self.model)):
            try:
                path = str(self.model[row_index]._dupe.path)
            except (AttributeError, IndexError):
                continue
            if regex.search(path):
                matches.append(row_index)
        return matches

    def set_search_matches(self, rows, regex=None):
        rows = set(rows)
        pattern = getattr(regex, "pattern", None)
        if rows == self.search_matches and pattern == self._search_pattern:
            return
        self.search_matches = rows
        self.search_regex = regex
        self._search_pattern = pattern
        index = QModelIndex()
        row_count = self.rowCount(index)
        column_count = self.columnCount(index)
        if row_count and column_count:
            top_left = self.index(0, 0)
            bottom_right = self.index(row_count - 1, column_count - 1)
            if top_left.isValid() and bottom_right.isValid():
                self.dataChanged.emit(top_left, bottom_right)

    def data(self, index, role):
        if index.isValid() and role == Qt.ItemDataRole.BackgroundRole and index.row() in self.search_matches:
            return QBrush(self.search_highlight_color)
        return super().data(index, role)

    def _getData(self, row, column, role):
        if column.name == "marked":
            if role == Qt.ItemDataRole.BackgroundRole:
                return self._row_background(row)
            if role == Qt.ItemDataRole.CheckStateRole and row.markable:
                return Qt.CheckState.Checked if row.marked else Qt.CheckState.Unchecked
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return column.alignment
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            data = row.data_delta if self.model.delta_values else row.data
            return data[column.name]
        elif role == Qt.ItemDataRole.ForegroundRole:
            if row.isref:
                return QBrush(self.prefs.result_table_ref_foreground_color)
            elif row.is_cell_delta(column.name):
                return QBrush(self.prefs.result_table_delta_foreground_color)
        elif role == Qt.ItemDataRole.BackgroundRole:
            return self._row_background(row)
        elif role == Qt.ItemDataRole.FontRole:
            font = QFont(self.view.font())
            if self.prefs.reference_bold_font:
                font.setBold(row.isref)
            return font
        elif role == Qt.ItemDataRole.EditRole and column.name == "name":
            return row.data[column.name]
        return None

    def _getFlags(self, row, column):
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if column.name == "marked":
            if row.markable:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
        elif column.name == "name":
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def _setData(self, row, column, value, role):
        if role == Qt.ItemDataRole.CheckStateRole:
            if column.name == "marked":
                row.marked = bool(value)
                return True
        elif role == Qt.ItemDataRole.EditRole and column.name == "name":
            return self.model.rename_selected(value)
        return False

    def sort(self, column, order):
        column = self.model.COLUMNS[column]
        self.model.sort(column.name, order == Qt.SortOrder.AscendingOrder)

    # --- Properties
    @property
    def power_marker(self):
        return self.model.power_marker

    @power_marker.setter
    def power_marker(self, value):
        self.model.power_marker = value

    @property
    def delta_values(self):
        return self.model.delta_values

    @delta_values.setter
    def delta_values(self, value):
        self.model.delta_values = value

    # --- Events
    def appWillSavePrefs(self):
        self.model._columns.save_columns()

    # --- model --> view
    def invalidate_markings(self):
        # redraw view
        # HACK. this is the only way I found to update the widget without reseting everything
        self.view.scroll(0, 1)
        self.view.scroll(0, -1)


class ResultsView(QTableView):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setItemDelegate(SearchHighlightDelegate(self))

    # --- Override
    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                current = self.currentIndex()
                if current.isValid():
                    point = self.visualRect(current).center()
                else:
                    point = self.viewport().rect().center()
                self.contextMenuRequested.emit(self.viewport().mapToGlobal(point))
            else:
                self.returnPressed.emit()
            return
        if event.text() == " ":
            self.spacePressed.emit()
            return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        self.doubleClicked.emit(QModelIndex())
        # We don't call the superclass' method because the default behavior is to rename the cell.

    # --- Signals
    spacePressed = pyqtSignal()
    returnPressed = pyqtSignal()
    contextMenuRequested = pyqtSignal(object)
