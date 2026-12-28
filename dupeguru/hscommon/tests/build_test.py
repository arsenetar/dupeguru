# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

import locale
from datetime import datetime, timedelta, timezone

import pytest

from dupeguru.hscommon.build import build_debian_changelog


@pytest.mark.parametrize("time_locale", ["C", "fr_FR.UTF-8"])
def test_build_debian_changelog_dates(tmp_path, time_locale):
    source = tmp_path / "changelog"
    source.write_text("=== 4.3.1 (2022-07-08)\n* Fix cache handling\n", encoding="utf-8")
    dest = tmp_path / "debian-changelog"
    previous_locale = locale.setlocale(locale.LC_TIME)
    try:
        try:
            locale.setlocale(locale.LC_TIME, time_locale)
        except locale.Error:
            pytest.skip(f"{time_locale} locale is not installed")

        build_debian_changelog(source, dest, "dupeguru")
        assert "  Fri, 08 Jul 2022 00:00:00 +0000\n" in dest.read_text(encoding="utf-8")

        snapshot_date = datetime(2023, 1, 2, 20, 30, tzinfo=timezone(timedelta(hours=-8)))
        build_debian_changelog(source, dest, "dupeguru", fix_date=snapshot_date)
        assert "  Mon, 02 Jan 2023 00:00:00 +0000\n" in dest.read_text(encoding="utf-8")
    finally:
        locale.setlocale(locale.LC_TIME, previous_locale)


def test_build_debian_changelog_empty(tmp_path):
    source = tmp_path / "changelog"
    source.write_text("", encoding="utf-8")
    dest = tmp_path / "debian-changelog"

    build_debian_changelog(source, dest, "dupeguru")

    assert dest.read_text(encoding="utf-8") == ""


def test_build_debian_changelog_invalid_date(tmp_path):
    source = tmp_path / "changelog"
    source.write_text("=== 4.3.1 (2022-07-32)\n* Fix cache handling\n", encoding="utf-8")
    dest = tmp_path / "debian-changelog"

    with pytest.raises(ValueError, match="does not match format|unconverted data remains"):
        build_debian_changelog(source, dest, "dupeguru")

    assert not dest.exists()
