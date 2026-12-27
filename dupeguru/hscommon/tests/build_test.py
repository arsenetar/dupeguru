# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

import locale
import subprocess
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


def test_find_rcc_prefers_versioned_qt6(monkeypatch):
    from dupeguru.hscommon import build

    monkeypatch.delenv("RCC", raising=False)
    monkeypatch.setattr(build.op, "isfile", lambda path: False)
    monkeypatch.setattr(build.os, "access", lambda path, mode: True)
    monkeypatch.setattr(
        build.shutil,
        "which",
        lambda name: {
            "qt6-rcc": "/fake/qt6-rcc",
            "rcc6": "/fake/rcc6",
            "rcc": "/fake/rcc",
        }.get(name),
    )

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, stdout="rcc 6.8.3\n", stderr="")

    monkeypatch.setattr(build.subprocess, "run", fake_run)

    assert build.find_rcc() == "/fake/qt6-rcc"


def test_find_rcc_rejects_qt5_version(monkeypatch):
    from dupeguru.hscommon import build

    monkeypatch.delenv("RCC", raising=False)
    monkeypatch.setattr(build.op, "isfile", lambda path: False)
    monkeypatch.setattr(build.os, "access", lambda path, mode: True)
    monkeypatch.setattr(
        build.shutil,
        "which",
        lambda name: {
            "qt6-rcc": "/fake/qt5-rcc",
            "rcc6": "/fake/qt5-rcc6",
            "rcc": "/fake/qt6-rcc",
        }.get(name),
    )

    def fake_run(args, **kwargs):
        if args[0] == "/fake/qt6-rcc":
            return subprocess.CompletedProcess(args, 0, stdout="rcc 6.8.3\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="rcc 5.15.2\n", stderr="")

    monkeypatch.setattr(build.subprocess, "run", fake_run)

    assert build.find_rcc() == "/fake/qt6-rcc"
