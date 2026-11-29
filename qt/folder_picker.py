# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

"""Pick several folders at once in Windows' own folder dialog.

Qt's native folder dialog takes one folder only. Windows' IFileOpenDialog takes several when
asked (FOS_PICKFOLDERS | FOS_ALLOWMULTISELECT), and follows shortcuts to folders. Neither Qt nor
pywin32 wraps that interface, so it is called through its vtable with ctypes.
"""

import ctypes
import logging
import os
import sys
from ctypes import wintypes
from typing import List, Optional

from PyQt5.QtCore import QFileInfo

FOS_PICKFOLDERS = 0x20
FOS_FORCEFILESYSTEM = 0x40
FOS_ALLOWMULTISELECT = 0x200
SIGDN_FILESYSPATH = 0x80058000 - 2**32  # as the signed int ctypes passes
ERROR_CANCELLED = 0x800704C7 - 2**32  # HRESULT_FROM_WIN32(ERROR_CANCELLED)
CLSCTX_INPROC_SERVER = 1

# vtable slots, counting IUnknown's three
IMODALWINDOW_SHOW = 3
IFILEDIALOG_SETOPTIONS = 9
IFILEDIALOG_GETOPTIONS = 10
IFILEDIALOG_SETFOLDER = 12
IFILEDIALOG_SETTITLE = 17
IFILEOPENDIALOG_GETRESULTS = 27
ISHELLITEMARRAY_GETCOUNT = 7
ISHELLITEMARRAY_GETITEMAT = 8
ISHELLITEM_GETDISPLAYNAME = 5
IUNKNOWN_RELEASE = 2


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, text: str):
        super().__init__()
        ctypes.oledll.ole32.CLSIDFromString(text, ctypes.byref(self))


def _method(obj: ctypes.c_void_p, slot: int, *argtypes):
    """The COM method in ``slot`` of ``obj``'s vtable, callable without ``obj``."""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    func = prototype(vtable[slot])
    return lambda *args: func(obj, *args)


def _release(obj: ctypes.c_void_p) -> None:
    if obj:
        _method(obj, IUNKNOWN_RELEASE)()


def _check(hr: int, what: str) -> None:
    if hr < 0:
        raise OSError(f"{what} failed: 0x{hr & 0xFFFFFFFF:08X}")


def pick_folders(hwnd: int, title: str, start_folder: str = "") -> Optional[List[str]]:
    """Let the user pick folders in Windows' folder dialog, owned by window ``hwnd``.

    Returns the picked folders (empty when cancelled), or None where the dialog isn't available,
    so that the caller can fall back to Qt's.
    """
    if sys.platform != "win32":
        return None
    ole32, shell32 = ctypes.oledll.ole32, ctypes.windll.shell32
    dialog, folder, results = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(
            ctypes.byref(GUID("{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}")),  # CLSID_FileOpenDialog
            None,
            CLSCTX_INPROC_SERVER,
            ctypes.byref(GUID("{D57C7288-D4AD-4768-BE02-9D969532D960}")),  # IID_IFileOpenDialog
            ctypes.byref(dialog),
        )
        options = wintypes.DWORD()
        _check(
            _method(dialog, IFILEDIALOG_GETOPTIONS, ctypes.POINTER(wintypes.DWORD))(ctypes.byref(options)), "GetOptions"
        )
        flags = options.value | FOS_PICKFOLDERS | FOS_ALLOWMULTISELECT | FOS_FORCEFILESYSTEM
        _check(_method(dialog, IFILEDIALOG_SETOPTIONS, wintypes.DWORD)(flags), "SetOptions")
        _check(_method(dialog, IFILEDIALOG_SETTITLE, wintypes.LPCWSTR)(title), "SetTitle")
        if start_folder:
            shell32.SHCreateItemFromParsingName.argtypes = [
                wintypes.LPCWSTR,
                ctypes.c_void_p,
                ctypes.POINTER(GUID),
                ctypes.POINTER(ctypes.c_void_p),
            ]
            iid_shellitem = GUID("{43826D1E-E718-42EE-BC55-A1E261C37BFE}")
            if (
                shell32.SHCreateItemFromParsingName(
                    start_folder, None, ctypes.byref(iid_shellitem), ctypes.byref(folder)
                )
                >= 0
            ):
                _method(dialog, IFILEDIALOG_SETFOLDER, ctypes.c_void_p)(folder)
        hr = _method(dialog, IMODALWINDOW_SHOW, wintypes.HWND)(hwnd)
        if hr == ERROR_CANCELLED:
            return []
        _check(hr, "Show")
        _check(
            _method(dialog, IFILEOPENDIALOG_GETRESULTS, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(results)),
            "GetResults",
        )
        count = wintypes.DWORD()
        _check(
            _method(results, ISHELLITEMARRAY_GETCOUNT, ctypes.POINTER(wintypes.DWORD))(ctypes.byref(count)), "GetCount"
        )
        paths = []
        for i in range(count.value):
            item = ctypes.c_void_p()
            get_item = _method(results, ISHELLITEMARRAY_GETITEMAT, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))
            _check(get_item(i, ctypes.byref(item)), "GetItemAt")
            try:
                name = ctypes.c_wchar_p()
                get_name = _method(item, ISHELLITEM_GETDISPLAYNAME, ctypes.c_int, ctypes.POINTER(ctypes.c_wchar_p))
                _check(get_name(SIGDN_FILESYSPATH, ctypes.byref(name)), "GetDisplayName")
                paths.append(name.value)
                # windll: CoTaskMemFree returns nothing, which oledll would read as an HRESULT
                ctypes.windll.ole32.CoTaskMemFree(ctypes.cast(name, ctypes.c_void_p))
            finally:
                _release(item)
        return paths
    except OSError as e:
        logging.warning("Windows' folder dialog is unavailable, using Qt's: %s", e)
        return None
    finally:
        _release(results)
        _release(folder)
        _release(dialog)


def resolve_folder_shortcut(path: str) -> str:
    """The folder a shortcut (.lnk) points to, or ``path`` itself if it isn't one.

    On Windows Qt reports shortcuts as symbolic links, and resolves them; elsewhere a path ending
    in .lnk is just a file.
    """
    info = QFileInfo(path)
    if path.lower().endswith(".lnk") and info.isSymLink():
        target = info.symLinkTarget()
        if target and QFileInfo(target).isDir():
            return os.path.normpath(target)  # Qt gives forward slashes
    return path
