# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License for more details.

"""Tests for configuring and building external-tool commands."""

from pathlib import Path

import pytest

from dupeguru.core.external_tools import (
    ExternalTool,
    ExternalToolError,
    build_terminal_invocation,
    build_tool_command,
    file_context,
    is_text_file,
    load_diff_tool,
    load_tools,
    resolve_diff_tool,
    save_diff_tool,
    save_tools,
    unknown_placeholders,
)


class FakeStore:
    def __init__(self):
        self.values = {}
        self.synced = False

    def value(self, key, default=None):
        return self.values.get(key, default)

    def setValue(self, key, value):
        self.values[key] = value

    def remove(self, key):
        self.values.pop(key, None)

    def sync(self):
        self.synced = True


PICKED_PATH = Path("/photos/picked name.txt")
REFERENCE_PATH = Path("/refs/reference.txt")


def make_context(**kwargs):
    return file_context(PICKED_PATH, REFERENCE_PATH, **kwargs)


def test_build_tool_command_expands_placeholders():
    tool = ExternalTool("Kate", "kate %d/%f")
    assert build_tool_command(tool, make_context()) == ["kate", f"{PICKED_PATH.parent}/{PICKED_PATH.name}"]


def test_build_tool_command_splits_before_expanding():
    tool = ExternalTool("Meld", "meld %A %a")
    assert build_tool_command(tool, make_context()) == ["meld", str(REFERENCE_PATH), str(PICKED_PATH)]


def test_build_tool_command_options_and_literal_percent():
    tool = ExternalTool("Echo", "echo %O %% %T", options="--one --two")
    assert build_tool_command(tool, make_context(tool_name="Echo")) == ["echo", "--one", "--two", "%", "Echo"]


def test_build_tool_command_drops_empty_placeholder_arguments():
    tool = ExternalTool("Echo", "echo %x %f")
    context = file_context("/photos/noext", "/refs/noext")
    assert build_tool_command(tool, context) == ["echo", "noext"]


def test_build_tool_command_stem_and_directories():
    tool = ExternalTool("Echo", "echo %b %B %d %D")
    assert build_tool_command(tool, make_context()) == [
        "echo",
        "picked name",
        "reference",
        str(PICKED_PATH.parent),
        str(REFERENCE_PATH.parent),
    ]


def test_unknown_placeholders():
    assert unknown_placeholders("kate %d/%f %Z %%") == {"%Z"}
    assert unknown_placeholders("kate %a") == set()


def test_build_tool_command_errors_empty():
    tool = ExternalTool("Empty", "")
    context = make_context()
    with pytest.raises(ExternalToolError):
        build_tool_command(tool, context)


def test_build_tool_command_errors_unterminated():
    tool = ExternalTool("Broken", 'echo "unterminated')
    context = make_context()
    with pytest.raises(ExternalToolError):
        build_tool_command(tool, context)


def test_save_and_load_tools_roundtrip():
    store = FakeStore()
    tools = [
        ExternalTool("Kate", "kate %d/%f"),
        ExternalTool("Meld", "meld %A %a", options="-- diff", enabled=False),
        ExternalTool("Term", "vim %a", terminal=True),
        ExternalTool("Show", "sha256sum %a", console=True),
    ]
    save_tools(tools, store)
    assert store.synced is True
    assert load_tools(store) == [
        ExternalTool("Kate", "kate %d/%f"),
        ExternalTool("Meld", "meld %A %a", options="-- diff", enabled=False),
        ExternalTool("Term", "vim %a", terminal=True),
        ExternalTool("Show", "sha256sum %a", console=True),
    ]

    # Shrinking the list removes stale keys beyond the new count.
    save_tools(tools[:1], store)
    assert load_tools(store) == tools[:1]
    assert "tools/external/2/name" not in store.values


def test_load_tools_skips_incomplete_entries():
    store = FakeStore()
    store.setValue("tools/external/count", 3)
    store.setValue("tools/external/1/name", "Kate")
    store.setValue("tools/external/1/command", "kate %a")
    store.setValue("tools/external/2/name", "NoCommand")
    store.setValue("tools/external/3/name", "Meld")
    store.setValue("tools/external/3/command", "meld %a")
    store.setValue("tools/external/3/enabled", "false")
    loaded = load_tools(store)
    assert [tool.name for tool in loaded] == ["Kate", "Meld"]
    assert loaded[1].enabled is False


def test_diff_tool_save_load_roundtrip():
    store = FakeStore()
    tool = ExternalTool(name="Diff Tool", command="meld %A %a", terminal=True, is_diff=True)
    save_diff_tool(tool, store)
    loaded = load_diff_tool(store)
    assert loaded.name == "Diff Tool"
    assert loaded.command == "meld %A %a"
    assert loaded.terminal is True
    assert loaded.is_diff is True
    # The legacy key is kept in step.
    assert store.values["tools/diff-command"] == "meld %A %a"


def test_load_diff_tool_defaults_and_legacy_key():
    store = FakeStore()
    loaded = load_diff_tool(store)
    assert loaded.name == "Diff Tool"
    assert loaded.command == ""
    assert loaded.enabled is True
    assert loaded.is_diff is True

    store.setValue("tools/diff-command", "kdiff3 %a %A")
    assert load_diff_tool(store).command == "kdiff3 %a %A"


def test_resolve_diff_tool():
    def config(values):
        return lambda key: values.get(key)

    def finder(found):
        return lambda name: found.get(name)

    # Configured guitool with a path override wins.
    values = {"diff.guitool": "custom", "difftool.custom.path": "/opt/custom-diff"}
    assert resolve_diff_tool(config(values), finder({})) == "/opt/custom-diff"
    # Candidates are tried in order meld, kdiff3, kompare, vimdiff.
    assert resolve_diff_tool(config({}), finder({"kdiff3": "/usr/bin/kdiff3"})) == "/usr/bin/kdiff3"
    assert resolve_diff_tool(config({}), finder({})) is None


def test_build_terminal_invocation_keeps_terminal_open(monkeypatch):
    def fake_which(name):
        if name == "sh":
            return "/bin/sh"
        if name == "xterm":
            return "/usr/bin/xterm"
        return None

    monkeypatch.setattr("shutil.which", fake_which)
    invocation = build_terminal_invocation(["sha256sum", "/tmp/a b.txt"])
    assert invocation[:2] == ["/usr/bin/xterm", "-e"]
    assert invocation[2:4] == ["/bin/sh", "-c"]
    command = invocation[-1]
    assert "sha256sum '/tmp/a b.txt'" in command
    assert "read _;" in command
    assert "Press Enter to close" in command
    assert "exit $status" in command

    monkeypatch.setattr("shutil.which", lambda name: None)
    assert build_terminal_invocation(["sha256sum", "/tmp/a"]) is None


def test_is_text_file(tmp_path):
    text = tmp_path / "notes.txt"
    text.write_bytes("héllo\nworld\n".encode("utf-8"))
    assert is_text_file(text) is True

    latin1 = tmp_path / "latin1.txt"
    latin1.write_bytes("café au lait\n".encode("latin-1"))
    assert is_text_file(latin1) is True

    binary = tmp_path / "data.bin"
    binary.write_bytes(b"\x00\x01\x02\x03")
    assert is_text_file(binary) is False

    empty = tmp_path / "empty.txt"
    empty.write_bytes(b"")
    assert is_text_file(empty) is True

    assert is_text_file(tmp_path / "missing.txt") is False
