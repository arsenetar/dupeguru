import os.path as op

from core.tests.base import NamedObject, with_app, eq_
from core.tests.prioritize_test import app_with_dupes

no = NamedObject
FOO_BAR = op.join("foo", "bar")


def app_with_folders():
    # baz holds 2 files, foo 1, foo/bar 3 and qux 1.
    dupes = [
        [no("a1", folder="baz"), no("a2", folder="foo/bar")],
        [no("b1", folder="baz"), no("b2", folder="foo/bar"), no("b3", folder="qux")],
        [no("c1", folder="foo"), no("c2", folder="foo/bar")],
    ]
    return app_with_dupes(dupes)


def shown(app):
    return list(zip(app.pdialog.criteria_list[:], app.pdialog.criteria_file_counts))


@with_app(app_with_folders)
def test_only_folder_counts_files(app):
    app.select_pri_criterion("Kind")
    eq_(app.pdialog.criteria_file_counts, None)
    app.select_pri_criterion("Folder")
    eq_(shown(app), [("baz", 2), ("foo", 1), (FOO_BAR, 3), ("qux", 1)])


@with_app(app_with_folders)
def test_count_includes_subfolders(app):
    # foo's criterion matches foo/bar's files too, and so does its count.
    app.pdialog.set_count_files_in_subfolders(True)
    app.select_pri_criterion("Folder")
    eq_(shown(app), [("baz", 2), ("foo", 4), (FOO_BAR, 3), ("qux", 1)])
    app.pdialog.set_count_files_in_subfolders(False)
    eq_(shown(app), [("baz", 2), ("foo", 1), (FOO_BAR, 3), ("qux", 1)])


@with_app(app_with_folders)
def test_changing_subfolder_counting_keeps_order_and_selection(app):
    app.select_pri_criterion("Folder")
    app.pdialog.sort_criteria(by_count=True, descending=True)
    app.pdialog.criteria_list.select([1])  # baz
    app.pdialog.set_count_files_in_subfolders(True)
    eq_(shown(app), [("foo", 4), (FOO_BAR, 3), ("baz", 2), ("qux", 1)])
    eq_(app.pdialog.criteria_list.selected_indexes, [2])


@with_app(app_with_folders)
def test_sort_by_count_keeps_ties_in_folder_order(app):
    app.select_pri_criterion("Folder")
    app.pdialog.sort_criteria(by_count=True, descending=True)
    eq_(shown(app), [(FOO_BAR, 3), ("baz", 2), ("foo", 1), ("qux", 1)])
    app.pdialog.sort_criteria(by_count=True, descending=False)
    eq_(shown(app), [("foo", 1), ("qux", 1), ("baz", 2), (FOO_BAR, 3)])


@with_app(app_with_folders)
def test_sort_by_folder(app):
    app.select_pri_criterion("Folder")
    app.pdialog.sort_criteria(by_count=False, descending=True)
    eq_(shown(app), [("qux", 1), (FOO_BAR, 3), ("foo", 1), ("baz", 2)])
    app.pdialog.sort_criteria(by_count=True, descending=True)
    app.pdialog.sort_criteria(by_count=False, descending=False)
    eq_(shown(app), [("baz", 2), ("foo", 1), (FOO_BAR, 3), ("qux", 1)])


@with_app(app_with_folders)
def test_selecting_the_category_again_gives_its_own_order(app):
    app.select_pri_criterion("Folder")
    app.pdialog.sort_criteria(by_count=True, descending=True)
    app.select_pri_criterion("Kind")
    app.select_pri_criterion("Folder")
    app.pdialog.set_count_files_in_subfolders(True)
    eq_(shown(app), [("baz", 2), ("foo", 4), (FOO_BAR, 3), ("qux", 1)])


@with_app(app_with_folders)
def test_sort_keeps_selection_and_what_it_adds(app):
    app.select_pri_criterion("Folder")
    app.pdialog.criteria_list.select([0, 2])  # baz, foo/bar
    app.pdialog.sort_criteria(by_count=True, descending=False)
    eq_(app.pdialog.criteria_list.selected_indexes, [2, 3])
    app.pdialog.add_selected()
    eq_(app.pdialog.prioritization_list[:], ["Folder (baz)", f"Folder ({FOO_BAR})"])


@with_app(app_with_folders)
def test_sort_without_counts_does_nothing(app):
    app.select_pri_criterion("Size")
    before = app.pdialog.criteria_list[:]
    app.pdialog.sort_criteria(by_count=False, descending=True)
    eq_(app.pdialog.criteria_list[:], before)
