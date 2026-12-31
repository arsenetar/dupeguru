# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2013-2016 Virgil Dupras
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import ast
import os
import os.path as op
import shutil
import subprocess
import tempfile
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import List

import polib

from dupeguru.hscommon import pygettext

LC_MESSAGES = "LC_MESSAGES"


def get_langs(folder: str) -> List[str]:
    return [name for name in os.listdir(folder) if op.isdir(op.join(folder, name))]


def files_with_ext(folder: str, ext: str) -> List[str]:
    return [op.join(folder, fn) for fn in os.listdir(folder) if fn.endswith(ext)]


def _python_format_flags(pyfiles: Iterable[str], keywords: Iterable[str]) -> dict[str, set[str]]:
    def mark(node: ast.expr, flag: str) -> None:
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in keywords
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            flags[node.args[0].value].add(flag)

    flags: dict[str, set[str]] = defaultdict(set)
    for filename in pyfiles:
        for node in ast.walk(ast.parse(Path(filename).read_bytes(), filename)):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
                mark(node.left, "python-format")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "format":
                    mark(node.func.value, "python-brace-format")
                elif node.func.attr == "iter_with_progress" and len(node.args) > 1:
                    mark(node.args[1], "python-format")
    return flags


def generate_pot(
    folders: List[str],
    outpath: str | Path,
    keywords: List[str],
    merge: bool = False,
    extra_flags: Callable[[str], Iterable[str]] | None = None,
) -> None:
    pyfiles = []
    for folder in folders:
        for root, _dirs, filenames in os.walk(folder):
            keep = [fn for fn in filenames if fn.endswith(".py")]
            pyfiles += [op.join(root, fn) for fn in keep]
    if merge and op.exists(outpath):
        with tempfile.TemporaryDirectory() as workdir:
            genpath = op.join(workdir, "messages.pot")
            pygettext.main(pyfiles, outpath=genpath, keywords=keywords)
            merge_po_and_preserve(genpath, str(outpath))
    else:
        pygettext.main(pyfiles, outpath=outpath, keywords=keywords)

    formatting = _python_format_flags(pyfiles, keywords)
    catalog = polib.pofile(str(outpath))
    for entry in catalog:
        added = sorted(set(formatting.get(entry.msgid, ())).union(extra_flags(entry.msgid) if extra_flags else ()))
        flags = [
            flag for flag in entry.flags if flag not in {"python-format", "python-brace-format"} and flag not in added
        ]
        entry.flags = flags + added
    catalog.save()


def compile_all_po(base_folder: str) -> None:
    langs = get_langs(base_folder)
    for lang in langs:
        pofolder = op.join(base_folder, lang, LC_MESSAGES)
        pofiles = files_with_ext(pofolder, ".po")
        for pofile in pofiles:
            p = polib.pofile(pofile)
            p.save_as_mofile(pofile[:-3] + ".mo")


def merge_locale_dir(target: str, mergeinto: str) -> None:
    langs = get_langs(target)
    for lang in langs:
        if not op.exists(op.join(mergeinto, lang)):
            continue
        mofolder = op.join(target, lang, LC_MESSAGES)
        mofiles = files_with_ext(mofolder, ".mo")
        for mofile in mofiles:
            shutil.copy(mofile, op.join(mergeinto, lang, LC_MESSAGES))


def merge_pots_into_pos(folder: str) -> None:
    for tool in ("msgmerge", "msgattrib"):
        if shutil.which(tool) is None:
            raise SystemExit(f"{tool} is required to merge catalogs. Install GNU gettext and try again.")
    for pot in sorted(Path(folder).glob("*.pot")):
        for po in sorted(Path(folder).glob(f"*/{LC_MESSAGES}/{pot.stem}.po")):
            merged = subprocess.check_output(["msgmerge", "--quiet", "--previous", "--output-file", "-", po, pot])
            cleaned = subprocess.run(
                ["msgattrib", "--no-obsolete", "-"], input=merged, stdout=subprocess.PIPE, check=True
            ).stdout
            if cleaned != po.read_bytes():
                po.write_bytes(cleaned)


def merge_po_and_preserve(source: str, dest: str) -> None:
    # Merges source entries into dest, but keep old entries intact
    sourcepo = polib.pofile(source)
    destpo = polib.pofile(dest)
    for entry in sourcepo:
        if destpo.find(entry.msgid) is not None:
            # The entry is already there
            continue
        destpo.append(entry)
    destpo.save()


def normalize_all_pos(base_folder: str) -> None:
    """Rewrite PO files in polib's format."""
    langs = get_langs(base_folder)
    for lang in langs:
        pofolder = op.join(base_folder, lang, LC_MESSAGES)
        pofiles = files_with_ext(pofolder, ".po")
        for pofile in pofiles:
            p = polib.pofile(pofile)
            p.save()
