# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License for more details.

"""External tools that can be run on result files.

Adapted from qpy-rsync's external tools: a tool is a command with
placeholders describing the selected file (picked) and its group
reference (other), so one command works for every row::

    kate %d/%f
    meld %A %a
    sha256sum %a

The command is split into words first and the placeholders are filled in
afterwards, so a path with a space stays one argument. Tools are stored
as flat QSettings keys: ``tools/external/count`` gives N, and tool i
(1-based) uses ``tools/external/i/<field>``.
"""

import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Protocol

# Every placeholder a command may use, with the text the editor shows.
# "Picked" is the selected file, "other" is its group reference.
PLACEHOLDER_HELP: tuple[tuple[str, str], ...] = (
    ("%a", "the full path of the selected file"),
    ("%f", "the file name of the selected file"),
    ("%x", "the extension of that file name"),
    ("%b", "that file name without its extension"),
    ("%d", "the directory of the selected file"),
    ("%A", "the full path of the reference file"),
    ("%F", "the file name of the reference file"),
    ("%X", "the extension of that file name"),
    ("%B", "that file name without its extension"),
    ("%D", "the directory of the reference file"),
    ("%T", "the name of the tool"),
    ("%O", "the options of the tool"),
    ("%%", "a literal %"),
)

_PLACEHOLDER = re.compile(r"%([%A-Za-z])")
_KNOWN = {name[1:] for name, _text in PLACEHOLDER_HELP if name != "%%"}

DIFF_TOOL_NAME = "Diff Tool"

TOOLS_KEY = "tools/external"
TOOLS_COUNT_KEY = f"{TOOLS_KEY}/count"
TOOL_FIELDS = ("name", "command", "options", "enabled", "terminal", "console")
DIFF_TOOL_PREFIX = "tools/diff"
DIFF_COMMAND_KEY = "tools/diff-command"


class SettingsStore(Protocol):
    """The part of QSettings used for tool storage."""

    def value(self, key: str, default: object = None) -> object: ...

    def setValue(self, key: str, value: object) -> None: ...

    def remove(self, key: str) -> None: ...

    def sync(self) -> None: ...


def _tool_key(index: int, field: str) -> str:
    return f"{TOOLS_KEY}/{index}/{field}"


def _as_bool(value: object) -> bool:
    """Read a plain boolean, including one hand-edited in the INI file."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _tool_count(settings: SettingsStore) -> int:
    """The remembered number of tools, or 0 when it is missing or invalid."""
    try:
        count = int(str(settings.value(TOOLS_COUNT_KEY, 0)))
    except (TypeError, ValueError):
        return 0
    return max(0, min(count, 1000))


class ExternalToolError(ValueError):
    """A tool command that cannot be used."""


@dataclass(slots=True, frozen=True)
class ExternalTool:
    """A tool the user can run on a result file."""

    name: str
    command: str
    options: str = ""
    enabled: bool = True
    # Run the tool inside a system terminal emulator (kept open after the
    # command finishes) instead of detached with no console.
    terminal: bool = False
    # Show the command's output in a dupeGuru console text box.
    console: bool = False
    # The fixed first row of the Tools list (the diff tool). Stored
    # separately under ``tools/diff/*`` and never part of the external
    # list; an empty command means auto-detect.
    is_diff: bool = False

    def __post_init__(self):
        if self.console and self.terminal:
            object.__setattr__(self, "terminal", False)

    @property
    def run_mode(self) -> str:
        if self.console:
            return "console"
        if self.terminal:
            return "terminal"
        return "detached"


@dataclass(slots=True, frozen=True)
class ToolContext:
    """The selected file and its group reference a tool runs on."""

    picked_full_path: str
    picked_directory: str
    picked_name: str
    other_full_path: str
    other_directory: str
    other_name: str
    tool_name: str = ""
    options: str = ""


def file_context(picked_path, other_path, tool_name="", options=""):
    """Build the context for a (selected, reference) path pair."""
    picked = Path(picked_path)
    other = Path(other_path)
    return ToolContext(
        picked_full_path=str(picked),
        picked_directory=str(picked.parent),
        picked_name=picked.name,
        other_full_path=str(other),
        other_directory=str(other.parent),
        other_name=other.name,
        tool_name=tool_name,
        options=options,
    )


def split_name(name: str) -> tuple[str, str]:
    """The stem of a file name and its extension, without the dot."""
    stem, dot, extension = name.rpartition(".")
    if not dot or not stem:
        return name, ""
    return stem, extension


def placeholder_values(tool: ExternalTool, context: ToolContext) -> dict[str, str]:
    """The value of every placeholder for one file pair."""
    picked_stem, picked_extension = split_name(context.picked_name)
    other_stem, other_extension = split_name(context.other_name)
    return {
        "a": context.picked_full_path,
        "f": context.picked_name,
        "x": picked_extension,
        "b": picked_stem,
        "d": context.picked_directory,
        "A": context.other_full_path,
        "F": context.other_name,
        "X": other_extension,
        "B": other_stem,
        "D": context.other_directory,
        "T": tool.name,
        "O": tool.options,
    }


def expand_placeholders(text: str, values: Mapping[str, str]) -> str:
    """Fill the placeholders of a text in."""

    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key == "%":
            return "%"
        return values.get(key, match.group(0))

    return _PLACEHOLDER.sub(replace, text)


def unknown_placeholders(text: str) -> set[str]:
    """The placeholders of a text that the tool does not know."""
    found: set[str] = set()
    for match in _PLACEHOLDER.finditer(text):
        key = match.group(1)
        if key != "%" and key not in _KNOWN:
            found.add(match.group(0))
    return found


def build_tool_command(tool: ExternalTool, context: ToolContext) -> list[str]:
    """The argument vector of a tool for one file."""
    values = placeholder_values(tool, context)
    try:
        parts = shlex.split(tool.command)
    except ValueError as exc:
        raise ExternalToolError(f"The command of {tool.name} is not a valid command line: {exc}") from exc
    if not parts:
        raise ExternalToolError(f"The command of {tool.name} is empty.")
    argv: list[str] = []
    for part in parts:
        expanded = expand_placeholders(part, values)
        if not expanded and part:
            # A placeholder without a value leaves nothing behind, so the
            # argument disappears instead of turning into an empty one.
            continue
        if "%O" in part:
            # The options may carry several words.
            try:
                argv.extend(shlex.split(expanded))
            except ValueError as exc:
                raise ExternalToolError(f"The options of {tool.name} are not a valid command line: {exc}") from exc
            continue
        argv.append(expanded)
    if not argv:
        raise ExternalToolError(f"The command of {tool.name} is empty.")
    return argv


def load_tools(settings: SettingsStore) -> list[ExternalTool]:
    """The tools the user configured, read from flat plain INI keys."""
    tools: list[ExternalTool] = []
    for index in range(1, _tool_count(settings) + 1):
        name = str(settings.value(_tool_key(index, "name"), "") or "").strip()
        command = str(settings.value(_tool_key(index, "command"), "") or "").strip()
        if not name or not command:
            # A missing or incomplete entry is skipped, so a removed tool
            # does not shift the tools that come after it.
            continue
        tools.append(
            ExternalTool(
                name=name,
                command=command,
                options=str(settings.value(_tool_key(index, "options"), "") or ""),
                enabled=_as_bool(settings.value(_tool_key(index, "enabled"), True)),
                terminal=_as_bool(settings.value(_tool_key(index, "terminal"), False)),
                console=_as_bool(settings.value(_tool_key(index, "console"), False)),
            )
        )
    return tools


def save_tools(tools: list[ExternalTool], settings: SettingsStore) -> None:
    """Remember the tools as flat, plain INI keys."""
    # Drop the fields of tools that no longer exist so the file stays tidy
    # even though only the first ``count`` entries are read back.
    for index in range(len(tools) + 1, _tool_count(settings) + 1):
        for field in TOOL_FIELDS:
            settings.remove(_tool_key(index, field))
    settings.setValue(TOOLS_COUNT_KEY, len(tools))
    for index, tool in enumerate(tools, 1):
        settings.setValue(_tool_key(index, "name"), tool.name)
        settings.setValue(_tool_key(index, "command"), tool.command)
        settings.setValue(_tool_key(index, "options"), tool.options)
        settings.setValue(_tool_key(index, "enabled"), tool.enabled)
        settings.setValue(_tool_key(index, "terminal"), tool.terminal)
        settings.setValue(_tool_key(index, "console"), tool.console)
    settings.sync()


def _diff_key(field: str) -> str:
    return f"{DIFF_TOOL_PREFIX}/{field}"


def load_diff_tool(settings: SettingsStore) -> ExternalTool:
    """The fixed diff tool, read from ``tools/diff/*``."""
    name = str(settings.value(_diff_key("name"), DIFF_TOOL_NAME) or "").strip()
    if not name:
        name = DIFF_TOOL_NAME
    # Older versions kept only the command under tools/diff-command.
    command = str(settings.value(_diff_key("command"), settings.value(DIFF_COMMAND_KEY, "") or "") or "").strip()
    return ExternalTool(
        name=name,
        command=command,
        options=str(settings.value(_diff_key("options"), "") or ""),
        enabled=_as_bool(settings.value(_diff_key("enabled"), True)),
        terminal=_as_bool(settings.value(_diff_key("terminal"), False)),
        console=_as_bool(settings.value(_diff_key("console"), False)),
        is_diff=True,
    )


def save_diff_tool(tool: ExternalTool, settings: SettingsStore) -> None:
    """Remember the diff tool under ``tools/diff/*``."""
    settings.setValue(_diff_key("name"), tool.name or DIFF_TOOL_NAME)
    settings.setValue(_diff_key("command"), tool.command)
    settings.setValue(_diff_key("options"), tool.options)
    settings.setValue(_diff_key("enabled"), tool.enabled)
    settings.setValue(_diff_key("terminal"), tool.terminal)
    settings.setValue(_diff_key("console"), tool.console)
    # Keep the old key in step for readers that predate the tool entry.
    settings.setValue(DIFF_COMMAND_KEY, tool.command)
    settings.sync()


def _git_config(key: str) -> str | None:
    import subprocess

    try:
        result = subprocess.run(
            ("git", "config", "--get", key),
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = result.stdout.strip()
    return value if result.returncode == 0 and value else None


DIFF_TOOL_CANDIDATES = ("meld", "kdiff3", "kompare", "vimdiff")


def resolve_diff_tool(config_get=_git_config, executable_find=None) -> str | None:
    """The detected diff tool executable, or None when none is available.

    Mirrors qpy-rsync/git: a configured ``diff.guitool``/``diff.tool``
    (with optional ``difftool.<name>.path`` override) wins, otherwise the
    first of meld/kdiff3/kompare/vimdiff found on PATH.
    """
    from shutil import which

    if executable_find is None:
        executable_find = which
    configured = config_get("diff.guitool") or config_get("diff.tool")
    candidates = (configured,) if configured else DIFF_TOOL_CANDIDATES
    for name in candidates:
        executable = config_get(f"difftool.{name}.path") or executable_find(name)
        if executable:
            return executable
    return None


# A terminal candidate is (executable, option that introduces the command).
TERMINAL_CANDIDATES: tuple[tuple[str, str], ...] = (
    ("x-terminal-emulator", "-e"),
    ("konsole", "-e"),
    ("xfce4-terminal", "-x"),
    ("gnome-terminal", "--"),
    ("xterm", "-e"),
    ("kitty", "--"),
    ("alacritty", "-e"),
)


def build_terminal_invocation(argv: list[str]) -> list[str] | None:
    """Wrap a tool command so it runs in an available terminal emulator.

    The command is run through a POSIX shell that waits for Enter after
    the tool exits, so simple commands (``sha256sum %a %A``) leave their
    output visible instead of closing the terminal immediately. Interactive
    TUI commands run normally until they exit.
    """
    from shutil import which

    if not argv:
        return None
    shell = which("sh") or "/bin/sh"
    command_line = f"{shlex.join(argv)}; status=$?; printf '\\nPress Enter to close...'; read _; exit $status"
    for executable, option in TERMINAL_CANDIDATES:
        found = which(executable)
        if found:
            return [found, option, shell, "-c", command_line]
    return None


def is_text_file(path) -> bool:
    """Heuristic: the file looks like text (no NULs, decodable/control-free)."""
    try:
        with open(path, "rb") as fp:
            chunk = fp.read(8192)
    except OSError:
        return False
    if not chunk:
        return True
    if b"\0" in chunk:
        return False
    try:
        chunk.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return all(byte >= 32 or byte in (9, 10, 12, 13, 27) for byte in chunk)
