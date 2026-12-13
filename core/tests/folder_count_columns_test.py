# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from itertools import combinations
from pathlib import Path

from core import results as results_module
from core.app import DestType, JobType, share_percent
from core.engine import Group, Match
from core.tests.base import CallLogger, NamedObject, TestApp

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


def app_with_files_on_disk(tmp_path):
    # On disk: "a" holds 1, 4, x, y (4 files) and "a/sub" 2, z (2 files); "b" holds 3.
    # In the results: a/1, a/4 and a/sub/2, so "a" counts 2 / 4, and 3 / 6 with subfolders.
    for relpath in ("a/1", "a/4", "a/x", "a/y", "a/sub/2", "a/sub/z", "b/3"):
        path = tmp_path.joinpath(relpath)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
    app = TestApp()
    files = [
        NamedObject("1", folder=str(tmp_path / "a")),
        NamedObject("2", folder=str(tmp_path / "a" / "sub")),
        NamedObject("3", folder=str(tmp_path / "b")),
        NamedObject("4", folder=str(tmp_path / "a")),
    ]
    app.app.results.groups = [make_group(*files[:2]), make_group(*files[2:])]
    show_count_columns(app, True)
    app.rtable.refresh()
    return app, files


def show_count_columns(app, visible):
    columns = app.rtable._columns
    if columns.view is None:
        columns.view = CallLogger()
    columns.set_column_visible(COUNT, visible)
    columns.set_column_visible(COUNT_SUB, visible)


def test_shown_columns_count_the_files_on_disk_too(tmp_path):
    app, _ = app_with_files_on_disk(tmp_path)
    assert names(app) == ["1", "2", "3", "4"]
    assert column(app, COUNT) == ["2 / 4", "1 / 2", "1 / 1", "2 / 4"]
    assert column(app, COUNT_SUB) == ["3 / 6", "1 / 2", "1 / 1", "3 / 6"]


def test_hidden_columns_list_no_folder(tmp_path, monkeypatch):
    app, _ = app_with_files_on_disk(tmp_path)
    show_count_columns(app, False)
    app.app.results.groups = list(app.app.results.groups)  # drops the folders listed so far

    def scandir(path):
        raise AssertionError("listed {}".format(path))

    monkeypatch.setattr(results_module.os, "scandir", scandir)
    app.rtable.refresh()
    assert column(app, COUNT) == ["2", "1", "1", "2"]
    app.rtable.sort(COUNT_SUB, True)


def test_unreadable_folder_shows_a_question_mark(tmp_path):
    app, files = app_with_files_on_disk(tmp_path)
    app.app.results.groups = [make_group(NamedObject("q", folder=str(tmp_path / "gone")), files[0])]
    app.rtable.refresh()
    # Only a/1 of "a" is left in the results.
    assert column(app, COUNT) == ["1 / ?", "1 / 4"]


def record_reads(monkeypatch):
    """The folders read from disk from now on."""
    reads = []
    scandir = results_module.os.scandir

    def recording_scandir(path):
        reads.append(Path(path).name)
        return scandir(path)

    monkeypatch.setattr(results_module.os, "scandir", recording_scandir)
    return reads


def test_removal_from_results_reads_no_folder_again(tmp_path, monkeypatch):
    app, files = app_with_files_on_disk(tmp_path)
    column(app, COUNT)
    reads = record_reads(monkeypatch)
    app.app.results.remove_duplicates([files[3]])
    app.rtable.refresh()
    # Group 3-4 is gone with 4, which is still on disk.
    assert column(app, COUNT) == ["1 / 4", "1 / 2"]
    assert reads == []


def test_delete_reads_only_the_folders_it_changed(tmp_path, monkeypatch):
    app, files = app_with_files_on_disk(tmp_path)
    column(app, COUNT)
    reads = record_reads(monkeypatch)
    app.app._do_delete_dupe(files[3], False, False, True)
    app.app.results.remove_duplicates([files[3]])
    app.app._job_completed(JobType.DELETE)
    assert column(app, COUNT) == ["1 / 3", "1 / 2"]
    assert reads == ["a"]


def test_move_reads_the_source_and_destination_folders_again(tmp_path, monkeypatch):
    app, files = app_with_files_on_disk(tmp_path)
    column(app, COUNT_SUB)
    reads = record_reads(monkeypatch)
    app.app.copy_or_move(files[3], False, str(tmp_path / "b"), DestType.DIRECT)
    app.app.results.remove_duplicates([files[3]])
    app.app._job_completed(JobType.MOVE)
    # "a" holds 5 files with "a/sub", one fewer; "b" gained 4 but its group is gone with it.
    assert column(app, COUNT_SUB) == ["2 / 5", "1 / 2"]
    assert sorted(reads) == ["a"]  # "b" isn't shown any more, so it isn't read


def test_copy_reads_the_destination_folder_again(tmp_path, monkeypatch):
    app, files = app_with_files_on_disk(tmp_path)
    column(app, COUNT)
    reads = record_reads(monkeypatch)
    app.app.copy_or_move(files[2], True, str(tmp_path / "a"), DestType.DIRECT)
    app.app._job_completed(JobType.COPY)
    # 3 was copied from "b" into "a"; the rows show the new count without a new scan.
    assert column(app, COUNT) == ["2 / 5", "1 / 2", "1 / 1", "2 / 5"]
    assert reads == ["a"]


def test_a_folder_created_by_a_copy_counts_in_the_folders_above(tmp_path):
    app, files = app_with_files_on_disk(tmp_path)
    column(app, COUNT_SUB)
    app.app.copy_or_move(files[2], True, str(tmp_path / "a" / "new"), DestType.DIRECT)
    app.app._job_completed(JobType.COPY)
    # "a" lists "new" as a subfolder only once it is read again.
    assert column(app, COUNT_SUB) == ["3 / 7", "1 / 2", "1 / 1", "3 / 7"]


def test_percentages(tmp_path):
    app, _ = app_with_files_on_disk(tmp_path)
    app.rtable.folder_count_percentages = True
    assert column(app, COUNT) == ["50% (2/4)", "50% (1/2)", "100% (1/1)", "50% (2/4)"]


def test_percentages_keep_0_and_100_for_none_and_all():
    parts = (0, 1, 2, 3, 197, 198, 199, 200)
    assert [share_percent(part, 200) for part in parts] == [0, 1, 1, 2, 98, 99, 99, 100]
    assert share_percent(1, 300) == 1
    assert share_percent(299, 300) == 99


def test_cells_show_100_percent_only_for_all(tmp_path, monkeypatch):
    app, _ = app_with_files_on_disk(tmp_path)
    app.rtable.folder_count_percentages = True
    monkeypatch.setattr(app.app.results, "folder_file_count", lambda file, include_subfolders: 199)
    monkeypatch.setattr(app.app.results, "folder_disk_file_count", lambda file, include_subfolders: 200)
    app.rtable.refresh()
    assert column(app, COUNT)[0] == "99% (199/200)"


def test_sort_by_results_count_then_total_without_percentages(tmp_path):
    app, files = app_with_files_on_disk(tmp_path)
    # Dupes: 2 in a/sub (1 / 2) and 3 in b (1 / 1); equal results counts, so by the total.
    app.app.results.groups = [make_group(files[0], files[1]), make_group(files[3], files[2])]
    app.rtable.power_marker = True
    app.rtable.sort(COUNT, True)
    assert names(app) == ["3", "2"]


def test_percentages_sort_by_the_share(tmp_path):
    app, files = app_with_files_on_disk(tmp_path)
    app.app.results.groups = [make_group(files[0], files[1]), make_group(files[3], files[2])]
    app.rtable.power_marker = True
    app.rtable.sort(COUNT, False)
    assert names(app) == ["2", "3"]  # 1 / 2 above 1 / 1
    app.rtable.folder_count_percentages = True  # sorts again, by the share
    assert names(app) == ["3", "2"]  # 100% above 50%
