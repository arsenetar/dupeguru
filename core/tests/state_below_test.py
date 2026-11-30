from pathlib import Path

import pytest

from core.directories import Directories, DirectoryState
from core.tests.base import CallLogger, TestApp


@pytest.fixture
def tree(tmp_path):
    for sub in ("a/b/c", "a/d", ".hidden/e"):
        (tmp_path / sub).mkdir(parents=True)
    return tmp_path


def test_set_state_below(tree):
    d = Directories()
    d.add_path(tree)
    assert not d.has_set_state_below(tree)
    d.set_state(tree / "a" / "b" / "c", DirectoryState.REFERENCE)
    assert d.has_set_state_below(tree)
    assert d.has_set_state_below(tree / "a")
    assert d.has_set_state_below(tree / "a" / "b")
    assert not d.has_set_state_below(tree / "a" / "b" / "c")  # itself, not below
    assert not d.has_set_state_below(tree / "a" / "d")


def test_excluded_below(tree):
    d = Directories()
    d.add_path(tree)
    d.set_state(tree / "a" / "d", DirectoryState.EXCLUDED)
    assert d.has_set_state_below(tree / "a")


def test_folders_excluded_by_default_dont_count(tree):
    # get_state() keeps the default exclusion of hidden folders in states
    d = Directories()
    d.add_path(tree)
    assert d.get_state(tree / ".hidden") == DirectoryState.EXCLUDED
    assert Path(tree / ".hidden") in d.states
    assert not d.has_set_state_below(tree)


def test_tree_nodes_follow_state_changes(tree):
    app = TestApp().app
    app.add_directory(str(tree))
    dtree = app.directory_tree
    root = dtree[0]
    assert not root.state_below
    len(root)  # children load when the view asks how many there are
    a = next(node for node in root if node.name == "a")
    len(a)
    d = next(node for node in a if node.name == "d")
    d.state = 2  # Excluded, through the node, as the folder panel sets it
    assert root.state_below and a.state_below
    d.state = 0
    assert not root.state_below and not a.state_below


def test_hidden_folder_excluded_by_hand_shows_at_startup(tree):
    # With an exclude list that has no rule for hidden folders, an Excluded hidden folder was
    # set by hand. The tree is built at load, so the exclude list must be loaded by then: an
    # empty one excludes hidden folders by default, which would hide the state from the tree.
    app = TestApp().app
    app.appdata = str(tree)
    app.exclude_list.add(r"^thumbs\.db$")
    app.exclude_list.mark(r"^thumbs\.db$")
    app.exclude_list.save_to_xml(str(tree / "exclude_list.xml"))
    app.directories.add_path(tree)
    app.directories.set_state(tree / ".hidden", DirectoryState.EXCLUDED)
    app.directories.save_to_file(str(tree / "last_directories.xml"))

    fresh = TestApp().app
    fresh.appdata = str(tree)
    fresh.exclude_list_dialog.exclude_list_table.view = CallLogger()
    fresh.load()
    assert fresh.directory_tree[0].state_below
