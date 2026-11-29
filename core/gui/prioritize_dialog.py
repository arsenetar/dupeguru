# Created By: Virgil Dupras
# Created On: 2011-09-06
# Copyright 2015 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from hscommon.gui.base import GUIObject
from hscommon.gui.selectable_list import GUISelectableList


class CriterionCategoryList(GUISelectableList):
    def __init__(self, dialog):
        self.dialog = dialog
        GUISelectableList.__init__(self, [c.NAME for c in dialog.categories])

    def _update_selection(self):
        self.dialog.select_category(self.dialog.categories[self.selected_index])
        GUISelectableList._update_selection(self)


class PrioritizationList(GUISelectableList):
    def __init__(self, dialog):
        self.dialog = dialog
        GUISelectableList.__init__(self)

    def _refresh_contents(self):
        self[:] = [crit.display for crit in self.dialog.prioritizations]

    def move_indexes(self, indexes, dest_index):
        indexes.sort()
        prilist = self.dialog.prioritizations
        selected = [prilist[i] for i in indexes]
        for i in reversed(indexes):
            del prilist[i]
        prilist[dest_index:dest_index] = selected
        self._refresh_contents()

    def remove_selected(self):
        prilist = self.dialog.prioritizations
        for i in sorted(self.selected_indexes, reverse=True):
            del prilist[i]
        self._refresh_contents()


class PrioritizeDialog(GUIObject):
    def __init__(self, app):
        GUIObject.__init__(self)
        self.app = app
        self.categories = [cat(app.results) for cat in app._prioritization_categories()]
        self.category_list = CriterionCategoryList(self)
        self.category = None
        self.criteria = []
        # The number of files each of self.criteria matches, in the same order, or None when the
        # category doesn't count them (only Folder does).
        self.criteria_file_counts = None
        # Whether a folder's count includes the files in its subfolders.
        self.count_files_in_subfolders = False
        # (by_count, descending) of the last sort_criteria(), kept when the counts change.
        self._criteria_order = (False, False)
        self.criteria_list = GUISelectableList()
        self.prioritizations = []
        self.prioritization_list = PrioritizationList(self)

    # --- Override
    def _view_updated(self):
        self.category_list.select(0)

    # --- Private
    def _sort_key(self, dupe):
        return tuple(crit.sort_key(dupe) for crit in self.prioritizations)

    def _count_files(self):
        counts = self.category.file_counts(self.count_files_in_subfolders)
        self.criteria_file_counts = None if counts is None else [counts[c.value] for c in self.criteria]

    def _order_criteria(self):
        by_count, descending = self._criteria_order
        pairs = sorted(zip(self.criteria, self.criteria_file_counts), key=lambda pair: pair[0].value)
        if by_count:
            # sorted() is stable, also with reverse=True, which is what keeps ties by value.
            pairs.sort(key=lambda pair: pair[1], reverse=descending)
        elif descending:
            pairs.reverse()
        self.criteria = [crit for crit, _ in pairs]
        self.criteria_file_counts = [count for _, count in pairs]

    def _show_criteria(self, selected):
        # The counts are set before the list changes, as the view reads both when it refreshes.
        self.criteria_list[:] = [c.display_value for c in self.criteria]
        self.criteria_list.select([i for i, c in enumerate(self.criteria) if c in selected])

    # --- Public
    def select_category(self, category):
        self.category = category
        self.criteria = category.criteria_list()
        self._criteria_order = (False, False)
        self._count_files()
        self.criteria_list[:] = [c.display_value for c in self.criteria]

    def set_count_files_in_subfolders(self, value: bool) -> None:
        self.count_files_in_subfolders = value
        if self.category is not None:
            selected = [self.criteria[i] for i in self.criteria_list.selected_indexes]
            self._count_files()
            if self.criteria_file_counts is not None:
                self._order_criteria()
            self._show_criteria(selected)

    def sort_criteria(self, by_count: bool, descending: bool) -> None:
        """Sort the criteria by their file count or by their value, keeping the selection.

        Criteria with the same count stay in the order of their values, ascending. The order
        holds until another category is selected, through changes of the counts. Only for a
        category with counts; ascending by value is the order the category gives.
        """
        if self.criteria_file_counts is None:
            return
        selected = [self.criteria[i] for i in self.criteria_list.selected_indexes]
        self._criteria_order = (by_count, descending)
        self._order_criteria()
        self._show_criteria(selected)

    def add_selected(self):
        # Add selected criteria in criteria_list to prioritization_list.
        if self.criteria_list.selected_index is None:
            return
        for i in self.criteria_list.selected_indexes:
            crit = self.criteria[i]
            self.prioritizations.append(crit)
            del crit
        self.prioritization_list[:] = [crit.display for crit in self.prioritizations]

    def remove_selected(self):
        self.prioritization_list.remove_selected()
        self.prioritization_list.select([])

    def perform_reprioritization(self):
        self.app.reprioritize_groups(self._sort_key)
