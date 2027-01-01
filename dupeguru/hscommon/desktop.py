# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2013 Virgil Dupras
# SPDX-FileCopyrightText: 2015 Hardcoded Software
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import ctypes
import logging
import os.path as op
import sys
from ctypes import wintypes
from enum import Enum
from os import PathLike


class SpecialFolder(Enum):
    APPDATA = 1
    CACHE = 2


def open_url(url: str) -> None:
    """Open ``url`` with the default browser."""
    _open_url(url)


def open_path(path: PathLike) -> None:
    """Open ``path`` with its associated application."""
    _open_path(str(path))


def reveal_path(path: PathLike) -> None:
    """Open the folder containing ``path`` with the default file browser."""
    _reveal_path(str(path))


def special_folder_path(special_folder: SpecialFolder, portable: bool = False) -> str:
    """Returns the path of ``special_folder``.

    ``special_folder`` is a SpecialFolder.* const. The result is the special folder for the current
    application. The running process' application info is used to determine relevant information.

    You can override the application name with ``appname``. This argument is ingored under Qt.
    """
    return _special_folder_path(special_folder, portable=portable)


def _select_in_explorer(path: str) -> bool:
    """Show ``path`` selected in Windows Explorer, even in a folder it hasn't listed yet.

    Return False if the shell couldn't do it, so the caller can fall back to explorer.exe.
    """
    if sys.platform != "win32":
        return False

    shell32 = ctypes.windll.shell32
    ole32 = ctypes.windll.ole32
    shell32.SHParseDisplayName.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.ULONG,
        ctypes.c_void_p,
    ]
    shell32.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.DWORD]
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None

    com_initialized = ole32.CoInitialize(None) >= 0
    try:
        pidl = ctypes.c_void_p()
        if shell32.SHParseDisplayName(path, None, ctypes.byref(pidl), 0, None) < 0:
            return False
        try:
            # With no child items, the absolute item ID is the one item to select.
            return shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0) >= 0
        finally:
            ole32.CoTaskMemFree(pidl)
    finally:
        if com_initialized:
            ole32.CoUninitialize()


try:
    import subprocess

    from PyQt6.QtCore import QStandardPaths, QUrl
    from PyQt6.QtGui import QDesktopServices

    from dupeguru.core.util import executable_folder
    from dupeguru.hscommon.plat import ISOSX, ISWINDOWS
    from dupeguru.qt.util import get_appdata

    def _open_url(url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    def _open_path(path: str) -> None:
        url = QUrl.fromLocalFile(str(path))
        QDesktopServices.openUrl(url)

    def _reveal_path(path: str) -> None:
        if ISWINDOWS:
            absolute_path = op.abspath(path)
            if not _select_in_explorer(absolute_path):
                subprocess.run(["explorer", "/select,", absolute_path])
        elif ISOSX:
            subprocess.run(["open", "-R", op.abspath(path)])
        else:
            _open_path(op.dirname(str(path)))

    def _special_folder_path(special_folder: SpecialFolder, portable: bool = False) -> str:
        if special_folder == SpecialFolder.CACHE:
            if ISWINDOWS and portable:
                folder = op.join(executable_folder(), "cache")
            else:
                folder = QStandardPaths.standardLocations(QStandardPaths.StandardLocation.CacheLocation)[0]
        else:
            folder = get_appdata(portable)
        return folder

except ImportError:
    # We're either running tests, and these functions don't matter much or we're in a really
    # weird situation. Let's just have dummy fallbacks.
    logging.warning("Can't setup desktop functions!")

    def _open_url(url: str) -> None:
        # Dummy for tests
        pass

    def _open_path(path: str) -> None:
        # Dummy for tests
        pass

    def _reveal_path(path: str) -> None:
        # Dummy for tests
        pass

    def _special_folder_path(special_folder: SpecialFolder, portable: bool = False) -> str:
        return "/tmp"
