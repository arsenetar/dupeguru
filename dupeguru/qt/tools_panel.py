# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License for more details.

"""The settings page for the external tools.

Adapted from qpy-rsync's tools panel: row zero is always the fixed diff
tool (same editable columns/flags, cannot be removed, empty command =
automatically detected), followed by the user's external tools.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dupeguru.core.external_tools import (
    DIFF_TOOL_NAME,
    PLACEHOLDER_HELP,
    ExternalTool,
    ExternalToolError,
    unknown_placeholders,
)
from dupeguru.hscommon.trans import trget

tr = trget("ui")

COLUMNS = (tr("Name"), tr("Command"), tr("Options"), tr("Enabled"), tr("Mode"))

_DEFAULT_DIFF = ExternalTool(name=DIFF_TOOL_NAME, command="", is_diff=True)


def _as_diff_tool(tool: ExternalTool) -> ExternalTool:
    """The diff tool with the fixed-row invariants applied."""
    return ExternalTool(
        name=tool.name.strip() or DIFF_TOOL_NAME,
        command=tool.command.strip(),
        options=tool.options,
        enabled=tool.enabled,
        terminal=tool.terminal,
        console=tool.console,
        is_diff=True,
    )


class ExternalToolDialog(QDialog):
    """Edit one external tool (or the diff tool, with ``is_diff``)."""

    def __init__(self, parent=None, tool=None, *, is_diff=False):
        super().__init__(parent)
        self._is_diff = is_diff or bool(tool is not None and tool.is_diff)
        self.setWindowTitle(tr("Diff tool") if self._is_diff else tr("External tool"))
        self.resize(560, 460)

        layout = QVBoxLayout(self)
        self.name_edit = QLineEdit(self)
        self.name_edit.setPlaceholderText(tr(DIFF_TOOL_NAME) if self._is_diff else "Kate")
        self.command_edit = QLineEdit(self)
        self.command_edit.setPlaceholderText(
            tr("empty detects the diff tool automatically") if self._is_diff else "kate %d/%f"
        )
        self.options_edit = QLineEdit(self)
        self.options_edit.setPlaceholderText(tr("options for the tool"))

        form = QVBoxLayout()
        for label, edit in (
            (tr("Name"), self.name_edit),
            (tr("Command"), self.command_edit),
            (tr("Options"), self.options_edit),
        ):
            caption = QLabel(label, self)
            form.addWidget(caption)
            form.addWidget(edit)
        layout.addLayout(form)

        self.enabled_box = QCheckBox(tr("Offer the tool in the context menu"), self)
        self.enabled_box.setChecked(True)
        layout.addWidget(self.enabled_box)
        mode_label = QLabel(tr("Run in:"), self)
        layout.addWidget(mode_label)
        self.mode_combo = QComboBox(self)
        self.mode_combo.addItem(tr("Detached (background)"), "detached")
        self.mode_combo.addItem(tr("Terminal window"), "terminal")
        self.mode_combo.addItem(tr("Console window"), "console")
        self.mode_combo.setToolTip(
            tr(
                "Detached runs the command in the background with no console. "
                "Terminal opens the system terminal emulator and keeps it open "
                "after the command finishes. Console shows the command's output "
                "in a text box inside dupeGuru."
            )
        )
        layout.addWidget(self.mode_combo)

        self.warning = QLabel(self)
        self.warning.setWordWrap(True)
        self.warning.setVisible(False)
        layout.addWidget(self.warning)

        help_box = QGroupBox(tr("Placeholders"), self)
        help_layout = QVBoxLayout(help_box)
        help_text = "\n".join(f"{name}   {tr(text)}" for name, text in PLACEHOLDER_HELP)
        help_label = QLabel(help_text, help_box)
        help_label.setTextFormat(Qt.TextFormat.PlainText)
        help_label.setWordWrap(True)
        help_layout.addWidget(help_label)
        layout.addWidget(help_box, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if tool is not None:
            self.name_edit.setText(tool.name)
            self.command_edit.setText(tool.command)
            self.options_edit.setText(tool.options)
            self.enabled_box.setChecked(tool.enabled)
            index = self.mode_combo.findData(tool.run_mode)
            if index >= 0:
                self.mode_combo.setCurrentIndex(index)
        self.command_edit.textChanged.connect(self._check_command)

    def _check_command(self) -> None:
        """Warn about a placeholder that the tool does not know."""
        unknown = unknown_placeholders(self.command_edit.text())
        if unknown:
            self.warning.setText(tr("Unknown placeholder(s): ") + ", ".join(sorted(unknown)))
            self.warning.setVisible(True)
        else:
            self.warning.setVisible(False)

    def tool(self) -> ExternalTool:
        """The tool the dialog describes."""
        name = self.name_edit.text().strip()
        command = self.command_edit.text().strip()
        if not name or (not command and not self._is_diff):
            raise ExternalToolError(
                tr("The diff tool needs a name.") if self._is_diff else tr("A tool needs a name and a command.")
            )
        mode = self.mode_combo.currentData()
        return ExternalTool(
            name=name,
            command=command,
            options=self.options_edit.text().strip(),
            enabled=self.enabled_box.isChecked(),
            terminal=mode == "terminal",
            console=mode == "console",
            is_diff=self._is_diff,
        )


class ToolsPanel(QWidget):
    """The Tools settings page: the diff tool first, then external tools."""

    def __init__(self, parent=None, tools=None, diff_tool=None):
        super().__init__(parent)
        self.setObjectName("tools-panel")
        layout = QVBoxLayout(self)

        caption = QLabel(
            tr(
                "Tools that the context menu offers on a result file. The first row is "
                "the diff tool: it cannot be removed, and an empty command uses "
                "the automatically detected diff tool."
            ),
            self,
        )
        caption.setWordWrap(True)
        layout.addWidget(caption)

        self.table = QTableWidget(0, len(COLUMNS), self)
        self.table.setHorizontalHeaderLabels(list(COLUMNS))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column in range(2, len(COLUMNS)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()
        self.add_button = QPushButton(tr("Add..."), self)
        self.edit_button = QPushButton(tr("Edit..."), self)
        self.remove_button = QPushButton(tr("Remove"), self)
        for button in (self.add_button, self.edit_button, self.remove_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.add_button.clicked.connect(self._add_tool)
        self.edit_button.clicked.connect(self._edit_tool)
        self.remove_button.clicked.connect(self._remove_tools)
        self.table.cellDoubleClicked.connect(lambda _row, _col: self._edit_tool())

        initial_diff = _as_diff_tool(diff_tool) if diff_tool is not None else _DEFAULT_DIFF
        self.set_tools(tools or [], initial_diff)

    # -- table <-> tools ---------------------------------------------------

    def _append_row(self, tool: ExternalTool) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(tool.name))
        self.table.setItem(row, 1, QTableWidgetItem(tool.command))
        self.table.setItem(row, 2, QTableWidgetItem(tool.options))
        for column, checked in ((3, tool.enabled),):
            item = QTableWidgetItem("")
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.table.setItem(row, column, item)
        mode_combo = QComboBox(self.table)
        for label, value in (
            (tr("Detached"), "detached"),
            (tr("Terminal"), "terminal"),
            (tr("Console"), "console"),
        ):
            mode_combo.addItem(label, value)
        index = mode_combo.findData(tool.run_mode)
        if index >= 0:
            mode_combo.setCurrentIndex(index)
        self.table.setCellWidget(row, 4, mode_combo)

    def _read_row(self, row: int) -> ExternalTool:
        def text(column: int) -> str:
            item = self.table.item(row, column)
            return item.text().strip() if item is not None else ""

        mode = None
        mode_widget = self.table.cellWidget(row, 4)
        if isinstance(mode_widget, QComboBox):
            mode = mode_widget.currentData()
        else:
            mode_item = self.table.item(row, 4)
            if mode_item is not None:
                mode = mode_item.data(Qt.ItemDataRole.UserRole)
        if mode not in ("detached", "terminal", "console"):
            mode = "detached"
        return ExternalTool(
            name=text(0),
            command=text(1),
            options=text(2),
            enabled=self._checked(row, 3),
            terminal=mode == "terminal",
            console=mode == "console",
            is_diff=row == 0,
        )

    def _checked(self, row: int, column: int) -> bool:
        item = self.table.item(row, column)
        return bool(item and item.checkState() == Qt.CheckState.Checked)

    def tools(self) -> list[ExternalTool]:
        """The external tools the table describes (without the diff row)."""
        return [self._read_row(row) for row in range(1, self.table.rowCount())]

    def diff_tool(self) -> ExternalTool:
        """The fixed diff tool (row zero of the table)."""
        if self.table.rowCount() == 0:
            return _DEFAULT_DIFF
        return _as_diff_tool(self._read_row(0))

    def set_diff_tool(self, tool: ExternalTool) -> None:
        """Replace the diff row, keeping the external tools."""
        self.set_tools(self.tools(), _as_diff_tool(tool))

    def set_tools(self, tools: list[ExternalTool], diff_tool: ExternalTool | None = None) -> None:
        """Show the given tools under a fixed diff row (row zero)."""
        diff = self.diff_tool() if diff_tool is None else _as_diff_tool(diff_tool)
        self.table.setRowCount(0)
        self._append_row(diff)
        for tool in tools:
            if not tool.is_diff:
                self._append_row(tool)
        self.table.setCurrentCell(0, 0)

    # -- editing ------------------------------------------------------------

    def _selected_row(self) -> int:
        rows = self.table.selectionModel().selectedRows()
        if rows:
            return rows[0].row()
        return self.table.currentRow()

    def _dialog_tool(self, dialog: ExternalToolDialog, is_diff: bool) -> ExternalTool | None:
        """The dialog's tool, warned about like Qt's validTool."""
        try:
            return dialog.tool()
        except ExternalToolError as exc:
            QMessageBox.warning(self, tr("Diff tool") if is_diff else tr("External tool"), str(exc))
            return None

    def _add_tool(self) -> None:
        dialog = ExternalToolDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        tool = self._dialog_tool(dialog, is_diff=False)
        if tool is None:
            return
        self.set_tools([*self.tools(), tool])

    def _edit_tool(self) -> None:
        row = self._selected_row()
        if row < 0 or row >= self.table.rowCount():
            return
        dialog = ExternalToolDialog(self, self._read_row(row))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        tool = self._dialog_tool(dialog, is_diff=row == 0)
        if tool is None:
            return
        if row == 0:
            self.set_tools(self.tools(), tool)
        else:
            tools = self.tools()
            tools[row - 1] = tool
            self.set_tools(tools)

    def _remove_tools(self) -> None:
        rows = sorted(
            {index.row() - 1 for index in self.table.selectionModel().selectedRows()},
            reverse=True,
        )
        tools = self.tools()
        for row in rows:
            if 0 <= row < len(tools):
                del tools[row]
        self.set_tools(tools)
