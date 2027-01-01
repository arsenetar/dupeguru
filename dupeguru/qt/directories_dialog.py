# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListView,
    QMainWindow,
    QMenu,
    QMenuBar,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from dupeguru.core.app import AppMode
from dupeguru.hscommon.trans import trget
from dupeguru.qt import platform
from dupeguru.qt.directories_model import STATES, DirectoriesDelegate, DirectoriesModel
from dupeguru.qt.radio_box import RadioBox
from dupeguru.qt.recent import Recent
from dupeguru.qt.util import create_actions, ensure_config_dir, move_to_screen_center

tr = trget("ui")


class DirectoriesDialog(QMainWindow):
    def __init__(self, app, **kwargs):
        super().__init__(None, **kwargs)
        self.app = app
        self.specific_actions = set()
        self.lastAddedFolder = platform.INITIAL_FOLDER_IN_DIALOGS
        self.recentFolders = Recent(self.app, "recentFolders")
        self._setupUi()
        self._updateScanTypeList()
        self.directoriesModel = DirectoriesModel(self.app.model.directory_tree, view=self.treeView)
        self.directoriesDelegate = DirectoriesDelegate()
        self.treeView.setItemDelegate(self.directoriesDelegate)
        self._setupColumns()
        self.app.recentResults.addMenu(self.menuLoadRecent)
        self.app.recentResults.addMenu(self.menuRecentResults)
        self.app.recentDirectories.addMenu(self.menuLoadRecentDirectories)
        self.app.recentDirectories.addMenu(self.menuRecentDirectories)
        self.recentFolders.addMenu(self.menuRecentFolders)
        self._updateAddButton()
        self._updateRemoveButton()
        self._updateLoadResultsButton()
        self._updateLoadDirectoriesButton()
        self._updateActionsState()
        self._setupBindings()
        if self.app.use_tabs:
            self.setMenuBar(None)  # see showEvent

    def _setupBindings(self):
        self.appModeRadioBox.itemSelected.connect(self.appModeButtonSelected)
        self.optionsButton.clicked.connect(self.app.actionPreferences.trigger)
        self.appMenuButton.clicked.connect(self.showAppMenu)
        self.scanButton.clicked.connect(self.scanButtonClicked)
        self.loadResultsButton.clicked.connect(self.actionLoadResults.trigger)
        self.loadDirectoriesButton.clicked.connect(self.actionLoadDirectories.trigger)
        self.saveDirectoriesButton.clicked.connect(self.actionSaveDirectories.trigger)
        self.addFolderButton.clicked.connect(self.actionAddFolder.trigger)
        self.removeFolderButton.clicked.connect(self.removeFolderButtonClicked)
        self.treeView.clicked.connect(self.treeViewClicked)
        self.treeView.selectionModel().selectionChanged.connect(self.selectionChanged)
        self.app.recentResults.itemsChanged.connect(self._updateLoadResultsButton)
        self.app.recentDirectories.itemsChanged.connect(self._updateLoadDirectoriesButton)
        self.recentFolders.itemsChanged.connect(self._updateAddButton)
        self.recentFolders.mustOpenItem.connect(self.app.model.add_directory)
        self.directoriesModel.foldersAdded.connect(self.directoriesModelAddedFolders)
        self.app.willSavePrefs.connect(self.appWillSavePrefs)

    def _setupActions(self):
        # (name, shortcut, icon, desc, func)
        ACTIONS = [
            (
                "actionLoadResults",
                "Ctrl+L",
                "",
                tr("Load Results..."),
                self.loadResultsTriggered,
            ),
            (
                "actionShowResultsWindow",
                "",
                "",
                tr("Scan Results"),
                self.app.showResultsWindow,
            ),
            ("actionAddFolder", "", "", tr("Add Folder..."), self.addFolderTriggered),
            ("actionLoadDirectories", "", "", tr("Load Directories..."), self.loadDirectoriesTriggered),
            ("actionSaveDirectories", "", "", tr("Save Directories..."), self.saveDirectoriesTriggered),
        ]
        create_actions(ACTIONS, self)
        if self.app.use_tabs:
            # Keep track of actions which should only be accessible from this window
            self.specific_actions.add(self.actionLoadDirectories)
            self.specific_actions.add(self.actionSaveDirectories)

    def _setupMenu(self):
        if not self.app.use_tabs:
            # we are our own QMainWindow, we need our own menu bar
            self.menubar = QMenuBar(self)
            self.menubar.setGeometry(QRect(0, 0, 42, 22))
            self.menuFile = QMenu(self.menubar)
            self.menuFile.setTitle(tr("File"))
            self.menuView = QMenu(self.menubar)
            self.menuView.setTitle(tr("View"))
            self.menuHelp = QMenu(self.menubar)
            self.menuHelp.setTitle(tr("Help"))
            self.setMenuBar(self.menubar)
            menubar = self.menubar
        else:
            # we are part of a tab widget, we populate its window's menubar instead
            self.menuFile = self.app.main_window.menuFile
            self.menuView = self.app.main_window.menuView
            self.menuHelp = self.app.main_window.menuHelp
            menubar = self.app.main_window.menubar

        self.menuLoadRecent = QMenu(self.menuFile)
        self.menuLoadRecent.setTitle(tr("Load Recent Results"))
        self.menuLoadRecentDirectories = QMenu(self.menuFile)
        self.menuLoadRecentDirectories.setTitle(tr("Load Recent Directories"))

        self.menuFile.addAction(self.actionLoadResults)
        self.menuFile.addAction(self.menuLoadRecent.menuAction())
        self.menuFile.addSeparator()
        self.menuFile.addAction(self.app.actionClearCache)
        self.menuFile.addSeparator()
        self.menuFile.addAction(self.actionLoadDirectories)
        self.menuFile.addAction(self.menuLoadRecentDirectories.menuAction())
        self.menuFile.addAction(self.actionSaveDirectories)
        self.menuFile.addSeparator()
        self.menuFile.addAction(self.app.actionQuit)

        self.menuView.addAction(self.app.actionDirectoriesWindow)
        self.menuView.addAction(self.actionShowResultsWindow)
        self.menuView.addAction(self.app.actionIgnoreList)
        self.menuView.addAction(self.app.actionExcludeList)
        self.menuView.addSeparator()
        self.menuView.addAction(self.app.actionPreferences)

        self.menuHelp.addAction(self.app.actionShowHelp)
        self.menuHelp.addAction(self.app.actionOpenDebugLog)
        self.menuHelp.addAction(self.app.actionAbout)

        menubar.addAction(self.menuFile.menuAction())
        menubar.addAction(self.menuView.menuAction())
        menubar.addAction(self.menuHelp.menuAction())
        if self.app.use_tabs:
            # Embedded tab page: never own an (empty) menu bar that desktop
            # menu integration could present instead of the tabbed window's.
            self.setMenuBar(None)

        # Recent folders menu
        self.menuRecentFolders = QMenu()
        self.menuRecentFolders.addAction(self.actionAddFolder)
        self.menuRecentFolders.addSeparator()

        # Recent results menu
        self.menuRecentResults = QMenu()
        self.menuRecentResults.addAction(self.actionLoadResults)
        self.menuRecentResults.addSeparator()

        # Recent directories menu (button dropdown)
        self.menuRecentDirectories = QMenu()
        self.menuRecentDirectories.addAction(self.actionLoadDirectories)
        self.menuRecentDirectories.addSeparator()

    def _setupUi(self):
        self.setWindowTitle(self.app.NAME)
        self.resize(420, 338)
        self.centralwidget = QWidget(self)
        self.verticalLayout = QVBoxLayout(self.centralwidget)
        self.verticalLayout.setContentsMargins(4, 0, 4, 0)
        # Match the Results tab's 8px spacing between toolbar elements.
        self.verticalLayout.setSpacing(8)
        self.modeLayout = QHBoxLayout()
        self.modeLayout.setSpacing(8)
        label = QLabel(tr("Application Mode:"), self)
        label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.modeLayout.addWidget(label)
        self.appModeRadioBox = RadioBox(self, items=[tr("Standard"), tr("Music"), tr("Picture")], spread=False)
        self.modeLayout.addWidget(self.appModeRadioBox)
        self.modeLayout.addStretch(1)
        self.appMenuButton = QPushButton(self.centralwidget)
        self.appMenuButton.setText("☰")
        self.appMenuButton.setToolTip(tr("App Menu"))
        self.appMenuButton.setAccessibleName(tr("App Menu"))
        self.appMenuButton.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.appMenuButton.setFixedWidth(36)
        self.modeLayout.addWidget(self.appMenuButton)
        self.verticalLayout.addLayout(self.modeLayout)
        self.scanTypeLayout = QHBoxLayout()
        self.scanTypeLayout.setSpacing(8)
        self.scanTypeLayout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        label = QLabel(tr("Scan Type:"), self)
        label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.scanTypeLayout.addWidget(label)
        self.scanTypeComboBox = QComboBox(self)
        self.scanTypeComboBox.setSizePolicy(QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed))
        self.scanTypeComboBox.setMaximumWidth(400)
        self.scanTypeLayout.addWidget(self.scanTypeComboBox)
        self.optionsButton = QPushButton(tr("Options"), self.centralwidget)
        self.optionsButton.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.scanTypeLayout.addWidget(self.optionsButton)
        self.verticalLayout.addLayout(self.scanTypeLayout)
        self.verticalLayout.addSpacing(8)
        self.promptLabel = QLabel(tr("Configure directories below and press Scan"), self.centralwidget)
        self.verticalLayout.addWidget(self.promptLabel)
        self.treeView = QTreeView(self.centralwidget)
        self.treeView.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.treeView.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.treeView.setAcceptDrops(True)
        triggers = QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
        self.treeView.setEditTriggers(triggers)
        self.treeView.setDragDropOverwriteMode(True)
        self.treeView.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.treeView.setUniformRowHeights(True)
        self.treeView.setAlternatingRowColors(True)
        self.verticalLayout.addWidget(self.treeView)
        self.horizontalLayout = QHBoxLayout()
        self.horizontalLayout.setSpacing(8)
        self.directoriesLabel = QLabel(tr("Directories:"), self.centralwidget)
        self.horizontalLayout.addWidget(self.directoriesLabel)
        self.removeFolderButton = QPushButton(tr("Remove Directory"), self.centralwidget)
        self.removeFolderButton.setShortcut("Del")
        self.horizontalLayout.addWidget(self.removeFolderButton)
        self.addFolderButton = QPushButton(tr("Add Directory"), self.centralwidget)
        self.horizontalLayout.addWidget(self.addFolderButton)
        self.loadDirectoriesButton = QPushButton(tr("Load Directories"), self.centralwidget)
        self.horizontalLayout.addWidget(self.loadDirectoriesButton)
        self.saveDirectoriesButton = QPushButton(tr("Save Directories"), self.centralwidget)
        self.horizontalLayout.addWidget(self.saveDirectoriesButton)
        spacer_item = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.horizontalLayout.addItem(spacer_item)
        self.loadResultsButton = QPushButton(self.centralwidget)
        self.loadResultsButton.setText(tr("Load Results"))
        self.horizontalLayout.addWidget(self.loadResultsButton)
        self.scanButton = QPushButton(self.centralwidget)
        self.scanButton.setText(tr("Scan"))
        self.scanButton.setDefault(True)
        self.horizontalLayout.addWidget(self.scanButton)
        self.verticalLayout.addLayout(self.horizontalLayout)
        self.setCentralWidget(self.centralwidget)

        self._setupActions()
        self._setupMenu()

        if self.app.prefs.directoriesWindowRect is not None:
            self.setGeometry(self.app.prefs.directoriesWindowRect)
        else:
            move_to_screen_center(self)

    def _setupColumns(self):
        header = self.treeView.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        state_width = max(120, self.treeView.fontMetrics().horizontalAdvance(max(STATES, key=len)) + 56)
        header.resizeSection(1, state_width)

    def treeViewClicked(self, index):
        if index.isValid() and index.column() == 1:
            self.treeView.edit(index)

    def sync_from_model(self):
        """Apply Application Mode / Scan Type loaded from a directories file."""
        directories = self.app.model.directories
        app_mode = getattr(directories, "app_mode", None)
        scan_type = getattr(directories, "scan_type", None)
        if app_mode in (AppMode.STANDARD, AppMode.MUSIC, AppMode.PICTURE):
            self.app.model.app_mode = app_mode
            if scan_type is not None:
                self.app.prefs.set_scan_type(app_mode, scan_type)
            index = {AppMode.STANDARD: 0, AppMode.MUSIC: 1, AppMode.PICTURE: 2}[app_mode]
            if self.appModeRadioBox.selected_index != index:
                self.appModeRadioBox.selected_index = index
            self._updateScanTypeList()
            if scan_type is not None:
                scan_options = self.app.model.SCANNER_CLASS.get_scan_options()
                scan_types = [option.scan_type for option in scan_options]
                if scan_type in scan_types:
                    self.scanTypeComboBox.setCurrentIndex(scan_types.index(scan_type))
            self.app._update_options()
        elif scan_type is not None:
            self.app.prefs.set_scan_type(self.app.model.app_mode, scan_type)
            self._updateScanTypeList()
            self.app._update_options()

    def showAppMenu(self):
        """Show a hamburger-button copy of the current desktop app menu."""
        if self.app.use_tabs and self.app.main_window is not None:
            menubar = getattr(self.app.main_window, "menubar", None)
        else:
            menubar = getattr(self, "menubar", None)
        if menubar is None:
            return
        menu = QMenu(self)
        for top_action in menubar.actions():
            source_menu = top_action.menu()
            if source_menu is None:
                menu.addAction(top_action)
                continue
            submenu = QMenu(source_menu.title(), menu)
            submenu.setEnabled(top_action.isEnabled() and source_menu.isEnabled())
            for action in source_menu.actions():
                if action.isSeparator():
                    submenu.addSeparator()
                else:
                    submenu.addAction(action)
            menu.addMenu(submenu)
        menu.adjustSize()
        button_rect = self.appMenuButton.rect()
        pos = self.appMenuButton.mapToGlobal(button_rect.bottomRight())
        pos.setX(max(0, pos.x() - menu.sizeHint().width() + 1))
        menu.exec(pos)

    def _updateActionsState(self):
        self.actionShowResultsWindow.setEnabled(self.app.resultWindow is not None)

    def _updateAddButton(self):
        if self.recentFolders.isEmpty():
            self.addFolderButton.setMenu(None)
        else:
            self.addFolderButton.setMenu(self.menuRecentFolders)

    def _updateRemoveButton(self):
        indexes = self.treeView.selectedIndexes()
        if not indexes:
            self.removeFolderButton.setEnabled(False)
            return
        self.removeFolderButton.setEnabled(True)

    def _updateLoadResultsButton(self):
        if self.app.recentResults.isEmpty():
            self.loadResultsButton.setMenu(None)
        else:
            self.loadResultsButton.setMenu(self.menuRecentResults)

    def _updateLoadDirectoriesButton(self):
        if self.app.recentDirectories.isEmpty():
            self.loadDirectoriesButton.setMenu(None)
        else:
            self.loadDirectoriesButton.setMenu(self.menuRecentDirectories)

    def _updateScanTypeList(self):
        try:
            self.scanTypeComboBox.currentIndexChanged[int].disconnect(self.scanTypeChanged)
        except TypeError:
            # Not connected, ignore
            pass
        self.scanTypeComboBox.clear()
        scan_options = self.app.model.SCANNER_CLASS.get_scan_options()
        for scan_option in scan_options:
            self.scanTypeComboBox.addItem(scan_option.label)
        SCAN_TYPE_ORDER = [so.scan_type for so in scan_options]
        selected_scan_type = self.app.prefs.get_scan_type(self.app.model.app_mode)
        scan_type_index = SCAN_TYPE_ORDER.index(selected_scan_type)
        self.scanTypeComboBox.setCurrentIndex(scan_type_index)
        self.scanTypeComboBox.currentIndexChanged[int].connect(self.scanTypeChanged)
        self.app._update_options()

    # --- QWidget overrides
    def showEvent(self, event):
        super().showEvent(event)
        if self.app.use_tabs:
            # See ResultWindow.showEvent: an embedded tab page must not own
            # the empty menu bar Qt lazily creates on show.
            self.setMenuBar(None)
            main_window = getattr(self.app, "main_window", None)
            ensure_menu_bar = getattr(main_window, "_ensureMenuBar", None) if main_window is not None else None
            if callable(ensure_menu_bar):
                from PyQt6.QtCore import QTimer

                QTimer.singleShot(0, ensure_menu_bar)

    def closeEvent(self, event):
        event.accept()
        if self.app.model.results.is_modified:
            title = tr("Unsaved results")
            msg = tr("You have unsaved results, do you really want to quit?")
            if not self.app.confirm(title, msg):
                event.ignore()
        if event.isAccepted():
            self.app.shutdown()

    # --- Events
    def addFolderTriggered(self):
        no_native = not self.app.prefs.use_native_dialogs
        title = tr("Select a folder to add to the scanning list")
        file_dialog = QFileDialog(self, title, self.lastAddedFolder)
        file_dialog.setFileMode(QFileDialog.FileMode.Directory)
        file_dialog.setOption(QFileDialog.Option.DontUseNativeDialog, no_native)
        if no_native:
            file_view = file_dialog.findChild(QListView, "listView")
            if file_view:
                file_view.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
            f_tree_view = file_dialog.findChild(QTreeView)
            if f_tree_view:
                f_tree_view.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        if not file_dialog.exec():
            return

        paths = file_dialog.selectedFiles()
        self.lastAddedFolder = paths[-1]
        [self.app.model.add_directory(path) for path in paths]
        [self.recentFolders.insertItem(path) for path in paths]

    def appModeButtonSelected(self, index):
        if index == 2:
            mode = AppMode.PICTURE
        elif index == 1:
            mode = AppMode.MUSIC
        else:
            mode = AppMode.STANDARD
        self.app.model.app_mode = mode
        self._updateScanTypeList()

    def appWillSavePrefs(self):
        self.app.prefs.directoriesWindowRect = self.geometry()

    def directoriesModelAddedFolders(self, folders):
        for folder in folders:
            self.recentFolders.insertItem(folder)

    def loadResultsTriggered(self):
        title = tr("Select a results file to load")
        files = ";;".join([tr("dupeGuru Results (*.dupeguru)"), tr("All Files (*.*)")])
        destination = QFileDialog.getOpenFileName(self, title, ensure_config_dir(), files)[0]
        if destination:
            self.app.model.load_from(destination)
            self.app.recentResults.insertItem(destination)

    def loadDirectoriesTriggered(self):
        title = tr("Select a directories file to load")
        files = ";;".join([tr("dupeGuru Directories (*.dupegurudirs)"), tr("All Files (*.*)")])
        destination = QFileDialog.getOpenFileName(self, title, ensure_config_dir(), files)[0]
        if destination:
            self.app.load_directories_file(destination)

    def removeFolderButtonClicked(self):
        tree = self.directoriesModel.model
        root_paths = [path[0] for path in tree.selected_paths if len(path) == 1]
        if root_paths:
            title = tr("Remove Directory")
            if len(root_paths) == 1:
                msg = tr("Remove '{}' from the directory list?").format(str(root_paths[0]))
            else:
                msg = tr("Remove {} directories from the directory list?").format(len(root_paths))
            if not self.app.confirm(title, msg):
                return
        tree.remove_selected()

    def saveDirectoriesTriggered(self):
        title = tr("Select a file to save your directories to")
        files = tr("dupeGuru Directories (*.dupegurudirs)")
        destination, _ = QFileDialog.getSaveFileName(self, title, ensure_config_dir(), files)
        if destination:
            if not destination.endswith(".dupegurudirs"):
                destination = f"{destination}.dupegurudirs"
            self.app.model.save_directories_as(destination)
            self.app.recentDirectories.insertItem(destination)

    def scanButtonClicked(self):
        if self.app.model.results.is_modified:
            title = tr("Start a new scan")
            msg = tr("You have unsaved results, do you really want to continue?")
            if not self.app.confirm(title, msg):
                return
        self.app.model.start_scanning(self.app.prefs.profile_scan)

    def scanTypeChanged(self, index):
        scan_options = self.app.model.SCANNER_CLASS.get_scan_options()
        self.app.prefs.set_scan_type(self.app.model.app_mode, scan_options[index].scan_type)
        self.app._update_options()

    def selectionChanged(self, selected, deselected):
        self._updateRemoveButton()
