# Created By: Virgil Dupras
# Created On: 2010-02-05
# Copyright 2015 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from dupeguru.core.gui.base import DupeGuruGUIObject
from dupeguru.hscommon.gui.base import GUIObject


class DetailsPanel(GUIObject, DupeGuruGUIObject):
    def __init__(self, app):
        GUIObject.__init__(self, multibind=True)
        DupeGuruGUIObject.__init__(self, app)
        self._table = []
        self._group = None
        self._reference_file = None
        self._selected_file = None
        self._reference_data = {}
        self._selected_data = {}

    def _view_updated(self):
        self._refresh()
        self.view.refresh()

    # --- Private
    def _refresh(self):
        if self.app.selected_dupes:
            dupe = self.app.selected_dupes[0]
            group = self.app.results.get_group_of_duplicate(dupe)
        else:
            dupe = None
            group = None
        if group is not None and dupe is group.ref:
            selected_file = None
            reference_file = dupe
        else:
            selected_file = dupe
            reference_file = group.ref if group is not None else None
        selected_data = self.app.get_display_info(selected_file, group, False)
        reference_data = self.app.get_display_info(reference_file, group, False)
        self._group = group
        self._reference_file = reference_file
        self._selected_file = selected_file
        self._reference_data = reference_data
        self._selected_data = selected_data
        columns = self.app.result_table.COLUMNS[1:]  # first column is the 'marked' column
        self._table = [(c.display, reference_data[c.name], selected_data[c.name]) for c in columns]

    # --- Public
    def summary_files(self):
        """Return (reference_file, selected_file, group) for compact summaries."""
        return self._reference_file, self._selected_file, self._group

    def summary_data(self):
        """Return (reference_data, selected_data) display dictionaries."""
        return self._reference_data, self._selected_data

    def row_count(self):
        return len(self._table)

    def row(self, row_index):
        return self._table[row_index]

    # --- Event Handlers
    def dupes_selected(self):
        self._view_updated()
