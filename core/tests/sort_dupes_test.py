# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from itertools import combinations

from core.engine import Group, Match
from core.gui.prioritize_dialog import PrioritizeDialog, SortDupesDialog
from core.tests.base import NamedObject, TestApp, eq_


def make_group(*files):
    g = Group()
    for a, b in combinations(files, 2):
        g.add_match(Match(a, b, 100))
    g.prioritize(list(files).index)
    return g


def names(group):
    return [f.name for f in group]


def make_app():
    app = TestApp()
    app.app.results.groups = [
        make_group(
            NamedObject("ref", size=5),
            NamedObject("small", size=1),
            NamedObject("big", size=9),
            NamedObject("medium", size=4),
        ),
        # Not in size order either, so that a sort stopping after the first group shows
        make_group(NamedObject("other", size=2), NamedObject("other tiny", size=1), NamedObject("other big", size=7)),
    ]
    app.app._results_changed()
    return app


def open_dialog(app, dialog_class):
    dialog = dialog_class(app.app)
    for gui in (dialog.category_list, dialog.criteria_list, dialog.prioritization_list):
        gui.view = app.make_logger()
    dialog.view = app.make_logger()
    return dialog


def add_criterion(dialog, category, value):
    dialog.category_list.select(dialog.category_list.index(category))
    dialog.criteria_list.select([dialog.criteria_list.index(value)])
    dialog.add_selected()


def sort_by_size(app, keep, value="Highest"):
    dialog = open_dialog(app, SortDupesDialog)
    add_criterion(dialog, "Size", value)
    dialog.keep_order = keep
    dialog.perform_sort()


def reprioritize_by_size(app, value):
    dialog = open_dialog(app, PrioritizeDialog)
    add_criterion(dialog, "Size", value)
    dialog.perform_reprioritization()


def test_group_sort_dupes_keeps_the_reference():
    g = make_group(NamedObject("a", size=2), NamedObject("b", size=3), NamedObject("c", size=1))
    assert g.sort_dupes(lambda f: f.size)
    eq_(names(g), ["a", "c", "b"])
    assert not g.sort_dupes(lambda f: f.size)


def test_group_sort_dupes_is_stable():
    g = make_group(NamedObject("a"), NamedObject("b"), NamedObject("c"), NamedObject("d", size=0))
    g.sort_dupes(lambda f: f.size)
    eq_(names(g), ["a", "d", "b", "c"])


def test_sort_once():
    app = make_app()
    sort_by_size(app, keep=False)
    groups = app.app.results.groups
    eq_(names(groups[0]), ["ref", "big", "medium", "small"])
    eq_(names(groups[1]), ["other", "other big", "other tiny"])
    assert app.app.dupe_order is None
    eq_([row._dupe.name for row in app.rtable][:4], ["ref", "big", "medium", "small"])


def test_sorting_once_is_undone_by_reprioritizing():
    app = make_app()
    sort_by_size(app, keep=False)
    reprioritize_by_size(app, "Lowest")
    eq_(names(app.app.results.groups[0]), ["small", "medium", "ref", "big"])


def test_kept_order_survives_reprioritizing():
    app = make_app()
    sort_by_size(app, keep=True)
    reprioritize_by_size(app, "Lowest")
    eq_(names(app.app.results.groups[0]), ["small", "big", "ref", "medium"])


def test_kept_order_applies_to_new_results():
    app = make_app()
    sort_by_size(app, keep=True)
    app.app.results.groups = [make_group(NamedObject("x", size=1), NamedObject("y", size=2), NamedObject("z", size=3))]
    app.app._results_changed()
    eq_(names(app.app.results.groups[0]), ["x", "z", "y"])


def test_kept_order_applies_after_making_a_reference():
    app = make_app()
    sort_by_size(app, keep=True)
    group = app.app.results.groups[0]
    app.app.selected_dupes = [group.dupes[-1]]  # small
    app.app.make_selected_reference()
    eq_(names(group), ["small", "big", "ref", "medium"])


def test_dupes_list_follows_the_sort():
    app = make_app()
    results = app.app.results
    eq_([d.name for d in results.dupes][:3], ["small", "big", "medium"])
    sort_by_size(app, keep=False)
    eq_([d.name for d in results.dupes][:3], ["big", "medium", "small"])


def test_groups_the_filter_hides_are_sorted_too():
    app = make_app()
    app.app.apply_filter("other")
    sort_by_size(app, keep=False)
    app.app.apply_filter("")
    eq_(names(app.app.results.groups[0]), ["ref", "big", "medium", "small"])


def test_dialog_opens_on_the_kept_order():
    app = make_app()
    sort_by_size(app, keep=True)
    dialog = open_dialog(app, SortDupesDialog)
    assert dialog.keep_order
    eq_(dialog.prioritization_list[:], ["Size (Highest)"])


def test_sorting_without_keeping_stops_the_kept_order():
    app = make_app()
    sort_by_size(app, keep=True)
    sort_by_size(app, keep=False, value="Lowest")
    assert app.app.dupe_order is None
    reprioritize_by_size(app, "Highest")
    eq_(names(app.app.results.groups[0]), ["big", "ref", "medium", "small"])
    assert not open_dialog(app, SortDupesDialog).keep_order


def test_keeping_no_criteria_keeps_nothing():
    app = make_app()
    dialog = open_dialog(app, SortDupesDialog)
    dialog.keep_order = True
    dialog.perform_sort()
    assert app.app.dupe_order is None
