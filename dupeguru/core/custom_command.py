# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

import ntpath
import os
import re
import subprocess

_PATH_NAMES = {"%d": "DUPEGURU_DUPE", "%r": "DUPEGURU_REF"}
_POSIX_VARIABLE = re.compile(r"\$\{[A-Za-z_][A-Za-z_0-9]*\}")
_PATH_PLACEHOLDER = re.compile(r"%[dr]")
_WINDOWS_VARIABLE = re.compile(r"%(?![dr]%)[A-Za-z_0-9][A-Za-z_0-9().-]*%")
_WINDOWS_BUILTINS = frozenset(
    "assoc break call cd chdir cls color copy date del dir echo endlocal erase exit for ftype goto if md mkdir "
    "mklink move path pause popd prompt pushd rd rem ren rename rmdir set setlocal shift start time title type ver "
    "verify vol".split()
)
_SIMPLE_PATH_BUILTINS = frozenset(("cd", "chdir", "copy", "dir", "echo", "type"))
_WRAPPER_REQUIRED = "Use a wrapper script that reads DUPEGURU_DUPE and DUPEGURU_REF from its environment."


def _compile_posix(template: str) -> str:
    parts = []
    quote = ""
    complex_syntax = False
    substituted = False
    index = 0
    while index < len(template):
        char = template[index]
        pair = template[index : index + 2]
        if char == "\\" and quote != "'" and len(pair) == 2:
            complex_syntax |= pair == "\\\n"
            parts.append(pair)
            index += 2
            continue
        if quote != "'" and pair == "${":
            variable = _POSIX_VARIABLE.match(template, index)
            if variable:
                parts.append(variable.group())
                index = variable.end()
                continue
            complex_syntax = True
        if quote != "'" and (char == "\x60" or pair == "$("):
            complex_syntax = True
        if not quote and (char in "()#" or pair == "<<"):
            complex_syntax = True
        if not quote and pair in {"$'", '$"'}:
            complex_syntax = True
        if pair in _PATH_NAMES:
            expansion = "${" + _PATH_NAMES[pair] + "}"
            if quote == "'":
                expansion = f"""'"{expansion}"'"""
            elif not quote:
                expansion = f'"{expansion}"'
            parts.append(expansion)
            index += 2
            substituted = True
            continue
        if char == quote:
            quote = ""
        elif not quote and char in "'\"":
            quote = char
        parts.append(char)
        index += 1
    if substituted and complex_syntax:
        raise ValueError(f"Unsupported shell syntax around path placeholders. {_WRAPPER_REQUIRED}")
    if substituted and quote:
        raise ValueError("Unterminated quote in custom command.")
    return "".join(parts)


def _windows_tokens(template: str) -> tuple[list[str], bool]:
    tokens = []
    word: list[str] = []
    quoted = False
    started = False
    shell_syntax = False
    index = 0
    while index < len(template):
        char = template[index]
        if not quoted and char in " \t\r\n":
            if started:
                tokens.append("".join(word))
                word = []
                started = False
            shell_syntax |= char in "\r\n"
            index += 1
            continue
        started = True
        backslashes = 0
        while index < len(template) and template[index] == "\\":
            backslashes += 1
            index += 1
        if index == len(template):
            word.append("\\" * backslashes)
            break
        char = template[index]
        if backslashes and not quoted and char in " \t\r\n":
            word.append("\\" * backslashes)
            continue
        if char == '"':
            word.append("\\" * (backslashes // 2))
            if backslashes % 2:
                word.append('"')
            elif quoted and template[index : index + 2] == '""':
                word.append('"')
                index += 1
            else:
                quoted = not quoted
        else:
            word.append("\\" * backslashes)
            word.append(char)
            shell_syntax |= not quoted and char in "|&><^;()"
        index += 1
    if quoted:
        raise ValueError("Unterminated quote in custom command.")
    if started:
        tokens.append("".join(word))
    return tokens, shell_syntax


def _windows_expansions(template: str) -> tuple[dict[int, tuple[int, str]], bool]:
    placeholders = {}
    has_variable = False
    index = template.find("%")
    while index != -1:
        placeholder = _PATH_PLACEHOLDER.match(template, index)
        variable = _WINDOWS_VARIABLE.match(template, index)
        if placeholder and (not variable or _PATH_PLACEHOLDER.match(template, variable.end() - 1)):
            placeholders[index] = (placeholder.end(), placeholder[0])
            index = placeholder.end()
        elif variable:
            has_variable = True
            index = variable.end()
        else:
            index += 1
        index = template.find("%", index)
    return placeholders, has_variable


def _windows_shell_template(template: str, placeholders: dict[int, tuple[int, str]]) -> str:
    parts = []
    quoted = False
    index = 0
    while index < len(template):
        if index in placeholders:
            index, key = placeholders[index]
            expansion = "%" + _PATH_NAMES[key] + "%"
            parts.append(expansion if quoted else f'"{expansion}"')
            continue
        char = template[index]
        if char == '"':
            quoted = not quoted
        parts.append(char)
        index += 1
    return "".join(parts)


def _compile_windows(template: str, paths: dict[str, str]) -> tuple[str | list[str], bool]:
    argv, shell_syntax = _windows_tokens(template)
    if not argv or not argv[0]:
        raise ValueError("Custom command has no executable.")
    executable = ntpath.basename(argv[0].rstrip(" .")).lower()
    batch = executable.endswith((".bat", ".cmd"))
    placeholders, has_expansion = _windows_expansions(template)
    builtin = executable in _WINDOWS_BUILTINS and argv[0].lower() == executable
    if _windows_expansions(argv[0])[0]:
        raise ValueError("The custom command executable must not be a path placeholder.")
    if placeholders and executable in {"cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe"}:
        raise ValueError(f"Path placeholders are not supported in shell interpreter commands. {_WRAPPER_REQUIRED}")

    if shell_syntax or has_expansion or builtin or batch:
        if not placeholders:
            return template, True
        # Only a single builtin with ordinary cmd quoting has a supported placeholder context.
        # In particular, a pipe, batch file or CALL can cause another round of shell parsing.
        if (
            not builtin
            or executable not in _SIMPLE_PATH_BUILTINS
            or shell_syntax
            or has_expansion
            or any(char in template for char in "!\r\n^")
            or '\\"' in template
            or template.count("%") != len(placeholders)
        ):
            raise ValueError(f"Unsupported Windows shell syntax around path placeholders. {_WRAPPER_REQUIRED}")
        used_paths = {paths[_PATH_NAMES[key]] for _, key in placeholders.values()}
        if any(any(char in path for char in '\r\n"%!') for path in used_paths):
            raise ValueError(f"Unsupported characters in a Windows shell path. {_WRAPPER_REQUIRED}")
        return _windows_shell_template(template, placeholders), True

    # Pin native executable lookup: never let a substituted argument reach an implicit batch launch.
    extension = ntpath.splitext(executable)[1]
    if not extension:
        argv[0] += ".exe"
    elif extension not in {".exe", ".com"}:
        raise ValueError("Use a native Windows executable (.exe or .com) for a direct custom command.")
    return [_PATH_PLACEHOLDER.sub(lambda match: paths[_PATH_NAMES[match[0]]], arg) for arg in argv], False


def run_custom_command(template: str, dupe_path: str, ref_path: str) -> bytes:
    if not template.strip():
        raise ValueError("Custom command is blank.")
    paths = {_PATH_NAMES["%d"]: dupe_path, _PATH_NAMES["%r"]: ref_path}
    env = {**os.environ, **paths}
    command: str | list[str]
    if os.name == "nt":
        command, use_shell = _compile_windows(template, paths)
    else:
        command = ["/bin/sh", "-c", _compile_posix(template)]
        use_shell = False
    with subprocess.Popen(command, shell=use_shell, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        output, _ = proc.communicate()
    return output
