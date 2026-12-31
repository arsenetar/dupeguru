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

DOC_LANGUAGES = ["en", "de", "fr", "hy", "ru", "uk"]
DOC_GETTEXT_DOMAIN = "dupeguru-help"
DOC_SOURCE_PREFIX = "help/en/"
DOC_CHANGELOG_PATH = DOC_SOURCE_PREFIX + "changelog.md"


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
        "--updatedocpot",
        action="store_true",
        dest="updatedocpot",
        help="Generate the help .pot template and merge it into help .po files.",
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


def help_generation_parameters():
    current_path = Path(".").absolute()
    return (
        current_path.joinpath("help", "en"),
        current_path.joinpath("help", "changelog"),
        "https://github.com/arsenetar/dupeguru/issues/{}",
        current_path.joinpath("help", "conf.tmpl"),
        current_path.joinpath("help", "changelog.tmpl"),
    )


def prepare_help():
    from dupeguru.hscommon import sphinxgen

    help_basepath, changelog_path, tixurl, conftmpl, changelogtmpl = help_generation_parameters()
    sphinxgen.prepare(
        help_basepath,
        changelog_path,
        tixurl,
        confpath=conftmpl,
        changelogtmpl=changelogtmpl,
    )


def build_one_help(language, write_files=False):
    from dupeguru.hscommon import sphinxgen

    print(f"Generating Help in {language}")
    help_basepath, changelog_path, tixurl, conftmpl, changelogtmpl = help_generation_parameters()
    help_destpath = Path(".").absolute().joinpath("build", "help", language)
    sphinxgen.gen(
        help_basepath,
        help_destpath,
        changelog_path,
        tixurl,
        confpath=conftmpl,
        changelogtmpl=changelogtmpl,
        write_files=write_files,
        sphinx_args=["-D", f"language={language}"],
    )


def doc_languages() -> list[str]:
    locale_root = Path("help", "locale")
    if not locale_root.exists():
        return DOC_LANGUAGES
    localized = sorted(
        path.name for path in locale_root.iterdir() if path.joinpath("LC_MESSAGES", f"{DOC_GETTEXT_DOMAIN}.po").exists()
    )
    return ["en", *localized]


def build_help():
    prepare_help()
    languages = doc_languages()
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
    help_locale = Path("help", "locale")
    if help_locale.exists():
        loc.normalize_all_pos(str(help_locale))


def doc_occurrence_is_translatable(path: str) -> bool:
    normalized = path.replace("\\", "/").lower()
    if DOC_SOURCE_PREFIX not in normalized:
        return False
    return DOC_SOURCE_PREFIX + "developer/" not in normalized and not normalized.endswith(DOC_CHANGELOG_PATH)


def normalize_doc_occurrence_path(path: str) -> str:
    normalized = path.replace("\\", "/")
    source_index = normalized.lower().find(DOC_SOURCE_PREFIX)
    if source_index < 0:
        return path
    return "../en/" + normalized[source_index + len(DOC_SOURCE_PREFIX) :]


def filtered_doc_pot(potpath: Path):
    import copy

    import polib

    sourcepot = polib.pofile(str(potpath))
    filtered = polib.POFile()
    filtered.metadata = dict(sourcepot.metadata)
    filtered.metadata["Report-Msgid-Bugs-To"] = "https://github.com/arsenetar/dupeguru/issues"
    for source_entry in sourcepot:
        occurrences = [
            (normalize_doc_occurrence_path(occurrence[0]), occurrence[1])
            for occurrence in source_entry.occurrences
            if doc_occurrence_is_translatable(occurrence[0])
        ]
        if source_entry.occurrences and not occurrences:
            continue
        entry = copy.deepcopy(source_entry)
        entry.occurrences = occurrences
        filtered.append(entry)
    return filtered


def new_doc_po(language: str, pot):
    import polib

    po = polib.POFile()
    po.metadata = dict(pot.metadata)
    po.metadata.update(
        {
            "PO-Revision-Date": pot.metadata.get("POT-Creation-Date", ""),
            "Last-Translator": "",
            "Language-Team": "",
            "Language": language,
        }
    )
    return po


def build_updatedocpot():
    import polib
    from sphinx.cmd.build import build_main as sphinx_build

    prepare_help()
    extraction_path = Path("build", "help-pot")
    if extraction_path.exists():
        shutil.rmtree(extraction_path)
    extraction_path.mkdir(parents=True)
    print("Building help documentation .pot file")
    if sphinx_build(
        [
            "-q",
            "-b",
            "gettext",
            "-D",
            f"gettext_compact={DOC_GETTEXT_DOMAIN}",
            str(Path("help", "en")),
            str(extraction_path),
        ]
    ):
        raise RuntimeError("Sphinx gettext extraction failed")
    extracted_pot = extraction_path.joinpath(f"{DOC_GETTEXT_DOMAIN}.pot")
    pot = filtered_doc_pot(extracted_pot)
    locale_root = Path("help", "locale")
    locale_root.mkdir(parents=True, exist_ok=True)
    final_pot_path = locale_root.joinpath(f"{DOC_GETTEXT_DOMAIN}.pot")
    pot.save(str(final_pot_path))

    existing_languages = {
        path.name for path in locale_root.iterdir() if path.joinpath("LC_MESSAGES", f"{DOC_GETTEXT_DOMAIN}.po").exists()
    }
    languages = sorted(set(DOC_LANGUAGES[1:]) | existing_languages)
    for language in languages:
        language_dir = locale_root.joinpath(language, "LC_MESSAGES")
        language_dir.mkdir(parents=True, exist_ok=True)
        po_path = language_dir.joinpath(f"{DOC_GETTEXT_DOMAIN}.po")
        if po_path.exists():
            po = polib.pofile(str(po_path))
        else:
            po = new_doc_po(language, pot)
        po.merge(pot)
        po.save(str(po_path))
    print(f"Updated {final_pot_path} and {len(languages)} help translation catalogs")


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
        build_one_help("en", write_files=True)
    elif options.all_doc:
        build_help()
    elif options.loc:
        build_localizations()
    elif options.updatepot:
        build_updatepot()
    elif options.mergepot:
        build_mergepot()
    elif options.updatedocpot:
        build_updatedocpot()
    elif options.normpo:
        build_normpo()
    elif options.modules:
        build_pe_modules()
    else:
        build_normal()


if __name__ == "__main__":
    main()
