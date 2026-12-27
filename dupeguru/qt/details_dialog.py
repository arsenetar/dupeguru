# Created By: Virgil Dupras
# Created On: 2010-02-05
# Copyright 2015 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDockWidget, QWidget

from dupeguru.hscommon.plat import ISLINUX
from dupeguru.qt.details_table import DetailsModel
from dupeguru.qt.util import move_to_screen_center


class DetailsDialog(QDockWidget):
    def __init__(self, parent, app, **kwargs):
        super().__init__(parent, Qt.WindowType.Tool, **kwargs)
        self.parent = parent
        self.app = app
        self.model = app.model.details_panel
        self.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self._setupUi()
        # To avoid saving uninitialized geometry on appWillSavePrefs, we track whether our dialog
        # has been shown. If it has, we know that our geometry should be saved.
        self._shown_once = False
        self._wasDocked, area = self.app.prefs.restoreGeometry("DetailsWindowRect", self)
        self.tableModel = DetailsModel(self.model, app)
        # tableView is defined in subclasses; the picture dialog uses compact
        # summary labels instead of a table and leaves tableView as None.
        self.tableView = getattr(self, "tableView", None)
        if self.tableView is not None:
            self.tableView.setModel(self.tableModel)
        self.model.view = self
        self.app.willSavePrefs.connect(self.appWillSavePrefs)
        # self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        parent.addDockWidget(area if self._wasDocked else Qt.DockWidgetArea.BottomDockWidgetArea, self)
        self._embedded = False
        self.set_embedded(bool(app.prefs.details_dialog_embedded))

    def set_embedded(self, embedded):
        """Show the details panel inside the results window instead of as a separate window."""
        self._embedded = bool(embedded)
        self.setFloating(not self._embedded)

    def swap_side_labels(self, swapped):
        """Update side labels after swapping the displayed comparison images."""
        # Implemented by subclasses that display side labels.

    def _setupUi(self):  # Virtual
        pass

    def show(self):
        if self._embedded:
            self.setFloating(False)
        self._shown_once = True
        super().show()
        self.update_options()

    def update_options(self):
        # Keep details-table checkering in sync with the Results setting.
        if getattr(self, "tableView", None) is not None:
            self.tableView.setAlternatingRowColors(bool(self.app.prefs.result_table_checkering))
        # This disables the title bar (if we had not set one before already)
        # essentially making it a simple floating window, not dockable anymore
        if not self.app.prefs.details_dialog_titlebar_enabled:
            if not self.titleBarWidget():  # default title bar
                self.setTitleBarWidget(QWidget())  # disables title bar
                # Windows (and MacOS?) users cannot move a floating window which
                # has no native decoration so we force it to dock for now
                if not ISLINUX:
                    self.setFloating(False)
        elif self.titleBarWidget() is not None:  # title bar is disabled
            self.setTitleBarWidget(None)  # resets to the default title bar
        elif not self.titleBarWidget() and not self.app.prefs.details_dialog_titlebar_enabled:
            self.setTitleBarWidget(QWidget())

        features = self.features()
        # The vertical title bar's float button renders as a flickering
        # diamond in embedded panes and duplicates the Embed Details toggle,
        # so neither the vertical title bar nor the float button is offered.
        if features & QDockWidget.DockWidgetFeature.DockWidgetVerticalTitleBar:
            features ^= QDockWidget.DockWidgetFeature.DockWidgetVerticalTitleBar
        if features & QDockWidget.DockWidgetFeature.DockWidgetFloatable:
            features ^= QDockWidget.DockWidgetFeature.DockWidgetFloatable
        self.setFeatures(features)

    # --- Events
    def appWillSavePrefs(self):
        if self._shown_once:
            self.app.prefs.saveGeometry("DetailsWindowRect", self)

    # --- model --> view
    def refresh(self):
        if getattr(self, "tableModel", None) is not None:
            self.tableModel.beginResetModel()
            self.tableModel.endResetModel()
        if getattr(self, "tableView", None) is not None and hasattr(self.tableView, "_fit_vertical_header"):
            self.tableView._fit_vertical_header()

    def showEvent(self, event):
        if self.isFloating():
            # have to do this here as the frameGeometry is not correct until shown
            move_to_screen_center(self)
        super().showEvent(event)
        # A docked pane can become visible with its parent window without
        # going through show(); still apply title-bar/feature options.
        self.update_options()
