# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

import ntpath
import os
import re
import subprocess

_PATH_NAMES = {"%d": "DUPEGURU_DUPE", "%r": "DUPEGURU_REF"}
_POSIX_VARIABLE = re.compile(r"\$\{[A-Za-z_]\w*\}", re.ASCII)
_PATH_PLACEHOLDER = re.compile(r"%[dr]")
_WINDOWS_VARIABLE = re.compile(r"%(?![dr]%)\w[\w().-]*%", re.ASCII)
_WINDOWS_WHITESPACE = " \t\r\n"
_WINDOWS_BUILTINS = frozenset(
    "assoc break call cd chdir cls color copy date del dir echo endlocal erase exit for ftype goto if md mkdir "
    "mklink move path pause popd prompt pushd rd rem ren rename rmdir set setlocal shift start time title type ver "
    "verify vol".split()
)
_SIMPLE_PATH_BUILTINS = frozenset(("cd", "chdir", "copy", "dir", "echo", "type"))
_WRAPPER_REQUIRED = "Use a wrapper script that reads DUPEGURU_DUPE and DUPEGURU_REF from its environment."


def _posix_complex_syntax(char: str, pair: str, quote: str) -> bool:
    if quote == "'":
        return False
    if char == "\x60" or pair in {"${", "$("}:
        return True
    return not quote and (char in "()#" or pair in {"<<", "$'", '$"'})


def _posix_path_expansion(name: str, quote: str) -> str:
    expansion = "${" + name + "}"
    if quote == "'":
        return f"""'"{expansion}"'"""
    if not quote:
        return f'"{expansion}"'
    return expansion


def _posix_quote(char: str, quote: str) -> str:
    if char == quote:
        return ""
    if not quote and char in "'\"":
        return char
    return quote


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
        variable = _POSIX_VARIABLE.match(template, index) if quote != "'" else None
        if variable:
            parts.append(variable.group())
            index = variable.end()
            continue
        if pair in _PATH_NAMES:
            parts.append(_posix_path_expansion(_PATH_NAMES[pair], quote))
            index += 2
            substituted = True
            continue
        complex_syntax |= _posix_complex_syntax(char, pair, quote)
        quote = _posix_quote(char, quote)
        parts.append(char)
        index += 1
    if substituted and complex_syntax:
        raise ValueError(f"Unsupported shell syntax around path placeholders. {_WRAPPER_REQUIRED}")
    if substituted and quote:
        raise ValueError("Unterminated quote in custom command.")
    return "".join(parts)


def _windows_backslashes_end(template: str, index: int) -> int:
    while index < len(template) and template[index] == "\\":
        index += 1
    return index


def _windows_quote(template: str, index: int, backslashes: int, quoted: bool) -> tuple[str, int, bool]:
    prefix = "\\" * (backslashes // 2)
    if backslashes % 2:
        return prefix + '"', index + 1, quoted
    if quoted and template[index : index + 2] == '""':
        return prefix + '"', index + 2, quoted
    return prefix, index + 1, not quoted


def _windows_word(template: str, index: int) -> tuple[str, int, bool]:
    word: list[str] = []
    quoted = False
    shell_syntax = False
    while index < len(template):
        end = _windows_backslashes_end(template, index)
        backslashes = end - index
        index = end
        if index == len(template) or (not quoted and template[index] in _WINDOWS_WHITESPACE):
            word.append("\\" * backslashes)
            break
        char = template[index]
        if char == '"':
            part, index, quoted = _windows_quote(template, index, backslashes, quoted)
            word.append(part)
        else:
            word.append("\\" * backslashes + char)
            shell_syntax |= not quoted and char in "|&><^;()"
            index += 1
    if quoted:
        raise ValueError("Unterminated quote in custom command.")
    return "".join(word), index, shell_syntax


def _windows_tokens(template: str) -> tuple[list[str], bool]:
    tokens = []
    shell_syntax = False
    index = 0
    while index < len(template):
        char = template[index]
        if char in _WINDOWS_WHITESPACE:
            shell_syntax |= char in "\r\n"
            index += 1
        else:
            word, index, word_shell_syntax = _windows_word(template, index)
            tokens.append(word)
            shell_syntax |= word_shell_syntax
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


def _compile_windows_builtin(template: str, paths: dict[str, str], placeholders: dict[int, tuple[int, str]]) -> str:
    if any(char in template for char in "!\r\n^") or '\\"' in template or template.count("%") != len(placeholders):
        raise ValueError(f"Unsupported Windows shell syntax around path placeholders. {_WRAPPER_REQUIRED}")
    used_paths = {paths[_PATH_NAMES[key]] for _, key in placeholders.values()}
    if any(any(char in path for char in '\r\n"%!') for path in used_paths):
        raise ValueError(f"Unsupported characters in a Windows shell path. {_WRAPPER_REQUIRED}")
    return _windows_shell_template(template, placeholders)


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
        if not builtin or executable not in _SIMPLE_PATH_BUILTINS or shell_syntax or has_expansion:
            raise ValueError(f"Unsupported Windows shell syntax around path placeholders. {_WRAPPER_REQUIRED}")
        return _compile_windows_builtin(template, paths, placeholders), True

    return _compile_windows_native(argv, executable, paths), False


def _compile_windows_native(argv: list[str], executable: str, paths: dict[str, str]) -> list[str]:
    # Pin native executable lookup: never let a substituted argument reach an implicit batch launch.
    extension = ntpath.splitext(executable)[1]
    if not extension:
        argv[0] += ".exe"
    elif extension not in {".exe", ".com"}:
        raise ValueError("Use a native Windows executable (.exe or .com) for a direct custom command.")
    return [_PATH_PLACEHOLDER.sub(lambda match: paths[_PATH_NAMES[match[0]]], arg) for arg in argv]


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
