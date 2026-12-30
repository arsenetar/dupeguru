# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

import json
import os
import shlex
import subprocess
import sys

import pytest

from dupeguru.core.custom_command import _compile_posix, _compile_windows, _windows_tokens, run_custom_command

_WINDOWS_PATHS = {"DUPEGURU_DUPE": r"C:\some directory\dupe%r.txt", "DUPEGURU_REF": r"D:\other directory\ref.txt"}
_POSIX = pytest.mark.skipif(os.name == "nt", reason="requires a real POSIX shell")
_WINDOWS = pytest.mark.skipif(os.name != "nt", reason="requires real Windows process execution")


@pytest.mark.parametrize("template", ["", " \t\n"])
def test_blank_template(template):
    with pytest.raises(ValueError, match="blank"):
        run_custom_command(template, "dupe", "ref")


@_POSIX
def test_posix_path_arguments_are_literal_and_expanded_once():
    command = shlex.join([sys.executable, "-c", "import json, sys; print(json.dumps(sys.argv[1:]))"])
    command += """ %d "%d" '%d' prefix-%d-suffix "%d_suffix" %d_suffix "%r" \\%d"""
    dupe = """space 雪 '" $(printf subshell) \x60printf backticks\x60 ; & | $HOME %r"""
    ref = "other path"
    assert json.loads(run_custom_command(command, dupe, ref)) == [
        dupe,
        dupe,
        dupe,
        f"prefix-{dupe}-suffix",
        f"{dupe}_suffix",
        f"{dupe}_suffix",
        ref,
        "%d",
    ]


@_POSIX
def test_posix_pipes_redirection_chaining_and_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("DG_COMMAND_TEST", "from env")
    output_path = tmp_path / "file with spaces"
    template = """set -- unrelated operands; printf '%s\\n' "${DG_COMMAND_TEST}" %d | cat > %r && cat %r"""
    assert run_custom_command(template, "selected file", str(output_path)) == b"from env\nselected file\n"
    assert output_path.read_bytes() == b"from env\nselected file\n"


@pytest.mark.parametrize("template", ['printf "%d', 'echo "$(echo %d)"', "cat <<EOF\n%d\nEOF", "(echo %d)"])
def test_posix_rejects_ambiguous_placeholder_contexts(template):
    with pytest.raises(ValueError):
        _compile_posix(template)


@_POSIX
def test_posix_wrapper_can_read_paths_from_environment():
    assert run_custom_command("""printf '%s' "$(printf '%s' "$DUPEGURU_DUPE")" """, "selected file", "ref") == (
        b"selected file"
    )


def test_windows_native_executable_with_spaces_and_embedded_placeholders():
    template = r'"C:\Program Files\SuperDiffProg\SuperDiffProg.exe" "%d" "%r" "--compare=%d_suffix"'
    command, shell = _compile_windows(template, _WINDOWS_PATHS)
    assert not shell
    assert command == [
        r"C:\Program Files\SuperDiffProg\SuperDiffProg.exe",
        _WINDOWS_PATHS["DUPEGURU_DUPE"],
        _WINDOWS_PATHS["DUPEGURU_REF"],
        f"--compare={_WINDOWS_PATHS['DUPEGURU_DUPE']}_suffix",
    ]


def test_windows_tokenizer_preserves_backslashes_and_embedded_quotes():
    argv = ["tool.exe", 'a "quoted" value', "C:\\unquoted\\", "C:\\has space\\", "", r"folder\file", "a|b"]
    assert _windows_tokens(subprocess.list2cmdline(argv[:-1]) + ' "a|b"') == (argv, False)


def test_windows_paired_placeholders_do_not_form_an_environment_variable():
    command, shell = _compile_windows("tool.exe --label=%d-vs-%r", _WINDOWS_PATHS)
    assert not shell
    assert command == ["tool.exe", f"--label={_WINDOWS_PATHS['DUPEGURU_DUPE']}-vs-{_WINDOWS_PATHS['DUPEGURU_REF']}"]


@pytest.mark.parametrize("template", ['tool.exe "%d', '"" %d'])
def test_windows_rejects_malformed_direct_invocations(template):
    with pytest.raises(ValueError):
        _compile_windows(template, _WINDOWS_PATHS)


def test_windows_simple_builtin_quotes_paths():
    paths = {**_WINDOWS_PATHS, "DUPEGURU_DUPE": r"C:\some directory\dupe.txt"}
    command, shell = _compile_windows('echo "%d" %r', paths)
    assert shell
    assert command == 'echo "%DUPEGURU_DUPE%" "%DUPEGURU_REF%"'


@pytest.mark.parametrize("character", ["%", "!"])
def test_windows_simple_builtin_ignores_unused_path(character):
    paths = {"DUPEGURU_DUPE": r"C:\dupe file.txt", "DUPEGURU_REF": f"C:\\ref{character}.txt"}
    assert _compile_windows("type %d", paths) == ('type "%DUPEGURU_DUPE%"', True)


@pytest.mark.parametrize(
    "template", ["echo hi | findstr hi", "echo %PATH%", "echo %date%", "wrapper.cmd", "wrapper.bat"]
)
def test_windows_shell_without_placeholders_is_not_rewritten(template):
    assert _compile_windows(template, _WINDOWS_PATHS) == (template, True)


@pytest.mark.parametrize("template", ["echo %d | findstr hi", "echo %d & echo %r", "echo %PATH% %d", "wrapper.cmd %d"])
def test_windows_complex_shell_placeholders_require_a_wrapper(template):
    with pytest.raises(ValueError, match="wrapper script"):
        _compile_windows(template, _WINDOWS_PATHS)


@pytest.mark.parametrize("character", ['"', "\r", "\n", "%", "!"])
def test_windows_rejects_unsafe_characters_for_shell_operand(character):
    paths = {**_WINDOWS_PATHS, "DUPEGURU_DUPE": f"C:\\dupe{character}.txt"}
    with pytest.raises(ValueError, match="Unsupported characters"):
        _compile_windows("echo %d", paths)


@_WINDOWS
def test_windows_native_arguments_and_environment():
    template = subprocess.list2cmdline(
        [sys.executable, "-c", "import json, os, sys; print(json.dumps([sys.argv[1:], os.environ['DUPEGURU_DUPE']]))"]
    )
    dupe = r"C:\a space & caret ^ with %r!.txt"
    ref = "C:\\ref folder\\"
    assert json.loads(run_custom_command(template + ' "%d" %r', dupe, ref)) == [[dupe, ref], dupe]


@_WINDOWS
def test_windows_simple_builtin_runs_in_cmd():
    dupe = r"C:\a space & directory\dupe.txt"
    ref = r"C:\reference path\file.txt"
    assert run_custom_command('echo "%d" %r', dupe, ref).decode().strip() == f'"{dupe}" "{ref}"'


@_WINDOWS
def test_windows_pipeline_without_path_placeholders():
    assert run_custom_command("echo working | findstr working", "dupe", "ref").strip() == b"working"
