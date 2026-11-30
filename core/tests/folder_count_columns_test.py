# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from itertools import combinations

from core.engine import Group, Match
from core.tests.base import NamedObject, TestApp

COUNT = "folder_file_count"
COUNT_SUB = "folder_file_count_subfolders"


def make_group(*files):
    # A file joins a group only when it matches every other file of it.
    group = Group()
    for first, second in combinations(files, 2):
        group.add_match(Match(first, second, 100))
    group.prioritize(files.index)
    return group


def app_with_results():
    # Folder "a" holds 3 files of the results, "a/sub" 2, "b" 1:
    # group 1: a/1 (ref), a/sub/2
    # group 2: b/3 (ref), a/4, a/5, a/sub/6
    app = TestApp()
    files = [
        NamedObject("1", folder="a"),
        NamedObject("2", folder="a/sub"),
        NamedObject("3", folder="b"),
        NamedObject("4", folder="a"),
        NamedObject("5", folder="a"),
        NamedObject("6", folder="a/sub"),
    ]
    app.app.results.groups = [make_group(*files[:2]), make_group(*files[2:])]
    app.rtable.refresh()
    return app, files


def column(app, name):
    return [app.rtable.get_row_value(i, name) for i in range(len(app.rtable))]


def names(app):
    return column(app, "name")


def test_counts_files_in_the_folder_refs_included():
    app, _ = app_with_results()
    assert names(app) == ["1", "2", "3", "4", "5", "6"]
    assert column(app, COUNT) == ["3", "2", "1", "3", "3", "2"]


def test_counts_with_subfolders():
    app, _ = app_with_results()
    assert column(app, COUNT_SUB) == ["5", "2", "1", "5", "5", "2"]


def test_counts_ignore_filters():
    app, _ = app_with_results()
    app.app.apply_filter("1")
    assert names(app) == ["1", "2"]
    assert column(app, COUNT) == ["3", "2"]


def test_counts_follow_removal_from_results():
    app, files = app_with_results()
    column(app, COUNT)  # builds the counts
    app.app.results.remove_duplicates([files[4]])
    app.rtable.refresh()
    assert names(app) == ["1", "2", "3", "4", "6"]
    assert column(app, COUNT) == ["2", "2", "1", "2", "2"]
    assert column(app, COUNT_SUB) == ["4", "2", "1", "4", "2"]


def test_counts_follow_new_results():
    app, files = app_with_results()
    column(app, COUNT)
    app.app.results.groups = [make_group(files[0], files[3])]
    app.rtable.refresh()
    assert column(app, COUNT) == ["2", "2"]


def test_sort_groups_by_the_refs_count():
    app, _ = app_with_results()
    app.rtable.sort(COUNT, True)
    assert names(app)[0] == "3"  # b holds 1 file, a 3
    app.rtable.sort(COUNT, False)
    assert names(app)[0] == "1"


def test_sort_dupes_by_count():
    app, _ = app_with_results()
    app.rtable.power_marker = True
    app.rtable.sort(COUNT, True)
    assert column(app, COUNT) == ["2", "2", "3", "3"]
    app.rtable.sort(COUNT_SUB, False)
    assert column(app, COUNT_SUB) == ["5", "5", "2", "2"]


def test_sort_dupes_by_count_delta_puts_counts_unlike_the_refs_first():
    app, _ = app_with_results()
    app.rtable.power_marker = True
    app.rtable.delta_values = True
    app.rtable.sort(COUNT, True)
    # Every dupe's count differs from its ref's here, so they come in count order.
    assert names(app) == ["2", "6", "4", "5"]


def test_sort_dupes_by_count_delta_same_count_last():
    app = TestApp()
    # Folder "x" holds 1 file, "y" 3, "z" 2.
    app.app.results.groups = [
        make_group(NamedObject("r", folder="x"), NamedObject("d", folder="y")),
        make_group(NamedObject("s", folder="y"), NamedObject("t", folder="y")),
        make_group(NamedObject("u", folder="z"), NamedObject("v", folder="z")),
    ]
    app.rtable.power_marker = True
    app.rtable.delta_values = True
    app.rtable.sort(COUNT, True)
    # "d" (3) differs from its ref (1) and comes first, though "v" (2) has the lowest count.
    assert names(app) == ["d", "v", "t"]


def test_delta_flag_when_count_differs_from_the_refs():
    app, _ = app_with_results()
    app.rtable.delta_values = True
    # Rows: 1 (ref), 2, 3 (ref), 4, 5, 6
    assert app.rtable[1].is_cell_delta(COUNT)
    assert app.rtable[3].is_cell_delta(COUNT)
    assert not app.rtable[0].is_cell_delta(COUNT)


def test_no_delta_flag_when_count_matches_the_refs():
    app, files = app_with_results()
    app.app.results.groups = [make_group(files[0], files[3])]
    app.rtable.refresh()
    app.rtable.delta_values = True
    assert not app.rtable[1].is_cell_delta(COUNT)
