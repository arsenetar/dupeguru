# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2017 Virgil Dupras
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import re
import shutil
import subprocess
import sys
from multiprocessing import Pool
from optparse import OptionParser
from pathlib import Path


def parse_args():
    usage = "usage: %prog [options]"
    parser = OptionParser(usage=usage)
    parser.add_option(
        "--clean",
        action="store_true",
        dest="clean",
        help="Clean build folder before building",
    )
    parser.add_option("--doc", action="store_true", dest="doc", help="Build only the help file (en)")
    parser.add_option("--alldoc", action="store_true", dest="all_doc", help="Build only the help file in all languages")
    parser.add_option("--loc", action="store_true", dest="loc", help="Build only localization")
    parser.add_option(
        "--updatepot",
        action="store_true",
        dest="updatepot",
        help="Generate .pot files from source code.",
    )
    parser.add_option(
        "--mergepot",
        action="store_true",
        dest="mergepot",
        help="Update all .po files based on .pot files.",
    )
    parser.add_option(
        "--normpo",
        action="store_true",
        dest="normpo",
        help="Rewrite PO files in polib's format (not used for Weblate catalog sync).",
    )
    parser.add_option(
        "--modules",
        action="store_true",
        dest="modules",
        help="Build the python modules.",
    )
    (options, args) = parser.parse_args()
    return options


def build_one_help(language):
    from dupeguru.hscommon import sphinxgen

    print(f"Generating Help in {language}")
    current_path = Path(".").absolute()
    changelog_path = current_path.joinpath("help", "changelog")
    tixurl = "https://github.com/arsenetar/dupeguru/issues/{}"
    changelogtmpl = current_path.joinpath("help", "changelog.tmpl")
    conftmpl = current_path.joinpath("help", "conf.tmpl")
    help_basepath = current_path.joinpath("help", language)
    help_destpath = current_path.joinpath("build", "help", language)
    confrepl = {"language": language}
    sphinxgen.gen(
        help_basepath,
        help_destpath,
        changelog_path,
        tixurl,
        confrepl,
        conftmpl,
        changelogtmpl,
    )


def build_help():
    languages = ["en", "de", "fr", "hy", "ru", "uk"]
    # Running with Pools as for some reason sphinx seems to cross contaminate the output otherwise
    with Pool(len(languages)) as p:
        p.map(build_one_help, languages)


def build_localizations():
    from dupeguru.hscommon import loc

    loc.compile_all_po("locale")
    locale_dest = Path("build", "locale")
    if locale_dest.exists():
        shutil.rmtree(locale_dest)
    shutil.copytree("locale", locale_dest, ignore=shutil.ignore_patterns("*.po", "*.pot"))


_DEFERRED_PRINTF_MESSAGES = {
    "All selected %d matches are going to be ignored in all subsequent scans. Continue?",
    "You are about to remove %d files from results. Continue?",
    "%d matches found from %d groups",
}
_CUSTOM_COMMAND_LABELS = {
    "Custom Command (arguments: %d for dupe, %r for ref):",
    "Custom command (arguments: %d for dupe, %r for ref):",
}


def _core_catalog_flags(msgid: str):
    if msgid in _DEFERRED_PRINTF_MESSAGES:
        yield "python-format"


def _ui_catalog_flags(msgid: str):
    if re.search(r"</?(?:a|br|code|li|strong)\b", msgid):
        yield "safe-html"
    if msgid in _CUSTOM_COMMAND_LABELS:
        yield "placeholders:%d:%r"


def build_updatepot():
    from dupeguru.hscommon import loc

    print("Building .pot files from source files")
    print("Building core.pot")
    loc.generate_pot(["dupeguru/core"], Path("locale", "core.pot"), ["tr"], extra_flags=_core_catalog_flags)
    print("Building columns.pot")
    loc.generate_pot(["dupeguru/core"], Path("locale", "columns.pot"), ["coltr"])
    print("Building ui.pot")
    loc.generate_pot(["dupeguru/qt"], Path("locale", "ui.pot"), ["tr"], merge=True, extra_flags=_ui_catalog_flags)


def build_mergepot():
    from dupeguru.hscommon import loc

    print("Updating .po files using .pot files")
    loc.merge_pots_into_pos("locale")


def build_normpo():
    from dupeguru.hscommon import loc

    loc.normalize_all_pos("locale")


def build_pe_modules():
    print("Building PE Modules")
    # Leverage setup.py to build modules
    subprocess.check_call([sys.executable, "setup.py", "build_ext", "--inplace"])


def build_normal():
    from dupeguru.hscommon.build import add_to_pythonpath, fix_qt_resource_file, print_and_do

    print("Building dupeGuru with UI qt")
    add_to_pythonpath(".")
    print("Building dupeGuru")
    build_pe_modules()
    print("Building localizations")
    build_localizations()
    print("Building Qt stuff")
    Path("dupeguru", "qt", "dg_rc.py").unlink(missing_ok=True)
    print_and_do("pyrcc5 {} > {}".format(Path("dupeguru", "qt", "dg.qrc"), Path("dupeguru", "qt", "dg_rc.py")))
    fix_qt_resource_file(Path("dupeguru", "qt", "dg_rc.py"))
    build_help()


def main():
    if sys.version_info < (3, 11):
        sys.exit("Python < 3.11 is unsupported.")
    options = parse_args()
    if options.clean and Path("build").exists():
        shutil.rmtree("build")
    if not Path("build").exists():
        Path("build").mkdir()
    if options.doc:
        build_one_help("en")
    elif options.all_doc:
        build_help()
    elif options.loc:
        build_localizations()
    elif options.updatepot:
        build_updatepot()
    elif options.mergepot:
        build_mergepot()
    elif options.normpo:
        build_normpo()
    elif options.modules:
        build_pe_modules()
    else:
        build_normal()


if __name__ == "__main__":
    main()
