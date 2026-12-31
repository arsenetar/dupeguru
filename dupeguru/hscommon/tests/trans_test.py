# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

from pathlib import Path

import polib
import pytest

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
