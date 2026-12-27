# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from PyQt6.QtCore import QCoreApplication, QEvent, QRect, Qt, pyqtSlot
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QMenu,
    QMenuBar,
    QStackedWidget,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from dupeguru.hscommon.trans import trget
from dupeguru.qt.directories_dialog import DirectoriesDialog
from dupeguru.qt.exclude_list_dialog import ExcludeListDialog
from dupeguru.qt.ignore_list_dialog import IgnoreListDialog
from dupeguru.qt.result_window import ResultWindow
from dupeguru.qt.util import create_actions, move_to_screen_center

tr = trget("ui")


class TabWindow(QMainWindow):
    def __init__(self, app, **kwargs):
        super().__init__(None, **kwargs)
        self.app = app
        self.pages = {}  # This is currently not used anywhere
        self.menubar = None
        self.menuList = set()
        self.last_index = -1
        self.previous_widget_actions = set()
        self._known_specific_actions = set()
        self._setupUi()
        self.app.willSavePrefs.connect(self.appWillSavePrefs)

    def _setupActions(self):
        # (name, shortcut, icon, desc, func)
        ACTIONS = [
            (
                "actionToggleTabs",
                "",
                "",
                tr("Show tab bar"),
                self.toggleTabBar,
            ),
            ("actionNextTab", "Ctrl+Tab", "", tr("Next Tab"), self.nextTab),
            ("actionPreviousTab", "Ctrl+Shift+Tab", "", tr("Previous Tab"), self.previousTab),
            ("actionCloseTab", "Ctrl+W", "", tr("Close Tab"), self.closeCurrentTab),
        ]
        create_actions(ACTIONS, self)
        self.actionToggleTabs.setCheckable(True)
        self.actionToggleTabs.setChecked(True)
        # Register the tab actions on the window so their shortcuts are
        # active (an unregistered QAction's shortcut never fires), with
        # application-wide context so they work from any focused widget.
        for action in (self.actionNextTab, self.actionPreviousTab, self.actionCloseTab):
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
            self.addAction(action)

    def _setupUi(self):
        self.setWindowTitle(self.app.NAME)
        self.resize(640, 480)
        self.tabWidget = QTabWidget()
        # self.tabWidget.setTabPosition(QTabWidget.South)
        self.tabWidget.setContentsMargins(0, 0, 0, 0)
        # self.tabWidget.setTabBarAutoHide(True)
        # This gets rid of the annoying margin around the TabWidget:
        self.tabWidget.setDocumentMode(True)

        self._setupActions()
        self._setupMenu()
        # This should be the same as self.centralWidget.setLayout(self.verticalLayout)
        self.verticalLayout = QVBoxLayout(self.tabWidget)
        # self.verticalLayout.addWidget(self.tabWidget)
        self.verticalLayout.setContentsMargins(0, 0, 0, 0)
        self.tabWidget.setTabsClosable(True)
        self.setCentralWidget(self.tabWidget)  # only for QMainWindow

        self.tabWidget.currentChanged.connect(self.updateMenuBar)
        self.tabWidget.tabCloseRequested.connect(self.onTabCloseRequested)
        self.updateMenuBar(self.tabWidget.currentIndex())
        self.restoreGeometry()

    def restoreGeometry(self):
        if self.app.prefs.mainWindowRect is not None:
            self.setGeometry(self.app.prefs.mainWindowRect)
        if self.app.prefs.mainWindowIsMaximized:
            self.showMaximized()

    def _setupMenu(self):
        """Setup the menubar boiler plates which will be filled by the underlying
        tab's widgets whenever they are instantiated."""
        self.menubar = self.menuBar()  # QMainWindow, similar to just QMenuBar() here
        # self.setMenuBar(self.menubar)  # already set if QMainWindow class
        self.menubar.setGeometry(QRect(0, 0, 100, 22))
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

        self.menuView.addAction(self.actionToggleTabs)
        self.menuView.addSeparator()

        self.menuList.add(self.menuFile)
        self.menuList.add(self.menuMark)
        self.menuList.add(self.menuActions)
        self.menuList.add(self.menuColumns)
        self.menuList.add(self.menuView)
        self.menuList.add(self.menuHelp)
        self._ordered_menus = [
            self.menuFile,
            self.menuMark,
            self.menuActions,
            self.menuColumns,
            self.menuView,
            self.menuHelp,
        ]

    def _ensureMenuBar(self):
        """Re-assert the six menus in this window's menu bar, in order.

        Tab pages are embedded QMainWindows and are recreated on every
        scan; desktop menu integration (macOS native menu bar, DBus app
        menus) can lose track of this window's menu bar when such a page
        is shown/deleted, leaving the desktop menus gone until restart.
        Desktop global menu integration (Qt's DBusMenu platform menu bar)
        registers the window when a menu bar is created/attached and
        unregisters it when that menu bar is destroyed. An embedded page's
        empty menu bar (created during its own showEvent, then removed by
        the page) replaces this window's registration and then unregisters
        it, leaving the global menu empty. Merely changing actions or
        toggling visibility does not trigger re-registration under global
        menus, so replace the menu bar with a fresh one after the page
        cleanup; the old bar is destroyed first so its unregister happens
        before the fresh bar registers this window.
        """
        old_bar = getattr(self, "menubar", None)
        ordered = getattr(
            self,
            "_ordered_menus",
            [self.menuFile, self.menuMark, self.menuActions, self.menuColumns, self.menuView, self.menuHelp],
        )
        if old_bar is not None:
            for menu in ordered:
                menu.setParent(None)
                try:
                    old_bar.removeAction(menu.menuAction())
                except RuntimeError:
                    pass
            self.setMenuBar(None)
            # Detach the old bar and delete it right now, processing its
            # deferred deletion before attaching the new bar. Its platform
            # (global) menu destruction unregisters this window; doing that
            # before the new bar is attached leaves the fresh registration
            # as the last word. Deleting the old bar later would unregister
            # the window again and make the desktop global menu vanish.
            QCoreApplication.sendPostedEvents(old_bar, QEvent.Type.DeferredDelete)
        bar = QMenuBar(self)
        bar.setGeometry(QRect(0, 0, 100, 22))
        for menu in ordered:
            menu.setParent(bar)
        self._rebuild_menus(bar)
        # Attaching a fresh menu bar re-creates the platform (global) menu
        # bar and registers this window again with desktop menu integration.
        self.setMenuBar(bar)
        self.menubar = bar

    def _rebuild_menus(self, bar):
        ordered = getattr(
            self,
            "_ordered_menus",
            [self.menuFile, self.menuMark, self.menuActions, self.menuColumns, self.menuView, self.menuHelp],
        )
        for menu in ordered:
            bar.removeAction(menu.menuAction())
        for menu in ordered:
            bar.addAction(menu.menuAction())

    @pyqtSlot(int)
    def updateMenuBar(self, page_index=-1):
        if page_index < 0:
            return
        current_index = self.getCurrentIndex()
        if current_index < 0:
            return
        active_widget = self.getWidgetAtIndex(current_index)
        if active_widget is None:
            return
        self._ensureMenuBar()

        # Recompute the whole menu state from the active page instead of
        # only touching actions that belonged to the previous page. The
        # previous-page bookkeeping left stale copies (e.g. a disabled
        # "Save Results..." from an earlier results window) in the shared
        # menus and could leave menus enabled/disabled for the wrong
        # page. Actions belonging to some page are enabled exactly when
        # that page is active; shared actions stay enabled.
        specific_actions = set(getattr(active_widget, "specific_actions", set()))
        self._known_specific_actions |= specific_actions
        self._known_specific_actions |= set(self.previous_widget_actions)
        known_specific_actions = self._known_specific_actions | specific_actions

        page_type = type(active_widget).__name__
        for menu in self.menuList:
            if menu is self.menuColumns or menu is self.menuActions or menu is self.menuMark:
                menu.setEnabled(isinstance(active_widget, ResultWindow))
            for action in menu.actions():
                if action.isSeparator():
                    continue
                if action in known_specific_actions:
                    action.setEnabled(action in specific_actions)
                else:
                    action.setEnabled(True)

        directories_dialog = getattr(self.app, "directories_dialog", None)
        if directories_dialog is not None:
            directories_dialog.actionShowResultsWindow.setEnabled(
                False if page_type == "ResultWindow" else self.app.resultWindow is not None
            )
        ignore_list_dialog = getattr(self.app, "ignoreListDialog", None)
        self.app.actionIgnoreList.setEnabled(ignore_list_dialog is not None and page_type != "IgnoreListDialog")
        self.app.actionDirectoriesWindow.setEnabled(page_type != "DirectoriesDialog")
        exclude_list_dialog = getattr(self.app, "excludeListDialog", None)
        self.app.actionExcludeList.setEnabled(exclude_list_dialog is not None and page_type != "ExcludeListDialog")

        self.previous_widget_actions = specific_actions
        self.last_index = current_index

    def createPage(self, cls, **kwargs):
        app = kwargs.get("app", self.app)
        page = None
        if cls == "DirectoriesDialog":
            page = DirectoriesDialog(app)
        elif cls == "ResultWindow":
            parent = kwargs.get("parent", self)
            page = ResultWindow(parent, app)
        elif cls == "IgnoreListDialog":
            parent = kwargs.get("parent", self)
            model = kwargs.get("model")
            page = IgnoreListDialog(parent, model)
            page.accepted.connect(self.onDialogAccepted)
        elif cls == "ExcludeListDialog":
            app = kwargs.get("app", app)
            parent = kwargs.get("parent", self)
            model = kwargs.get("model")
            page = ExcludeListDialog(app, parent, model)
            page.accepted.connect(self.onDialogAccepted)
        self.pages[cls] = page  # Not used, might remove
        return page

    def addTab(self, page, title, switch=False):
        # Warning: this supposedly takes ownership of the page
        index = self.tabWidget.addTab(page, title)
        if isinstance(page, DirectoriesDialog):
            self.tabWidget.tabBar().setTabButton(index, QTabBar.ButtonPosition.RightSide, None)
        if switch:
            self.setCurrentIndex(index)
        return index

    def showTab(self, page):
        index = self.indexOfWidget(page)
        self.setCurrentIndex(index)

    def indexOfWidget(self, widget):
        return self.tabWidget.indexOf(widget)

    def setCurrentIndex(self, index):
        return self.tabWidget.setCurrentIndex(index)

    def removeTab(self, index):
        return self.tabWidget.removeTab(index)

    def isTabVisible(self, index):
        return self.tabWidget.isTabVisible(index)

    def getCurrentIndex(self):
        return self.tabWidget.currentIndex()

    def getWidgetAtIndex(self, index):
        return self.tabWidget.widget(index)

    def getCount(self):
        return self.tabWidget.count()

    # --- Events
    def appWillSavePrefs(self):
        # Right now this is useless since the first spawned dialog inside the
        # QTabWidget will assign its geometry after restoring it
        prefs = self.app.prefs
        prefs.mainWindowIsMaximized = self.isMaximized()
        if not self.isMaximized():
            prefs.mainWindowRect = self.geometry()

    def showEvent(self, event):
        if not self.isMaximized():
            # have to do this here as the frameGeometry is not correct until shown
            move_to_screen_center(self)
        super().showEvent(event)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange and not self.isMaximized():
            move_to_screen_center(self)
        super().changeEvent(event)

    def closeEvent(self, close_event):
        # Force closing of our tabbed widgets in reverse order so that the
        # directories dialog (which usually is at index 0) will be called last
        for index in range(self.getCount() - 1, -1, -1):
            self.getWidgetAtIndex(index).closeEvent(close_event)
        self.appWillSavePrefs()

    def _confirm_close_results_tab(self, widget):
        """Confirm discarding unsaved results before closing the Results tab.

        Returns True when the tab may be closed. When the user confirms,
        the modified flag is cleared so the next scan does not ask again
        about results that can no longer be saved (the tab is gone).
        """
        if not isinstance(widget, ResultWindow):
            return True
        if not self.app.model.results.is_modified:
            return True
        if not self.app.confirm(
            tr("Unsaved results"),
            tr("You have unsaved results, do you really want to close this tab?"),
        ):
            return False
        self.app.model.results.is_modified = False
        return True

    @pyqtSlot(int)
    def onTabCloseRequested(self, index):
        current_widget = self.getWidgetAtIndex(index)
        if isinstance(current_widget, DirectoriesDialog):
            # if we close this one, the application quits. Force user to use the
            # menu or shortcut. But this is useless if we don't have a button
            # set up to make a close request anyway. This check could be removed.
            return
        if not self._confirm_close_results_tab(current_widget):
            return
        self.removeTab(index)

    @pyqtSlot()
    def onDialogAccepted(self):
        """Remove tabbed dialog when Accepted/Done (close button clicked)."""
        widget = self.sender()
        index = self.indexOfWidget(widget)
        if index > -1:
            self.removeTab(index)

    @pyqtSlot()
    def toggleTabBar(self):
        value = self.sender().isChecked()
        self.actionToggleTabs.setChecked(value)
        self.tabWidget.tabBar().setVisible(value)

    def _activate_relative_tab(self, offset):
        count = self.getCount()
        if count <= 1:
            return
        self.setCurrentIndex((self.getCurrentIndex() + offset) % count)

    def nextTab(self):
        self._activate_relative_tab(1)

    def previousTab(self):
        self._activate_relative_tab(-1)

    def closeCurrentTab(self):
        index = self.getCurrentIndex()
        if index >= 0:
            self.onTabCloseRequested(index)


class TabBarWindow(TabWindow):
    """Implementation which uses a separate QTabBar and QStackedWidget.
    The Tab bar is placed next to the menu bar to save real estate."""

    def __init__(self, app, **kwargs):
        super().__init__(app, **kwargs)

    def showEvent(self, event):
        super().showEvent(event)
        # Our real menu bar is the layout widget next to the tab bar; Qt
        # lazily creates a separate empty menuBar() for this QMainWindow
        # on show, which desktop global-menu integration would export
        # instead of the real one. Remove it.
        self.setMenuBar(None)

    def _ensureMenuBar(self):
        """Re-register the layout menu bar with desktop global-menu integration.

        ``self.menubar`` lives in the horizontal layout next to the tab bar
        rather than being attached with QMainWindow.setMenuBar(), so detach
        and reattach it in the layout (detach/re-attach triggers the global
        menu exporter to re-register this window).
        """
        bar = getattr(self, "menubar", None)
        if bar is None:
            return
        layout = self.horizontalLayout
        layout.removeWidget(bar)
        bar.setParent(None)
        self._rebuild_menus(bar)
        bar.setParent(self.centralWidget)
        layout.insertWidget(0, bar, 0, Qt.AlignmentFlag.AlignTop)
        bar.show()

    def _setupUi(self):
        self.setWindowTitle(self.app.NAME)
        self.resize(640, 480)
        self.tabBar = QTabBar()
        self.verticalLayout = QVBoxLayout()
        self.verticalLayout.setContentsMargins(0, 0, 0, 0)
        self._setupActions()
        self._setupMenu()

        self.centralWidget = QWidget(self)
        self.setCentralWidget(self.centralWidget)
        self.stackedWidget = QStackedWidget()
        self.centralWidget.setLayout(self.verticalLayout)
        self.horizontalLayout = QHBoxLayout()
        self.horizontalLayout.addWidget(self.menubar, 0, Qt.AlignmentFlag.AlignTop)
        self.horizontalLayout.addWidget(self.tabBar, 0, Qt.AlignmentFlag.AlignTop)
        self.verticalLayout.addLayout(self.horizontalLayout)
        self.verticalLayout.addWidget(self.stackedWidget)

        self.tabBar.currentChanged.connect(self.showTabIndex)
        self.tabBar.tabCloseRequested.connect(self.onTabCloseRequested)

        self.stackedWidget.currentChanged.connect(self.updateMenuBar)
        self.stackedWidget.widgetRemoved.connect(self.onRemovedWidget)

        self.tabBar.setTabsClosable(True)
        self.restoreGeometry()

    def addTab(self, page, title, switch=True):
        stack_index = self.stackedWidget.addWidget(page)
        self.tabBar.insertTab(stack_index, title)

        if isinstance(page, DirectoriesDialog):
            self.tabBar.setTabButton(stack_index, QTabBar.ButtonPosition.RightSide, None)
        if switch:  # switch to the added tab immediately upon creation
            self.setTabIndex(stack_index)
        return stack_index

    @pyqtSlot(int)
    def showTabIndex(self, index):
        # The tab bar's indices should be aligned with the stackwidget's
        if index >= 0 and index <= self.stackedWidget.count():
            self.stackedWidget.setCurrentIndex(index)

    def indexOfWidget(self, widget):
        # Warning: this may return -1 if widget is not a child of stackedwidget
        return self.stackedWidget.indexOf(widget)

    def setCurrentIndex(self, tab_index):
        self.setTabIndex(tab_index)
        # The signal will handle switching the stackwidget's widget
        # self.stackedWidget.setCurrentWidget(self.stackedWidget.widget(tab_index))

    def setCurrentWidget(self, widget):
        """Sets the current Tab on TabBar for this widget."""
        self.tabBar.setCurrentIndex(self.indexOfWidget(widget))

    @pyqtSlot(int)
    def setTabIndex(self, index):
        if index is None:
            return
        self.tabBar.setCurrentIndex(index)

    @pyqtSlot(int)
    def onRemovedWidget(self, index):
        self.removeTab(index)

    @pyqtSlot(int)
    def removeTab(self, index):
        """Remove the tab, but not the widget (it should already be removed)"""
        return self.tabBar.removeTab(index)

    @pyqtSlot(int)
    def removeWidget(self, widget):
        return self.stackedWidget.removeWidget(widget)

    def isTabVisible(self, index):
        return self.tabBar.isTabVisible(index)

    def getCurrentIndex(self):
        return self.stackedWidget.currentIndex()

    def getWidgetAtIndex(self, index):
        return self.stackedWidget.widget(index)

    def getCount(self):
        return self.stackedWidget.count()

    @pyqtSlot()
    def toggleTabBar(self):
        value = self.sender().isChecked()
        self.actionToggleTabs.setChecked(value)
        self.tabBar.setVisible(value)

    @pyqtSlot(int)
    def onTabCloseRequested(self, index):
        target_widget = self.getWidgetAtIndex(index)
        if isinstance(target_widget, DirectoriesDialog):
            # On MacOS, the tab has a close button even though we explicitely
            # set it to None in order to hide it. This should prevent
            # the "Directories" tab from closing by mistake.
            return
        if not self._confirm_close_results_tab(target_widget):
            return
        # target_widget.close()  # seems unnecessary
        # Removing the widget should trigger tab removal via the signal
        self.removeWidget(self.getWidgetAtIndex(index))

    @pyqtSlot()
    def onDialogAccepted(self):
        """Remove tabbed dialog when Accepted/Done (close button clicked)."""
        widget = self.sender()
        self.removeWidget(widget)
