import pytest

pytest.importorskip("PyQt5.QtWidgets")  # the Linux CI installs no PyQt5

from PyQt5.QtWidgets import QAction, QApplication  # noqa: E402

from qt import shortcuts  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    # Held for the module: an application nothing refers to is collected, and the actions with it
    return QApplication.instance() or QApplication([])


@pytest.fixture
def registry(qapp, monkeypatch):
    monkeypatch.setattr(shortcuts, "_shortcuts", {})
    monkeypatch.setattr(shortcuts, "_actions", {})
    monkeypatch.setattr(shortcuts, "_overrides", {})
    actions = {}
    for name, text, default in [("actionDelete", "&Delete Marked", "Del"), ("actionLoad", "Load...", "Ctrl+L")]:
        action = QAction()
        action.setShortcut(shortcuts.register(name, text, default, action))
        actions[name] = action
    return actions


def test_lists_actions_by_text(registry):
    eq = [(s.name, s.text, s.default) for s in shortcuts.all_shortcuts()]
    assert eq == [("actionDelete", "Delete Marked", "Del"), ("actionLoad", "Load...", "Ctrl+L")]


def test_overrides_keep_only_changes_and_apply_live(registry):
    shortcuts.set_overrides({"actionDelete": "Delete", "actionLoad": "Ctrl+Shift+L"})
    assert shortcuts.overrides() == {"actionLoad": "Ctrl+Shift+L"}  # "Delete" is the default, "Del"
    assert registry["actionLoad"].shortcut().toString() == "Ctrl+Shift+L"
    shortcuts.set_overrides({})
    assert registry["actionLoad"].shortcut().toString() == "Ctrl+L"


def test_new_actions_get_the_override(registry):
    shortcuts.set_overrides({"actionLoad": ""})  # no shortcut
    assert shortcuts.register("actionLoad", "Load...", "Ctrl+L", QAction()) == ""


def test_conflicts(registry):
    assert shortcuts.conflicts({"actionDelete": "Ctrl+L", "actionLoad": "Ctrl+L"}) == {
        "Ctrl+L": ["Delete Marked", "Load..."]
    }
    assert shortcuts.conflicts({"actionDelete": "", "actionLoad": ""}) == {}


def test_pref_round_trip():
    values = {"actionLoad": "Ctrl+Shift+L", "actionDelete": ""}
    assert shortcuts.from_pref(shortcuts.to_pref(values)) == values
    # QSettings reads a list of one back as that one string
    assert shortcuts.from_pref("actionLoad=Ctrl+Shift+L") == {"actionLoad": "Ctrl+Shift+L"}
    assert shortcuts.from_pref(None) == {}
