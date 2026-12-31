# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

import shutil
from pathlib import Path

import polib
import pytest

from dupeguru.core import __appname__, __version__
from dupeguru.hscommon import loc, trans


@pytest.mark.parametrize(
    ("saved", "system", "expected"),
    [
        ("pl_PL", "fr_FR", "pl"),
        ("pl", "fr_FR", "pl"),
        ("ga", "fr_FR", "ga"),
        ("unknown", "fr_FR", "en"),
        (None, "pt_BR", "pt_BR"),
        ("", "zh_CN", "zh_CN"),
        (None, "zh_TW", "zh_TW"),
        (None, "pl_PL", "pl"),
        (None, "ar_SA", "ar"),
        (None, "fr_CA", "fr"),
        (None, "nb_NO", "nb"),
        (None, "ga_IE", "ga"),
        (None, "C", "en"),
    ],
)
def test_resolve_language(saved, system, expected):
    assert trans.resolve_language(saved, system) == expected


@pytest.mark.parametrize("linux", [False, True])
def test_get_locale_name_preserves_regional_posix_name(monkeypatch, linux):
    monkeypatch.setattr(trans, "ISLINUX", linux)
    suffix = ".UTF-8" if linux else ""
    assert trans.get_locale_name("pl") == f"pl_PL{suffix}"
    assert trans.get_locale_name("pl_PL") == f"pl_PL{suffix}"
    assert trans.get_locale_name("zh_TW") == f"zh_TW{suffix}"
    assert trans.get_locale_name("unknown") is None


def test_shipped_catalogs_have_locale_mappings():
    locales = Path(__file__).resolve().parents[3] / "locale"
    shipped = {path.parent.parent.name for path in locales.glob("*/LC_MESSAGES/core.po")}
    assert shipped
    assert all(trans.get_locale_name(code) is not None for code in shipped)


def test_generate_pot_preserves_unicode_msgids(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "labels.py").write_text('tr("Norwegian Bokmål")\ntr("繁體中文")\n', encoding="utf-8")
    pot = tmp_path / "ui.pot"

    loc.generate_pot([str(source)], pot, ["tr"])

    assert {entry.msgid for entry in polib.pofile(str(pot))} == {"Norwegian Bokmål", "繁體中文"}


@pytest.mark.parametrize("merge", [False, True])
def test_generate_pot_writes_standard_header(tmp_path, merge):
    (tmp_path / "labels.py").write_text('tr("Label")\n', encoding="utf-8")
    pot = tmp_path / "ui.pot"
    pot.write_text('msgid ""\nmsgstr ""\n"POT-Creation-Date: old\\n"\n', encoding="utf-8")

    loc.generate_pot([str(tmp_path)], pot, ["tr"], merge=merge)

    catalog = polib.pofile(str(pot))
    assert catalog.header.splitlines() == [
        f"Translation template for {__appname__} (ui).",
        "SPDX-License-Identifier: GPL-3.0-only",
    ]
    assert catalog.metadata == {
        "Project-Id-Version": f"{__appname__} {__version__}",
        "Report-Msgid-Bugs-To": "https://github.com/arsenetar/dupeguru/issues",
        "MIME-Version": "1.0",
        "Content-Type": "text/plain; charset=UTF-8",
        "Content-Transfer-Encoding": "8bit",
    }


def test_generate_pot_flags_follow_formatting_calls(tmp_path):
    (tmp_path / "labels.py").write_text(
        'tr("Count: %d") % count\n'
        'tr("Name: {}").format(name)\n'
        'job.iter_with_progress(items, tr("Read %d/%d"))\n'
        "# xgettext: placeholders:%d:%r\n"
        'tr("Type %d or %r")\n'
        'tr("Literal {}")\n',
        encoding="utf-8",
    )
    pot = tmp_path / "ui.pot"
    loc.generate_pot([str(tmp_path)], pot, ["tr"], merge=True)

    assert {entry.msgid: entry.flags for entry in polib.pofile(str(pot))} == {
        "Count: %d": ["python-format"],
        "Name: {}": ["python-brace-format"],
        "Read %d/%d": ["python-format"],
        "Type %d or %r": ["placeholders:%d:%r"],
        "Literal {}": [],
    }


def test_generate_pot_reads_source_annotations(tmp_path):
    labels = tmp_path / "labels.py"
    labels.write_text(
        "# xgettext: python-format\n"
        "# xgettext: safe-html, placeholders:%d:%r\n"
        "tr(\n"
        '    "<a>Type %d or %r</a>"\n'
        ")\n"
        'tr("Inline")  # xgettext: safe-html\n'
        'tr("Unflagged")\n'
        'tr("# xgettext: not-a-comment")\n',
        encoding="utf-8",
    )
    pot = tmp_path / "ui.pot"
    loc.generate_pot([str(tmp_path)], pot, ["tr"], merge=True)

    assert {entry.msgid: entry.flags for entry in polib.pofile(str(pot))} == {
        "<a>Type %d or %r</a>": ["placeholders:%d:%r", "python-format", "safe-html"],
        "Inline": ["safe-html"],
        "Unflagged": [],
        "# xgettext: not-a-comment": [],
    }

    labels.write_text('tr("Inline")\n', encoding="utf-8")
    loc.generate_pot([str(tmp_path)], pot, ["tr"], merge=True)
    assert polib.pofile(str(pot)).find("Inline").flags == []


@pytest.mark.skipif(not all(shutil.which(tool) for tool in ("msgmerge", "msgattrib")), reason="GNU gettext required")
def test_merge_pots_preserves_translation_and_removes_obsolete(tmp_path):
    dest = tmp_path / "fr" / "LC_MESSAGES"
    dest.mkdir(parents=True)
    po_path = dest / "core.po"
    pot_path = tmp_path / "core.pot"
    po = polib.POFile()
    po.metadata = {"Content-Type": "text/plain; charset=UTF-8", "Language": "fr"}
    po.append(polib.POEntry(msgid="Name: {}", msgstr="Nom : {}"))
    po.append(polib.POEntry(msgid="Removed", msgstr="Supprimé"))
    po.save(str(po_path))
    pot = polib.POFile()
    pot.metadata = {"Content-Type": "text/plain; charset=UTF-8"}
    pot.append(polib.POEntry(msgid="Name: {}", flags=["python-brace-format"]))
    pot.save(str(pot_path))

    loc.merge_pots_into_pos(str(tmp_path))

    merged = polib.pofile(str(po_path))
    assert [(entry.msgid, entry.msgstr, entry.flags) for entry in merged] == [
        ("Name: {}", "Nom : {}", ["python-brace-format"])
    ]
    assert merged.metadata["Language"] == "fr"
    first_merge = po_path.read_bytes()
    loc.merge_pots_into_pos(str(tmp_path))
    assert po_path.read_bytes() == first_merge
