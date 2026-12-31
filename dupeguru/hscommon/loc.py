# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2013-2016 Virgil Dupras
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import ast
import os
import os.path as op
import shutil
import subprocess
import tempfile
import tokenize
from collections import defaultdict
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path
from typing import List

import polib

from dupeguru.core import __appname__, __version__
from dupeguru.hscommon import pygettext

LC_MESSAGES = "LC_MESSAGES"


def get_langs(folder: str) -> List[str]:
    return [name for name in os.listdir(folder) if op.isdir(op.join(folder, name))]


def files_with_ext(folder: str, ext: str) -> List[str]:
    return [op.join(folder, fn) for fn in os.listdir(folder) if fn.endswith(ext)]


def _annotated_flags(node: ast.Call, comments: dict[int, tuple[bool, str]]) -> Iterable[str]:
    def parse(value: str) -> Iterable[str]:
        if value.startswith("# xgettext:"):
            yield from (flag.strip() for flag in value.removeprefix("# xgettext:").split(",") if flag.strip())

    for line in {node.lineno, node.end_lineno or node.lineno}:
        if line in comments:
            yield from parse(comments[line][1])
    line = node.lineno - 1
    while line in comments and comments[line][0]:
        yield from parse(comments[line][1])
        line -= 1


def _literal_msgid(node: ast.AST, keywords: Iterable[str]) -> str | None:
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in keywords
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    ):
        return node.args[0].value
    return None


def _format_operand(node: ast.AST) -> tuple[ast.expr, str] | None:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return node.left, "python-format"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "format":
            return node.func.value, "python-brace-format"
        if node.func.attr == "iter_with_progress" and len(node.args) > 1:
            return node.args[1], "python-format"
    return None


def _source_flags(pyfiles: Iterable[str], keywords: Iterable[str]) -> dict[str, set[str]]:
    flags: dict[str, set[str]] = defaultdict(set)
    for filename in pyfiles:
        source = Path(filename).read_bytes()
        comments = {
            token.start[0]: (not token.line[: token.start[1]].strip(), token.string)
            for token in tokenize.tokenize(BytesIO(source).readline)
            if token.type == tokenize.COMMENT
        }
        for node in ast.walk(ast.parse(source, filename)):
            if operand := _format_operand(node):
                expression, flag = operand
                if (message := _literal_msgid(expression, keywords)) is not None:
                    flags[message].add(flag)
            elif isinstance(node, ast.Call) and (message := _literal_msgid(node, keywords)) is not None:
                flags[message].update(_annotated_flags(node, comments))
    return flags


def set_pot_header(catalog: polib.POFile, domain: str) -> None:
    catalog.header = f"Translation template for {__appname__} ({domain}).\nSPDX-License-Identifier: GPL-3.0-only"
    catalog.metadata.pop("POT-Creation-Date", None)
    catalog.metadata.update(
        {
            "Project-Id-Version": f"{__appname__} {__version__}",
            "Report-Msgid-Bugs-To": "https://github.com/arsenetar/dupeguru/issues",
            "MIME-Version": "1.0",
            "Content-Type": "text/plain; charset=UTF-8",
            "Content-Transfer-Encoding": "8bit",
        }
    )


def generate_pot(folders: List[str], outpath: str | Path, keywords: List[str], merge: bool = False) -> None:
    def extract(path: str | Path) -> None:
        pygettext.main(pyfiles, outpath=path, keywords=keywords)
        formatting = _source_flags(pyfiles, keywords)
        catalog = polib.pofile(str(path))
        set_pot_header(catalog, Path(outpath).stem)
        for entry in catalog:
            entry.flags = sorted(set(entry.flags).union(formatting.get(entry.msgid, ())))
        catalog.save()

    pyfiles = []
    for folder in folders:
        for root, _dirs, filenames in os.walk(folder):
            keep = [fn for fn in filenames if fn.endswith(".py")]
            pyfiles += [op.join(root, fn) for fn in keep]
    if merge and op.exists(outpath):
        with tempfile.TemporaryDirectory() as workdir:
            genpath = op.join(workdir, "messages.pot")
            extract(genpath)
            merge_po_and_preserve(genpath, str(outpath))
    else:
        extract(outpath)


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
    destpo.header = sourcepo.header
    destpo.metadata = sourcepo.metadata
    for entry in sourcepo:
        existing = destpo.find(entry.msgid)
        if existing is None:
            destpo.append(entry)
        else:
            existing.flags = entry.flags
    destpo.save()
