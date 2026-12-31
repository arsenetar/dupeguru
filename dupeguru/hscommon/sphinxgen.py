# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2018 Virgil Dupras
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import re
from pathlib import Path
from typing import Callable, Dict, Sequence, Union

from sphinx.cmd.build import build_main as sphinx_build

from dupeguru.hscommon.build import filereplace, read_changelog_file

CHANGELOG_FORMAT = """
## {version} ({date})

{description}
"""


def tixgen(tixurl: str) -> Callable[[str], str]:
    """This is a filter *generator*. tixurl is a url pattern for the tix with a {0} placeholder
    for the tix #
    """
    urlpattern = tixurl.format("\\1")  # will be replaced buy the content of the first group in re
    R = re.compile(r"(?<![\w/])#(\d+)")
    repl = f"[#\\1]({urlpattern})"
    return lambda text: R.sub(repl, text)


def convert_rst_links(text: str) -> str:
    return re.sub(r"`([^`<]+)<([^<>]+)>`_", lambda match: f"[{match[1].rstrip()}]({match[2]})", text)


def prepare(
    basepath: Path,
    changelogpath: Path,
    tixurl: str,
    confrepl: Union[Dict[str, str], None] = None,
    confpath: Union[Path, None] = None,
    changelogtmpl: Union[Path, None] = None,
) -> None:
    """Generate the Sphinx configuration and Markdown changelog in ``basepath``."""
    if confrepl is None:
        confrepl = {}
    if confpath is None:
        confpath = Path(basepath, "conf.tmpl")
    if changelogtmpl is None:
        changelogtmpl = Path(basepath, "changelog.tmpl")
    changelog = read_changelog_file(changelogpath)
    tix = tixgen(tixurl)
    rendered_logs = []
    for log in changelog:
        description = convert_rst_links(log["description"])
        description = tix(description)
        rendered = CHANGELOG_FORMAT.format(version=log["version"], date=log["date_str"], description=description)
        rendered_logs.append(rendered)
    confrepl["version"] = changelog[0]["version"]
    changelog_out = Path(basepath, "changelog.md")
    filereplace(changelogtmpl, changelog_out, changelog="\n".join(rendered_logs))
    if Path(confpath).exists():
        conf_out = Path(basepath, "conf.py")
        filereplace(confpath, conf_out, **confrepl)


def gen(
    basepath: Path,
    destpath: Path,
    changelogpath: Path,
    tixurl: str,
    confrepl: Union[Dict[str, str], None] = None,
    confpath: Union[Path, None] = None,
    changelogtmpl: Union[Path, None] = None,
    write_files: bool = True,
    sphinx_args: Union[Sequence[str], None] = None,
) -> None:
    """Generate sphinx docs with all bells and whistles.

    basepath: The base sphinx source path.
    destpath: The final path of html files
    changelogpath: The path to the changelog file to insert in changelog.md.
    tixurl: The URL (with one formattable argument for the tix number) to the ticket system.
    confrepl: Dictionary containing replacements that have to be made in conf.py. {name: replacement}
    """
    if write_files:
        prepare(basepath, changelogpath, tixurl, confrepl, confpath, changelogtmpl)
    # Call the sphinx_build function, which is the same as doing sphinx-build from cli
    if sphinx_build([*(sphinx_args or []), str(basepath), str(destpath)]):
        raise RuntimeError("Sphinx documentation build failed")
