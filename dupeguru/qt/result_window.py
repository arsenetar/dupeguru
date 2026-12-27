# Created By: Virgil Dupras
# Created On: 2009-04-25
# Copyright 2015 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import shlex
import subprocess
from pathlib import Path

from PyQt6.QtCore import QItemSelectionModel, QRect, Qt, QTimer
from PyQt6.QtGui import QGuiApplication, QKeySequence
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMenuBar,
    QPushButton,
    QStatusBar,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from dupeguru.core.app import AppMode
from dupeguru.core.external_tools import (
    ExternalToolError,
    build_terminal_invocation,
    build_tool_command,
    file_context,
    is_text_file,
    resolve_diff_tool,
)
from dupeguru.core.pe.image import get_supported_extensions
from dupeguru.core.util import compile_filter_pattern
from dupeguru.hscommon.trans import trget
from dupeguru.hscommon.util import get_file_ext
from dupeguru.qt.me.results_model import ResultsModel as ResultsModelMusic
from dupeguru.qt.pe.compare_dialog import CompareDialog
from dupeguru.qt.pe.results_model import ResultsModel as ResultsModelPicture
from dupeguru.qt.prioritize_dialog import PrioritizeDialog
from dupeguru.qt.results_model import ResultsView
from dupeguru.qt.se.results_model import ResultsModel as ResultsModelStandard
from dupeguru.qt.search_edit import SearchEdit
from dupeguru.qt.stats_label import StatsLabel
from dupeguru.qt.tool_console import ToolConsoleDialog
from dupeguru.qt.util import create_actions, ensure_config_dir, horizontal_wrap, move_to_screen_center

tr = trget("ui")

_PICTURE_EXTENSIONS = get_supported_extensions()


class ResultContextMenu(QMenu):
    """Context menu with single-key accelerators for the copy actions."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._key_actions = {}

    def register_key_action(self, action, key):
        self._key_actions[key] = action

    def add_key_action(self, action, key):
        self.addAction(action)
        self.register_key_action(action, key)

    def exec(self, pos, *args, **kwargs):  # noqa: A003 - mirrors QMenu.exec
        # Temporarily expose F/P/D as native right-aligned menu shortcuts
        # while the menu is open, so they render like other shortcut text.
        for key, action in self._key_actions.items():
            action.setShortcut(QKeySequence(int(key)))
        try:
            return super().exec(pos, *args, **kwargs)
        finally:
            for action in self._key_actions.values():
                action.setShortcut(QKeySequence())

    def keyPressEvent(self, event):
        if not event.modifiers() and event.key() in self._key_actions:
            action = self._key_actions[event.key()]
            if action.isEnabled():
                action.trigger()
                self.close()
                event.accept()
                return
        super().keyPressEvent(event)


def _add_tool_actions(menu, result_window):
    # External tools, flattened like qpy-rsync: direct entries (keys
    # 1-9) first, the rest under an "Open with ..." submenu.
    tools = result_window._enabled_tools()
    if not tools or result_window._compare_target() is None:
        return
    menu.addSeparator()
    overflow_menu = None
    for position, tool in enumerate(tools):
        if position < 9:
            target_menu = menu
        else:
            if overflow_menu is None:
                overflow_menu = menu.addMenu(tr("Open with ..."))
            target_menu = overflow_menu
        action = target_menu.addAction(f"{tr('Open with')} {tool.name}")
        if position < 9:
            menu.register_key_action(action, int(Qt.Key.Key_1) + position)
        action.triggered.connect(lambda _checked=False, t=tool: result_window._run_external_tool(t))


class ResultWindow(QMainWindow):
    def __init__(self, parent, app, **kwargs):
        super().__init__(parent, **kwargs)
        self.app = app
        self.specific_actions = set()
        self._search_matches = []
        self._search_match_index = -1
        self._search_regex = None
        self._compare_dialog = None
        self._compare_current_dupe = None
        self._setupUi()
        if app.model.app_mode == AppMode.PICTURE:
            MODEL_CLASS = ResultsModelPicture
        elif app.model.app_mode == AppMode.MUSIC:
            MODEL_CLASS = ResultsModelMusic
        else:
            MODEL_CLASS = ResultsModelStandard
        self.resultsModel = MODEL_CLASS(self.app, self.resultsView)
        self.stats = StatsLabel(app.model.stats_label, self.statusLabel)
        self._update_column_actions_status()

        self.menuColumns.triggered.connect(self.columnToggled)
        self.resultsView.doubleClicked.connect(self.resultsDoubleClicked)
        self.resultsView.returnPressed.connect(self.resultsReturnPressed)
        self.resultsView.spacePressed.connect(self.resultsSpacePressed)
        self.resultsView.contextMenuRequested.connect(self.showContextMenu)
        self.resultsView.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.resultsView.customContextMenuRequested.connect(self.resultsContextMenuRequested)
        self.detailsButton.clicked.connect(self.actionDetails.triggered)
        self.detailsEmbedCheckBox.stateChanged.connect(self.detailsEmbedTriggered)
        self.dupesOnlyCheckBox.stateChanged.connect(self.powerMarkerTriggered)
        self.deltaValuesCheckBox.stateChanged.connect(self.deltaTriggered)
        self.searchEdit.searchChanged.connect(self.searchChanged)
        self.searchEdit.returnPressed.connect(self.nextSearchMatch)
        self.searchNextButton.clicked.connect(self.nextSearchMatch)
        self.searchPrevButton.clicked.connect(self.previousSearchMatch)
        self.resultsModel.modelReset.connect(self.resultsModelReset)
        self.app.willSavePrefs.connect(self.appWillSavePrefs)
        selection_model = self.resultsView.selectionModel()
        if selection_model is not None:
            selection_model.selectionChanged.connect(lambda *_args: self._update_compare_action())
        self._update_compare_action()
        if app.use_tabs:
            # Qt may have lazily created this page's own menu bar during
            # construction; remove it (see showEvent).
            self.setMenuBar(None)

    def _setupActions(self):
        # (name, shortcut, icon, desc, func)
        ACTIONS = [
            ("actionDetails", "Ctrl+I", "", tr("Details"), self.detailsTriggered),
            ("actionCompare", "Ctrl+P", "", tr("Compare in Pop-up"), self.compareTriggered),
            ("actionFocusSearch", "Ctrl+F", "", tr("Search"), self.focusSearch),
            ("actionNextSearchMatch", "Ctrl+G", "", tr("Next Search Match"), self.nextSearchMatch),
            (
                "actionSelectAll",
                "",
                "",
                tr("Select All"),
                self.selectAllTriggered,
            ),
            (
                "actionCopyFilename",
                "",
                "",
                tr("Copy filename"),
                self.copyFilenameTriggered,
            ),
            (
                "actionCopyFullPath",
                "",
                "",
                tr("Copy full path"),
                self.copyFullPathTriggered,
            ),
            (
                "actionCopyParentDir",
                "",
                "",
                tr("Copy parent dir"),
                self.copyParentDirTriggered,
            ),
            ("actionActions", "", "", tr("Actions"), self.actionsTriggered),
            (
                "actionPowerMarker",
                "Ctrl+1",
                "",
                tr("Show Dupes Only"),
                self.powerMarkerTriggered,
            ),
            ("actionDelta", "Ctrl+2", "", tr("Show Delta Values"), self.deltaTriggered),
            (
                "actionDeleteMarked",
                "Ctrl+D",
                "",
                tr("Send Marked to Recycle Bin..."),
                self.deleteTriggered,
            ),
            (
                "actionMoveMarked",
                "Ctrl+M",
                "",
                tr("Move Marked to..."),
                self.moveTriggered,
            ),
            (
                "actionCopyMarked",
                "Ctrl+Shift+M",
                "",
                tr("Copy Marked to..."),
                self.copyTriggered,
            ),
            (
                "actionRemoveMarked",
                "Ctrl+R",
                "",
                tr("Remove Marked from Results"),
                self.removeMarkedTriggered,
            ),
            (
                "actionReprioritize",
                "",
                "",
                tr("Re-Prioritize Results..."),
                self.reprioritizeTriggered,
            ),
            (
                "actionRemoveSelected",
                "Ctrl+Del",
                "",
                tr("Remove Selected from Results"),
                self.removeSelectedTriggered,
            ),
            (
                "actionIgnoreSelected",
                "Ctrl+Shift+Del",
                "",
                tr("Add Selected to Ignore List"),
                self.addToIgnoreListTriggered,
            ),
            (
                "actionMakeSelectedReference",
                "Ctrl+Space",
                "",
                tr("Make Selected into Reference"),
                self.app.model.make_selected_reference,
            ),
            (
                "actionOpenSelected",
                "Ctrl+O",
                "",
                tr("Open Selected with Default Application"),
                self.openTriggered,
            ),
            (
                "actionRevealSelected",
                "Ctrl+Shift+O",
                "",
                tr("Open Containing Folder of Selected"),
                self.revealTriggered,
            ),
            (
                "actionRenameSelected",
                "F2",
                "",
                tr("Rename Selected"),
                self.renameTriggered,
            ),
            ("actionMarkAll", "Ctrl+A", "", tr("Mark All"), self.markAllTriggered),
            (
                "actionMarkNone",
                "Ctrl+Shift+A",
                "",
                tr("Mark None"),
                self.markNoneTriggered,
            ),
            (
                "actionInvertMarking",
                "Ctrl+Alt+A",
                "",
                tr("Invert Marking"),
                self.markInvertTriggered,
            ),
            (
                "actionMarkSelected",
                Qt.Key.Key_Space,
                "",
                tr("Mark Selected"),
                self.markSelectedTriggered,
            ),
            (
                "actionExportToHTML",
                "",
                "",
                tr("Export To HTML"),
                self.app.model.export_to_xhtml,
            ),
            (
                "actionExportToCSV",
                "",
                "",
                tr("Export To CSV"),
                self.app.model.export_to_csv,
            ),
            (
                "actionSaveResults",
                "Ctrl+S",
                "",
                tr("Save Results..."),
                self.saveResultsTriggered,
            ),
            (
                "actionInvokeCustomCommand",
                "Ctrl+Alt+I",
                "",
                tr("Invoke Custom Command"),
                self.app.invokeCustomCommand,
            ),
        ]
        create_actions(ACTIONS, self)
        self.actionDelta.setCheckable(True)
        self.actionPowerMarker.setCheckable(True)

        if self.app.main_window:  # We use tab widgets in this case
            # Keep track of actions which should only be accessible from this class
            for action, _, _, _, _ in ACTIONS:
                self.specific_actions.add(getattr(self, action))

    @staticmethod
    def _menu_add_action(menu, action, before=None):
        """Add ``action`` to ``menu`` without leaving a stale duplicate behind.

        Result windows are recreated for every scan while the tabbed
        window's menus are shared, so a previous window's actions (same
        text, now disabled) would otherwise accumulate in these menus.
        """
        for existing in menu.actions():
            if existing is action:
                return
            if not existing.isSeparator() and existing.text() == action.text():
                menu.removeAction(existing)
        if before is not None and before in menu.actions():
            menu.insertAction(before, action)
        else:
            menu.addAction(action)

    @staticmethod
    def _menu_add_separator(menu):
        actions = menu.actions()
        if actions and not actions[-1].isSeparator():
            menu.addSeparator()

    def _setupMenu(self):
        if not self.app.use_tabs:
            # we are our own QMainWindow, we need our own menu bar
            self.menubar = QMenuBar()  # self.menuBar() works as well here
            self.menubar.setGeometry(QRect(0, 0, 630, 22))
            self.menuFile = QMenu(self.menubar)
            self.menuFile.setTitle(tr("File"))
            self.menuMark = QMenu(self.menubar)
            self.menuMark.setTitle(tr("Mark"))
            self.menuActions = QMenu(self.menubar)
            self.menuActions.setTitle(tr("Actions"))
            self.menuColumns = QMenu(self.menubar)
            self.menuColumns.setTitle(tr("Columns"))
            self.menuView = QMenu(self.menubar)
            self.menuView.setTitle(tr("View"))
            self.menuHelp = QMenu(self.menubar)
            self.menuHelp.setTitle(tr("Help"))
            self.setMenuBar(self.menubar)
            menubar = self.menubar
        else:
            # we are part of a tab widget, we populate its window's menubar instead
            self.menuFile = self.app.main_window.menuFile
            self.menuMark = self.app.main_window.menuMark
            self.menuActions = self.app.main_window.menuActions
            self.menuColumns = self.app.main_window.menuColumns
            self.menuView = self.app.main_window.menuView
            self.menuHelp = self.app.main_window.menuHelp
            menubar = self.app.main_window.menubar

        # Actions/Mark are exclusively owned by the results page in tab
        # mode; clearing them drops the previous window's (disabled) copies.
        self.menuActions.clear()
        self.menuMark.clear()
        self.menuActions.addAction(self.actionDeleteMarked)
        self.menuActions.addAction(self.actionMoveMarked)
        self.menuActions.addAction(self.actionCopyMarked)
        self.menuActions.addAction(self.actionRemoveMarked)
        self.menuActions.addAction(self.actionReprioritize)
        self.menuActions.addSeparator()
        self.menuActions.addAction(self.actionRemoveSelected)
        self.menuActions.addAction(self.actionIgnoreSelected)
        self.menuActions.addAction(self.actionMakeSelectedReference)
        self.menuActions.addSeparator()
        self.menuActions.addAction(self.actionOpenSelected)
        self.menuActions.addAction(self.actionRevealSelected)
        self.menuActions.addAction(self.actionInvokeCustomCommand)
        self.menuActions.addAction(self.actionRenameSelected)
        self.menuMark.addAction(self.actionMarkAll)
        self.menuMark.addAction(self.actionMarkNone)
        self.menuMark.addAction(self.actionInvertMarking)
        self.menuMark.addAction(self.actionMarkSelected)

        self._menu_add_action(self.menuView, self.actionDetails)
        self._menu_add_action(self.menuView, self.actionCompare)
        self._menu_add_action(self.menuView, self.actionFocusSearch)
        self._menu_add_action(self.menuView, self.actionNextSearchMatch)
        self._menu_add_separator(self.menuView)
        self._menu_add_action(self.menuView, self.actionPowerMarker)
        self._menu_add_action(self.menuView, self.actionDelta)
        self._menu_add_separator(self.menuView)
        if not self.app.use_tabs:
            self._menu_add_action(self.menuView, self.app.actionIgnoreList)
        # This also pushes back the options entry to the bottom of the menu
        self._menu_add_separator(self.menuView)
        self._menu_add_action(self.menuView, self.app.actionPreferences)

        self._menu_add_action(self.menuHelp, self.app.actionShowHelp)
        self._menu_add_action(self.menuHelp, self.app.actionOpenDebugLog)
        self._menu_add_action(self.menuHelp, self.app.actionAbout)
        self._menu_add_action(self.menuFile, self.app.actionClearCache)
        # Keep Save Results/exports right before Quit in the File menu and
        # drop any disabled copies left by a previous results window.
        self._menu_add_action(self.menuFile, self.actionSaveResults, before=self.app.actionQuit)
        self._menu_add_action(self.menuFile, self.actionExportToHTML, before=self.app.actionQuit)
        self._menu_add_action(self.menuFile, self.actionExportToCSV, before=self.app.actionQuit)
        if self.app.actionQuit not in self.menuFile.actions():
            self._menu_add_separator(self.menuFile)
            self._menu_add_action(self.menuFile, self.app.actionQuit)

        menubar.addAction(self.menuFile.menuAction())
        menubar.addAction(self.menuMark.menuAction())
        menubar.addAction(self.menuActions.menuAction())
        menubar.addAction(self.menuColumns.menuAction())
        menubar.addAction(self.menuView.menuAction())
        menubar.addAction(self.menuHelp.menuAction())
        if self.app.use_tabs:
            # This page is an embedded QMainWindow in the tabbed window: it
            # must not own a (empty) menu bar of its own, or desktop menu
            # integration can present this page's empty menu bar instead of
            # the tabbed window's when the Results tab is shown.
            self.setMenuBar(None)

        # Columns menu
        menu = self.menuColumns
        # Avoid adding duplicate actions in tab widget menu in case we recreated
        # the Result Window instance.
        if menu.actions():
            menu.clear()
        self._column_actions = []
        for index, (display, visible) in enumerate(self.app.model.result_table._columns.menu_items()):
            action = menu.addAction(display)
            action.setCheckable(True)
            action.setChecked(visible)
            action.item_index = index
            self._column_actions.append(action)
        menu.addSeparator()
        action = menu.addAction(tr("Reset to Defaults"))
        action.item_index = -1

        # Action menu
        action_menu = QMenu(tr("Actions"), self)
        action_menu.addAction(self.actionDeleteMarked)
        action_menu.addAction(self.actionMoveMarked)
        action_menu.addAction(self.actionCopyMarked)
        action_menu.addAction(self.actionRemoveMarked)
        action_menu.addSeparator()
        action_menu.addAction(self.actionRemoveSelected)
        action_menu.addAction(self.actionIgnoreSelected)
        action_menu.addAction(self.actionMakeSelectedReference)
        action_menu.addSeparator()
        action_menu.addAction(self.actionOpenSelected)
        action_menu.addAction(self.actionRevealSelected)
        action_menu.addAction(self.actionInvokeCustomCommand)
        action_menu.addAction(self.actionRenameSelected)
        self.actionActions.setMenu(action_menu)
        self.actionsButton.setMenu(self.actionActions.menu())

    def _setupUi(self):
        self.setWindowTitle(tr("{} Results").format(self.app.NAME))
        self.resize(630, 514)
        self.centralwidget = QWidget(self)
        self.verticalLayout = QVBoxLayout(self.centralwidget)
        self.verticalLayout.setContentsMargins(0, 0, 0, 0)
        self.verticalLayout.setSpacing(0)
        self.actionsButton = QPushButton(tr("Actions"))
        self.detailsButton = QPushButton(tr("Details"))
        self.saveResultsButton = QToolButton(self)
        self.saveResultsButton.setText(tr("Save Results..."))
        self.saveResultsButton.setToolTip("Ctrl+S")
        self.detailsEmbedCheckBox = QCheckBox(tr("Embed Details"))
        self.detailsEmbedCheckBox.setChecked(self.app.prefs.details_dialog_embedded)
        self.detailsEmbedCheckBox.setToolTip(
            tr("Open the Details panel docked inside the results window instead of as a separate window.")
        )
        self.dupesOnlyCheckBox = QCheckBox(tr("Dupes Only"))
        self.deltaValuesCheckBox = QCheckBox(tr("Delta Values"))
        self.searchEdit = SearchEdit(immediate=True)
        self.searchEdit.setMaximumWidth(300)
        self.searchSummaryLabel = QLabel("", self)
        self.searchSummaryLabel.setMinimumWidth(95)
        self.searchNextButton = QToolButton(self)
        self.searchNextButton.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowDown))
        self.searchNextButton.setToolTip(tr("Next match (Ctrl+G)"))
        self.searchNextButton.setAutoRaise(True)
        self.searchPrevButton = QToolButton(self)
        self.searchPrevButton.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowUp))
        self.searchPrevButton.setToolTip(tr("Previous match"))
        self.searchPrevButton.setAutoRaise(True)
        self.horizontalLayout = horizontal_wrap(
            [
                self.actionsButton,
                self.detailsButton,
                self.saveResultsButton,
                self.detailsEmbedCheckBox,
                self.dupesOnlyCheckBox,
                self.deltaValuesCheckBox,
                None,
                self.searchEdit,
                self.searchSummaryLabel,
                self.searchNextButton,
                self.searchPrevButton,
                8,
            ]
        )
        self.horizontalLayout.setSpacing(8)
        self.verticalLayout.addLayout(self.horizontalLayout)
        self.resultsView = ResultsView(self.centralwidget)
        self.resultsView.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.resultsView.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.resultsView.setSortingEnabled(True)
        self.resultsView.setWordWrap(False)
        self.resultsView.verticalHeader().setVisible(False)
        h = self.resultsView.horizontalHeader()
        h.setHighlightSections(False)
        h.setSectionsMovable(True)
        h.setStretchLastSection(False)
        h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
        self.verticalLayout.addWidget(self.resultsView)
        self.setCentralWidget(self.centralwidget)
        self._setupActions()
        # The toolbar button mirrors the File-menu action (including its
        # enabled state and Ctrl+S shortcut) so saving results is visible
        # even when the shared tab menus are hosting another page's actions.
        self.saveResultsButton.setDefaultAction(self.actionSaveResults)
        self._setupMenu()
        self.statusbar = QStatusBar(self)
        self.statusbar.setSizeGripEnabled(True)
        self.setStatusBar(self.statusbar)
        self.statusLabel = QLabel(self)
        self.statusbar.addPermanentWidget(self.statusLabel, 1)

        if self.app.prefs.resultWindowIsMaximized:
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        else:
            if self.app.prefs.resultWindowRect is not None:
                self.setGeometry(self.app.prefs.resultWindowRect)
                # if not on any screen move to center of default screen
                # moves to center of closest screen if partially off screen
                frame = self.frameGeometry()
                screen = QGuiApplication.screenAt(frame.center())
                if screen is None:
                    move_to_screen_center(self)
                elif not screen.availableGeometry().contains(frame):
                    frame.moveCenter(screen.availableGeometry().center())
                    self.move(frame.topLeft())
            else:
                move_to_screen_center(self)

    # --- Private
    def _update_column_actions_status(self):
        # Update menu checked state
        menu_items = self.app.model.result_table._columns.menu_items()
        for action, (_display, visible) in zip(self._column_actions, menu_items, strict=False):
            action.setChecked(visible)

    # --- Actions
    def actionsTriggered(self):
        self.actionsButton.showMenu()

    def addToIgnoreListTriggered(self):
        self.app.model.add_selected_to_ignore_list()

    def copyTriggered(self):
        self.app.model.copy_or_move_marked(True)

    def deleteTriggered(self):
        self.app.model.delete_marked()

    def deltaTriggered(self, state=None):
        # The sender can be either the action or the checkbox, but both have a isChecked() method.
        self.resultsModel.delta_values = self.sender().isChecked()
        self.actionDelta.setChecked(self.resultsModel.delta_values)
        self.deltaValuesCheckBox.setChecked(self.resultsModel.delta_values)

    def detailsTriggered(self):
        self.app.show_details()

    def detailsEmbedTriggered(self, state=None):
        embedded = self.detailsEmbedCheckBox.isChecked()
        self.app.prefs.details_dialog_embedded = embedded
        if self.app.details_dialog is not None:
            self.app.details_dialog.set_embedded(embedded)

    def markAllTriggered(self):
        # Ctrl+A/Mark All toggles: pressing it again when everything
        # markable is already marked unmarks all (like Mark None).
        results = self.app.model.results
        total_markable = sum(1 for row in self.app.model.result_table if row.markable)
        if total_markable and results.mark_count >= total_markable:
            self.app.model.mark_none()
        else:
            self.app.model.mark_all()

    def markInvertTriggered(self):
        self.app.model.mark_invert()

    def markNoneTriggered(self):
        self.app.model.mark_none()

    def _view_selected_dupes(self):
        """Dupes for the rows currently selected in the view (may be empty)."""
        selection_model = self.resultsView.selectionModel()
        if selection_model is None:
            return []
        dupes = []
        for index in selection_model.selectedRows():
            if index.isValid() and 0 <= index.row() < len(self.app.model.result_table):
                dupes.append(self.app.model.result_table[index.row()]._dupe)
        return dupes

    @staticmethod
    def _is_picture_file(file_obj):
        if file_obj is None:
            return False
        name = getattr(file_obj, "name", None) or str(getattr(file_obj, "path", ""))
        return get_file_ext(str(name)) in _PICTURE_EXTENSIONS

    def _compare_target(self):
        """(dupe, group) the compare pop-up would show, or None."""
        selected = self._view_selected_dupes() or self.app.model.selected_dupes
        if not selected:
            return None
        dupe = selected[0]
        group = self.app.model.results.get_group_of_duplicate(dupe)
        if group is None:
            return None
        if dupe is group.ref:
            regular_dupes = [candidate for candidate in group if candidate is not group.ref]
            if self.app.model.app_mode != AppMode.PICTURE:
                picture_dupes = [candidate for candidate in regular_dupes if self._is_picture_file(candidate)]
                if picture_dupes:
                    regular_dupes = picture_dupes
            if regular_dupes:
                dupe = regular_dupes[0]
        return dupe, group

    def _can_compare_popup(self):
        if self.app.model.app_mode == AppMode.PICTURE:
            return bool(self._view_selected_dupes() or self.app.model.selected_dupes)
        target = self._compare_target()
        if target is None:
            return False
        dupe, group = target
        return self._is_picture_file(group.ref) and self._is_picture_file(dupe)

    def _update_compare_action(self):
        if hasattr(self, "actionCompare"):
            self.actionCompare.setEnabled(self._can_compare_popup())

    def _enabled_tools(self):
        # The diff tool comes first (like qpy-rsync), then external tools.
        tools = []
        diff_tool = getattr(self.app, "diff_tool", None)
        if diff_tool is not None and diff_tool.enabled:
            tools.append(diff_tool)
        tools.extend(tool for tool in getattr(self.app, "external_tools", []) if tool.enabled)
        return tools

    def _diff_tool_argv(self, tool, context):
        executable = resolve_diff_tool()
        if executable is None:
            self.app.show_message(
                tr(
                    "No supported diff tool was found. Install meld, kdiff3, kompare, "
                    "or vimdiff, or configure Git's diff.guitool."
                )
            )
            return None
        try:
            extra_options = shlex.split(tool.options)
        except ValueError as exc:
            self.app.show_message(str(exc))
            return None
        return [executable, *extra_options, context.picked_full_path, context.other_full_path]

    def _tool_argv(self, tool, context):
        if tool.is_diff and not tool.command.strip():
            return self._diff_tool_argv(tool, context)
        try:
            return build_tool_command(tool, context)
        except ExternalToolError as exc:
            self.app.show_message(str(exc))
            return None

    def _launch_tool(self, tool, argv, working_directory):
        if tool.console:
            dialog = ToolConsoleDialog(self, tool.name, argv, working_directory or None)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.show()
            return
        if tool.terminal:
            terminal = build_terminal_invocation(argv)
            if terminal is None:
                self.app.show_message(
                    tr(
                        "No terminal emulator found. Install x-terminal-emulator, "
                        "konsole, xfce4-terminal, gnome-terminal or xterm."
                    )
                )
                return
            try:
                subprocess.Popen(terminal, cwd=working_directory or None, start_new_session=True)
            except OSError as exc:
                self.app.show_message(tr("Could not start terminal: {}").format(exc))
            return
        try:
            subprocess.Popen(argv, cwd=working_directory or None, start_new_session=True)
        except OSError as exc:
            self.app.show_message(tr("Could not start {}: {}").format(tool.name, exc))

    def _run_external_tool(self, tool):
        """Run one configured external tool on the selected file pair."""
        target = self._compare_target()
        if target is None:
            return
        dupe, group = target
        context = file_context(
            dupe.path,
            group.ref.path,
            tool_name=tool.name,
            options=tool.options,
        )
        argv = self._tool_argv(tool, context)
        if argv is None:
            return
        working_directory = context.picked_directory
        if working_directory and not Path(working_directory).is_dir():
            working_directory = ""
        self._launch_tool(tool, argv, working_directory)

    def selectAllTriggered(self):
        self.resultsView.selectAll()

    def markSelectedTriggered(self):
        self.app.model.toggle_selected_mark_state(self._view_selected_dupes() or None)

    def moveTriggered(self):
        self.app.model.copy_or_move_marked(False)

    def openTriggered(self):
        self.app.model.open_selected()

    def powerMarkerTriggered(self, state=None):
        # see deltaTriggered
        self.resultsModel.power_marker = self.sender().isChecked()
        self.actionPowerMarker.setChecked(self.resultsModel.power_marker)
        self.dupesOnlyCheckBox.setChecked(self.resultsModel.power_marker)

    def preferencesTriggered(self):
        self.app.show_preferences()

    def removeMarkedTriggered(self):
        self.app.model.remove_marked()

    def removeSelectedTriggered(self):
        self.app.model.remove_selected()

    def renameTriggered(self):
        index = self.resultsView.selectionModel().currentIndex()
        # Our index is the current row, with column set to 0. Our filename column is 1 and that's
        # what we want.
        index = index.sibling(index.row(), 1)
        self.resultsView.edit(index)

    def reprioritizeTriggered(self):
        dlg = PrioritizeDialog(self, self.app)
        result = dlg.exec()
        if result == QDialog.DialogCode.Accepted:
            dlg.model.perform_reprioritization()

    def revealTriggered(self):
        self.app.model.reveal_selected()

    def compareTriggered(self):
        if not self._can_compare_popup():
            return
        target = self._compare_target()
        if target is None:
            return
        dupe, group = target
        if self._compare_dialog is not None and self._compare_dialog.isVisible():
            self._compare_dialog.raise_()
            self._compare_dialog.activateWindow()
            return
        dialog = CompareDialog(self, self.app, navigation_callback=self._compareNavigate)
        self._compare_current_dupe = dupe
        dialog.setWindowTitle(tr("Compare - {}").format(dupe.name))
        dialog.set_pictures(group.ref, None if dupe is group.ref else dupe, group)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.finished.connect(self._compareDialogClosed)
        self._compare_dialog = dialog
        dialog.showFullScreen()

    def _is_compare_picture_row(self, dupe):
        """Whether ``dupe`` can be shown in the Compare pop-up.

        Both the selected file and its group reference must be picture
        files, so navigation never lands on text/binary groups even in
        Standard or Music results.
        """
        if not self._is_picture_file(dupe):
            return False
        group = self.app.model.results.get_group_of_duplicate(dupe)
        return group is not None and self._is_picture_file(group.ref)

    def _compare_rows(self):
        rows = [(row._dupe, row.isref) for row in self.app.model.result_table]
        if rows:
            return [(dupe, is_ref) for dupe, is_ref in rows if self._is_compare_picture_row(dupe)]
        if self.resultsModel.power_marker:
            return [(dupe, False) for dupe in self.app.model.results.dupes if self._is_compare_picture_row(dupe)]
        rows = []
        for group in self.app.model.results.groups:
            rows.append((group.ref, True))
            rows.extend((dupe, False) for dupe in group.dupes)
        return [(dupe, is_ref) for dupe, is_ref in rows if self._is_compare_picture_row(dupe)]

    def _compare_candidates(self, action, rows, current_index):
        if action.startswith("next"):
            start = current_index if current_index >= 0 else -1
            return [dupe for dupe, is_ref in rows[start + 1 :] if not is_ref]
        start = current_index if current_index >= 0 else len(rows)
        return [dupe for dupe, is_ref in reversed(rows[:start]) if not is_ref]

    def _compare_target_for_action(self, action, rows, current_index):
        if action == "home":
            return next((dupe for dupe, is_ref in rows if not is_ref), None)
        if action == "end":
            return next((dupe for dupe, is_ref in reversed(rows) if not is_ref), None)
        if action not in ("next", "next_page", "previous", "previous_page"):
            return None
        step = 10 if action.endswith("_page") else 1
        candidates = self._compare_candidates(action, rows, current_index)
        if not candidates:
            return None
        return candidates[min(step, len(candidates)) - 1]

    def _compareNavigate(self, action):
        if self._compare_dialog is None or not self._compare_dialog.isVisible():
            return False
        rows = self._compare_rows()
        if not rows:
            return False
        current = self._compare_current_dupe
        if current is None and self.app.model.selected_dupes:
            current = self.app.model.selected_dupes[0]
        current_index = next((i for i, (dupe, _) in enumerate(rows) if dupe is current), -1)
        target = self._compare_target_for_action(action, rows, current_index)
        if target is None or target is current:
            return False

        group = self.app.model.results.get_group_of_duplicate(target)
        if group is None:
            return False
        self._compare_current_dupe = target
        self.app.model._select_dupes([target])
        self._compare_dialog.setWindowTitle(tr("Compare - {}").format(target.name))
        self._compare_dialog.set_pictures(group.ref, None if target is group.ref else target, group)
        return True

    def _select_dupe_row(self, dupe):
        for row_index, row in enumerate(self.app.model.result_table):
            if row._dupe is dupe:
                index = self.resultsModel.index(row_index, 0)
                if index.isValid():
                    flags = QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows
                    self.resultsView.selectionModel().setCurrentIndex(index, flags)
                    self.resultsView.scrollTo(index, QAbstractItemView.ScrollHint.EnsureVisible)
                return row_index
        return -1

    def _compareDialogClosed(self, result=None):
        self._compare_dialog = None
        dupe = self._compare_current_dupe
        self._compare_current_dupe = None
        if dupe is not None:
            self._select_dupe_row(dupe)

    def focusSearch(self):
        self.searchEdit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.searchEdit.selectAll()

    def nextSearchMatch(self):
        if not self._search_matches:
            return
        self._search_match_index = (self._search_match_index + 1) % len(self._search_matches)
        self._select_search_row(self._search_matches[self._search_match_index])
        self._update_search_summary()

    def previousSearchMatch(self):
        if not self._search_matches:
            return
        self._search_match_index = (self._search_match_index - 1) % len(self._search_matches)
        self._select_search_row(self._search_matches[self._search_match_index])
        self._update_search_summary()

    def _select_search_row(self, row, scroll=True):
        index = self.resultsModel.index(row, 0)
        if not index.isValid():
            return
        flags = QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows
        self.resultsView.selectionModel().setCurrentIndex(index, flags)
        if scroll:
            self.resultsView.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _update_search_summary(self):
        total = len(self._search_matches)
        query = self.searchEdit.text()
        if not query:
            self.searchSummaryLabel.setText("")
            self.searchNextButton.setEnabled(False)
            self.searchPrevButton.setEnabled(False)
            return
        if not total:
            self.searchSummaryLabel.setText("0")
            self.searchNextButton.setEnabled(False)
            self.searchPrevButton.setEnabled(False)
            return
        self._search_match_index = max(0, min(self._search_match_index, total - 1))
        self.searchSummaryLabel.setText(f"{self._search_match_index + 1}/{total}")
        self.searchNextButton.setEnabled(True)
        self.searchPrevButton.setEnabled(True)

    def _update_search_results(self, select_first=True):
        escape_regexp = self.app.model.options.get("escape_filter_regexp", True)
        self._search_regex = compile_filter_pattern(self.searchEdit.text(), escape_regexp)
        matches = self.resultsModel.find_matching_rows(self._search_regex)
        self.resultsModel.set_search_matches(matches, self._search_regex)
        self._search_matches = matches
        if select_first:
            self._search_match_index = 0 if matches else -1
            if matches:
                self._select_search_row(matches[0])
        elif not (0 <= self._search_match_index < len(matches)):
            self._search_match_index = 0 if matches else -1
        self._update_search_summary()

    def resultsModelReset(self):
        if self.searchEdit.text():
            self._update_search_results(select_first=False)
        else:
            self._search_matches = []
            self._search_match_index = -1
            self.resultsModel.set_search_matches([], None)
            self._update_search_summary()

    def _copy_selected_values(self, getter):
        values = [getter(dupe) for dupe in self.app.model.selected_dupes]
        if values:
            QApplication.clipboard().setText("\n".join(values))

    def copyFilenameTriggered(self):
        self._copy_selected_values(lambda dupe: dupe.path.name)

    def copyFullPathTriggered(self):
        self._copy_selected_values(lambda dupe: str(dupe.path))

    def copyParentDirTriggered(self):
        self._copy_selected_values(lambda dupe: str(dupe.path.parent))

    def saveResultsTriggered(self):
        title = tr("Select a file to save your results to")
        files = tr("dupeGuru Results (*.dupeguru)")
        destination, _ = QFileDialog.getSaveFileName(self, title, ensure_config_dir(), files)
        if destination:
            if not destination.endswith(".dupeguru"):
                destination = f"{destination}.dupeguru"
            self.app.model.save_as(destination)
            self.app.recentResults.insertItem(destination)

    # --- Events
    def apply_checkering(self):
        if hasattr(self, "resultsModel"):
            self.resultsModel.apply_checkering()

    def appWillSavePrefs(self):
        prefs = self.app.prefs
        prefs.resultWindowIsMaximized = self.isMaximized()
        prefs.resultWindowRect = self.geometry()

    def columnToggled(self, action):
        index = action.item_index
        if index == -1:
            self.app.model.result_table._columns.reset_to_defaults()
            self._update_column_actions_status()
            if hasattr(self, "resultsModel"):
                self.resultsModel.apply_default_column_widths(force=True)
        else:
            visible = self.app.model.result_table._columns.toggle_menu_item(index)
            action.setChecked(visible)

    def showContextMenu(self, global_pos):
        menu = ResultContextMenu(self)
        if self._can_compare_popup():
            menu.addAction(self.actionCompare)
        menu.addAction(self.actionOpenSelected)
        menu.addAction(self.actionRevealSelected)
        _add_tool_actions(menu, self)
        menu.addSeparator()
        menu.add_key_action(self.actionSelectAll, Qt.Key.Key_A)
        menu.add_key_action(self.actionMarkSelected, Qt.Key.Key_Space)
        menu.add_key_action(self.actionCopyFilename, Qt.Key.Key_F)
        menu.add_key_action(self.actionCopyFullPath, Qt.Key.Key_P)
        menu.add_key_action(self.actionCopyParentDir, Qt.Key.Key_D)
        menu.addSeparator()
        for action in self.actionActions.menu().actions():
            if action in (self.actionOpenSelected, self.actionRevealSelected):
                continue
            menu.addAction(action)
        menu.exec(global_pos)

    def resultsContextMenuRequested(self, local_pos):
        self.showContextMenu(self.resultsView.viewport().mapToGlobal(local_pos))

    def contextMenuEvent(self, event):
        self.showContextMenu(event.globalPos())

    def resultsDoubleClicked(self, model_index=None):
        self.resultsActivated()

    def resultsReturnPressed(self):
        self.resultsActivated()

    def resultsActivated(self):
        if self._can_compare_popup():
            self.compareTriggered()
            return
        # Double-clicking (or Enter on) a text file runs the first enabled
        # external tool, when one is configured; pictures use the compare
        # pop-up above and everything else opens with the default app.
        tools = self._enabled_tools()
        target = self._compare_target()
        if tools and target is not None:
            dupe, _group = target
            if not self._is_picture_file(dupe) and is_text_file(dupe.path):
                self._run_external_tool(tools[0])
                return
        self.app.model.open_selected()

    def resultsSpacePressed(self):
        # Toggle based on the view's actual row selection rather than the
        # model's cached selection, so select-all + Space reliably marks
        # and, when pressed again, unmarks the selected rows.
        self.app.model.toggle_selected_mark_state(self._view_selected_dupes() or None)

    def searchChanged(self):
        self._update_search_results(select_first=True)

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, "resultsModel"):
            self.resultsModel.apply_default_column_widths()
        if self.app.use_tabs:
            # Qt (with some platform themes, e.g. KDE) lazily creates an
            # empty menu bar for a shown QMainWindow. As an embedded tab
            # page this one must not exist: desktop global-menu integration
            # exports the visible empty menu bar instead of the tabbed
            # window's menus, making the desktop menus disappear.
            self.setMenuBar(None)
            # The empty menu bar above was created/shown during super()
            # and may have been registered by desktop integration in the
            # meantime. Re-show the host menu bar on the next tick, after
            # the tab switch completes, so the host registration wins.
            main_window = getattr(self.app, "main_window", None)
            ensure_menu_bar = getattr(main_window, "_ensureMenuBar", None) if main_window is not None else None
            if callable(ensure_menu_bar):
                QTimer.singleShot(0, ensure_menu_bar)

    def closeEvent(self, event):
        if self._compare_dialog is not None:
            self._compare_dialog.close()
        # this saves the location of the results window when it is closed
        self.appWillSavePrefs()
