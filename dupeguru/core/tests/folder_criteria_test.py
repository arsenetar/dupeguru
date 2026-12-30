# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

from pathlib import PurePosixPath, PureWindowsPath

import pytest

from dupeguru.core.prioritize import FolderCategory


class Dupe:
    def __init__(self, folder):
        self.folder_path = folder


def relative_to_answer(folder, crit):
    try:
        folder.relative_to(crit)
    except ValueError:
        return 1
    return 0


@pytest.mark.parametrize(
    "cls, folders",
    [
        (
            PureWindowsPath,
            [r"C:\Photos", r"C:\Photos\2020", r"C:\photos\2020\a", r"C:\Photos\20201", r"D:\Photos", r"C:\Other"],
        ),
        (PurePosixPath, ["/photos", "/photos/2020", "/photos/2020/a", "/photos/20201", "/Photos", "/other"]),
        (PurePosixPath, ["", "/", "photos", "photos/2020", "/photos"]),
    ],
)
def test_same_answers_as_relative_to(cls, folders):
    paths = [cls(f) for f in folders]
    category = FolderCategory(results=None)
    for folder in paths:
        dupe = Dupe(folder)
        for crit in paths:
            assert category.sort_key(dupe, crit) == relative_to_answer(folder, crit), (folder, crit)


def test_folder_is_worked_out_once_per_dupe():
    class CountingDupe:
        def __init__(self, folder):
            self.folder = PurePosixPath(folder)
            self.calls = 0

        @property
        def folder_path(self):
            self.calls += 1
            return self.folder

    category = FolderCategory(results=None)
    photos = CountingDupe("/photos/2020")
    other = CountingDupe("/other")
    for crit in ["/photos", "/other", "/photos/2020"]:
        path = PurePosixPath(crit)
        for dupe in (photos, other):
            assert category.sort_key(dupe, path) == relative_to_answer(dupe.folder, path)
    assert photos.calls == other.calls == 1
