# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import os
import sys
from pathlib import Path

from pytest import mark, skip

from core.directories import Directories
from core.fs import File
from core.links import HARD_LINK, LINKED_FOLDER, SYMLINK_TARGET, LinkInspector, hard_link_names


class Group(list):
    """The part of core.engine.Group the inspector uses: its files, in order."""


def make_file(path: Path, content: bytes = b"content") -> File:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return File(path)


def make_folder_link(link: Path, target: Path) -> None:
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def make_file_symlink(link: Path, target: Path) -> None:
    try:
        os.symlink(target, link)
    except OSError:
        skip("this account can't create symlinks")


def test_plain_file_has_no_mark(tmp_path):
    file = make_file(tmp_path / "a.txt")
    assert LinkInspector().mark(Group([file]), file) is None


def test_hard_links_in_one_group_share_a_pair(tmp_path):
    first = make_file(tmp_path / "a.txt")
    os.link(first.path, tmp_path / "b.txt")
    second = File(tmp_path / "b.txt")
    group = Group([first, second])
    inspector = LinkInspector()
    marks = [inspector.mark(group, f) for f in group]
    assert [(m.kind, m.pair) for m in marks] == [(HARD_LINK, 0), (HARD_LINK, 0)]
    assert str(second.path) in marks[0].tooltip
    assert "2 names" in marks[0].tooltip


def test_pairs_are_numbered_in_the_group_order(tmp_path):
    plain = make_file(tmp_path / "plain.txt")
    b1 = make_file(tmp_path / "b1.txt")
    a1 = make_file(tmp_path / "a1.txt")
    os.link(a1.path, tmp_path / "a2.txt")
    os.link(b1.path, tmp_path / "b2.txt")
    group = Group([plain, b1, a1, File(tmp_path / "a2.txt"), File(tmp_path / "b2.txt")])
    inspector = LinkInspector()
    marks = [inspector.mark(group, f) for f in group]
    assert marks[0] is None
    assert [m.pair for m in marks[1:]] == [0, 1, 1, 0]


def test_hard_link_whose_other_names_are_outside_the_group(tmp_path):
    file = make_file(tmp_path / "a.txt")
    os.link(file.path, tmp_path / "elsewhere.txt")
    mark = LinkInspector().mark(Group([file]), file)
    assert (mark.kind, mark.pair) == (HARD_LINK, None)
    if sys.platform == "win32":
        assert str(tmp_path / "elsewhere.txt") in mark.tooltip
        # Its own name isn't one of its other names.
        assert str(file.path) not in mark.tooltip


@mark.skipif(sys.platform != "win32", reason="only Windows lists a file's names")
def test_hard_link_names_lists_every_name(tmp_path):
    file = make_file(tmp_path / "a.txt")
    os.link(file.path, tmp_path / "b.txt")
    names = {os.path.normcase(n) for n in hard_link_names(str(file.path))}
    assert names == {os.path.normcase(str(tmp_path / "a.txt")), os.path.normcase(str(tmp_path / "b.txt"))}


def test_file_under_a_linked_folder(tmp_path):
    make_file(tmp_path / "real" / "a.txt")
    make_folder_link(tmp_path / "link", tmp_path / "real")
    file = File(tmp_path / "link" / "a.txt")
    mark = LinkInspector().mark(Group([file]), file)
    assert (mark.kind, mark.pair) == (LINKED_FOLDER, None)
    assert str(tmp_path / "link") in mark.tooltip


def test_same_file_listed_directly_and_through_a_linked_folder(tmp_path):
    direct = make_file(tmp_path / "real" / "a.txt")
    make_folder_link(tmp_path / "link", tmp_path / "real")
    through = File(tmp_path / "link" / "a.txt")
    group = Group([direct, through])
    inspector = LinkInspector()
    marks = [inspector.mark(group, f) for f in group]
    assert [(m.kind, m.pair) for m in marks] == [(LINKED_FOLDER, 0), (LINKED_FOLDER, 0)]
    assert str(through.path) in marks[0].tooltip


def test_scan_records_symlinks_and_their_targets_are_marked(tmp_path):
    target = make_file(tmp_path / "scanned" / "a.txt")
    make_file_symlink(tmp_path / "scanned" / "to a.txt", target.path)
    directories = Directories()
    directories.add_path(tmp_path / "scanned")
    files = list(directories.get_files())
    # The scan still leaves the symlink itself out.
    assert [f.path.name for f in files] == ["a.txt"]
    inspector = LinkInspector()
    inspector.symlinks = directories.symlinks
    mark = inspector.mark(Group(files), files[0])
    assert (mark.kind, mark.pair) == (SYMLINK_TARGET, None)
    assert str(tmp_path / "scanned" / "to a.txt") in mark.tooltip


def test_each_scan_starts_its_symlinks_over(tmp_path):
    target = make_file(tmp_path / "scanned" / "a.txt")
    make_file_symlink(tmp_path / "scanned" / "to a.txt", target.path)
    directories = Directories()
    directories.add_path(tmp_path / "scanned")
    list(directories.get_files())
    os.remove(tmp_path / "scanned" / "to a.txt")
    list(directories.get_files())
    assert directories.symlinks == {}


def test_clear_reads_the_files_again(tmp_path):
    file = make_file(tmp_path / "a.txt")
    os.link(file.path, tmp_path / "b.txt")
    group = Group([file])
    inspector = LinkInspector()
    assert inspector.mark(group, file) is not None
    os.remove(tmp_path / "b.txt")
    # What was read is kept until cleared.
    assert inspector.mark(group, file) is not None
    inspector.clear()
    assert inspector.mark(group, file) is None


def test_missing_file_has_no_mark(tmp_path):
    file = make_file(tmp_path / "a.txt")
    os.remove(file.path)
    assert LinkInspector().mark(Group([file]), file) is None
