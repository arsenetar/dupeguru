from pathlib import PurePosixPath, PureWindowsPath

import pytest

from core.prioritize import FolderCategory


class Dupe:
    def __init__(self, folder):
        self.folder_path = folder


def relative_to_answer(folder, crit):
    # What sort_key answered before it kept each dupe's folders in a set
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
    calls = []

    class Counting(Dupe):
        @property
        def folder_path(self):
            calls.append(1)
            return PurePosixPath("/photos/2020")

        @folder_path.setter
        def folder_path(self, value):
            pass

    category = FolderCategory(results=None)
    dupe = Counting(None)
    for crit in ["/photos", "/other", "/photos/2020"]:
        category.sort_key(dupe, PurePosixPath(crit))
    assert len(calls) == 1
