# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

"""Keyboard shortcuts the user can change.

Every action made by :func:`qt.util.create_actions` is registered here under its attribute
name, with its menu text and default shortcut, so that the Keyboard Shortcuts dialog can list
all of them. The user's choices are kept in the preferences as overrides of the defaults, and
apply to the actions that exist when they change and to those made afterwards: the results
window, for one, is made again for each scan.
"""

import weakref
from typing import Dict, List, NamedTuple

from PyQt5.QtGui import QKeySequence


class Shortcut(NamedTuple):
    name: str
    text: str  # as in the menu, without its & accelerator
    default: str


_shortcuts: Dict[str, Shortcut] = {}
_actions: Dict[str, "weakref.WeakSet"] = {}
_overrides: Dict[str, str] = {}


def register(name: str, text: str, default: str, action) -> str:
    """Note ``action`` as ``name`` and return the shortcut it should have."""
    if name not in _shortcuts:
        _shortcuts[name] = Shortcut(name, text.replace("&", ""), default)
    _actions.setdefault(name, weakref.WeakSet()).add(action)
    return _overrides.get(name, default)


def all_shortcuts() -> List[Shortcut]:
    return sorted(_shortcuts.values(), key=lambda s: s.text.lower())


def current(name: str) -> str:
    return _overrides.get(name, _shortcuts[name].default if name in _shortcuts else "")


def overrides() -> Dict[str, str]:
    return dict(_overrides)


def set_overrides(new: Dict[str, str]) -> None:
    """Replace the user's choices, keeping only those that differ from the default, and apply
    them to the live actions."""
    _overrides.clear()
    for name, keys in new.items():
        if name not in _shortcuts or not same_keys(keys, _shortcuts[name].default):
            _overrides[name] = keys
    for name, actions in _actions.items():
        for action in list(actions):
            try:
                action.setShortcut(QKeySequence(current(name)))
            except RuntimeError:
                pass  # its window was closed and deleted on the C++ side


def declare(window_class, app) -> None:
    """Register the actions of a window that doesn't exist yet, such as the results window,
    which is made for the first scan, so that the dialog lists them from the start.

    Runs the class's ``_setupActions`` on a stand-in whose missing attributes are no-ops: it
    only needs the names, texts and shortcuts that create_actions registers. The stand-in's
    actions go with it.
    """
    from PyQt5.QtCore import QObject

    class StandIn(QObject):
        def __getattr__(self, name):
            return lambda *args, **kwargs: None

    stand_in = StandIn()
    stand_in.app = app
    stand_in.specific_actions = set()
    window_class._setupActions(stand_in)
    stand_in.deleteLater()


def same_keys(a: str, b: str) -> bool:
    # A default is written as in the source ("Del"), a choice as QKeySequence prints it back
    return QKeySequence(a or "") == QKeySequence(b or "")


def conflicts(chosen: Dict[str, str]) -> Dict[str, List[str]]:
    """Shortcuts given to more than one action in ``chosen``, with the actions' texts."""
    by_keys: Dict[str, List[str]] = {}
    for name, keys in chosen.items():
        if keys:
            text = _shortcuts[name].text if name in _shortcuts else name
            by_keys.setdefault(QKeySequence(keys).toString(), []).append(text)
    return {keys: texts for keys, texts in by_keys.items() if len(texts) > 1}


def to_pref(values: Dict[str, str]) -> List[str]:
    # A list of "name=keys" strings, which QSettings stores as plainly as it stores any list
    return [f"{name}={keys}" for name, keys in sorted(values.items())]


def from_pref(value) -> Dict[str, str]:
    if isinstance(value, str):
        value = [value]  # QSettings reads a list of one back as that one string
    result = {}
    for item in value or []:
        name, sep, keys = str(item).partition("=")
        if sep:
            result[name] = keys
    return result
