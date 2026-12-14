# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

"""Which results are linked files: hard links, targets of symlinks, files reached through a
linked folder. The results window marks them, since deleting such a file doesn't do what
deleting a copy does: a hard link's space is only freed with its last name, and deleting a
symlink's target breaks the symlink.
"""

import os
import stat
import sys
from typing import Dict, List, Optional, Tuple

from hscommon.trans import tr

HARD_LINK = "hard_link"
SYMLINK_TARGET = "symlink_target"
LINKED_FOLDER = "linked_folder"

# Longest list of paths a tooltip shows; the rest are counted.
MAX_LISTED_PATHS = 10


class LinkMark:
    """What the results window shows for a linked file.

    ``pair`` numbers, from 0 in the group's order, the set of rows of the group that are
    this same file; None when no other row of the group is.
    """

    def __init__(self, kind: str, pair: Optional[int], tooltip: str) -> None:
        self.kind = kind
        self.pair = pair
        self.tooltip = tooltip

    def __repr__(self) -> str:
        return f"<LinkMark {self.kind} pair={self.pair}>"


def _comparable(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _is_folder_link(path: str) -> bool:
    """Returns whether ``path`` is a symlink or a junction, but not a mounted volume."""
    try:
        if os.path.islink(path):
            return True
        reparse_tag = getattr(os.lstat(path), "st_reparse_tag", 0)
    except OSError:
        return False
    if not reparse_tag or reparse_tag != getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None):
        return False
    # A volume mounted in a folder has the same tag as a junction; it leads to no other path.
    try:
        return not os.readlink(path).startswith(("\\\\?\\Volume{", "\\??\\Volume{"))
    except (OSError, ValueError):
        return True


def _windows_hard_link_names(path: str) -> List[str]:
    """Every name of the file at ``path``, as Windows lists them."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.FindFirstFileNameW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPWSTR,
    ]
    kernel32.FindFirstFileNameW.restype = wintypes.HANDLE
    kernel32.FindNextFileNameW.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR]
    kernel32.FindNextFileNameW.restype = wintypes.BOOL
    kernel32.FindClose.argtypes = [wintypes.HANDLE]
    kernel32.GetVolumePathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    kernel32.GetVolumePathNameW.restype = wintypes.BOOL
    invalid_handle = wintypes.HANDLE(-1).value
    error_more_data = 234

    volume = ctypes.create_unicode_buffer(1024)
    if not kernel32.GetVolumePathNameW(path, volume, len(volume)):
        return []
    names = []
    size = 1024
    buffer = ctypes.create_unicode_buffer(size)
    length = wintypes.DWORD(size)
    handle = kernel32.FindFirstFileNameW(path, 0, ctypes.byref(length), buffer)
    if handle == invalid_handle and ctypes.get_last_error() == error_more_data:
        buffer = ctypes.create_unicode_buffer(length.value)
        handle = kernel32.FindFirstFileNameW(path, 0, ctypes.byref(length), buffer)
    if handle == invalid_handle:
        return []
    try:
        while True:
            # The names are given from the volume's root, without the volume itself.
            names.append(os.path.join(volume.value, buffer.value.lstrip("\\")))
            length = wintypes.DWORD(len(buffer))
            if kernel32.FindNextFileNameW(handle, ctypes.byref(length), buffer):
                continue
            if ctypes.get_last_error() != error_more_data:
                break
            buffer = ctypes.create_unicode_buffer(length.value)
            if not kernel32.FindNextFileNameW(handle, ctypes.byref(length), buffer):
                break
    finally:
        kernel32.FindClose(handle)
    return names


def hard_link_names(path: str) -> List[str]:
    """Every name of the file at ``path`` that the system can list: on Windows all of them,
    elsewhere none, since only a walk of the whole filesystem would find them."""
    if sys.platform != "win32":
        return []
    try:
        return _windows_hard_link_names(path)
    except (OSError, AttributeError, ValueError):
        return []


def _path_list(header: str, paths: List[str]) -> str:
    lines = [header] + paths[:MAX_LISTED_PATHS]
    if len(paths) > MAX_LISTED_PATHS:
        lines.append(tr("and {} more").format(len(paths) - MAX_LISTED_PATHS))
    return "\n".join(lines)


class LinkInspector:
    """Finds the link marks of the results, reading the filesystem only for the rows asked
    about and keeping what it read until :meth:`clear`."""

    def __init__(self) -> None:
        #: The symlinks to files met by the last scan, by the comparable real path of their
        #: target. Symlinks elsewhere can't be known: nothing maps a file to the links to it.
        self.symlinks: Dict[str, List[str]] = {}
        self._identities: Dict[str, Optional[Tuple[int, int, int]]] = {}
        self._folder_links: Dict[str, Optional[str]] = {}
        self._pairs: Dict[int, Tuple[object, Dict[int, int]]] = {}

    def clear(self) -> None:
        """Forgets what was read, for when the results or the files may have changed."""
        self._identities.clear()
        self._folder_links.clear()
        self._pairs.clear()

    def _identity(self, path: str) -> Optional[Tuple[int, int, int]]:
        """``(device, inode, link count)`` of the file at ``path``, None if it can't be read."""
        if path not in self._identities:
            try:
                st = os.stat(path)
                self._identities[path] = (st.st_dev, st.st_ino, st.st_nlink)
            except (OSError, ValueError):
                self._identities[path] = None
        return self._identities[path]

    def folder_link(self, folder: str) -> Optional[str]:
        """The linked folder (symlink or junction) that ``folder`` is reached through, the
        one nearest to the root if there are several, or None."""
        if folder not in self._folder_links:
            parent = os.path.dirname(folder)
            found = self.folder_link(parent) if parent and parent != folder else None
            if found is None and _is_folder_link(folder):
                found = folder
            self._folder_links[folder] = found
        return self._folder_links[folder]

    def _group_pairs(self, group) -> Dict[int, int]:
        """The pair number of each file of ``group`` (by ``id``) that another file of the
        group is the same as, numbered in the group's order."""
        cached = self._pairs.get(id(group))
        # The group is kept with its pairs, so that its id can't be reused by another one.
        if cached is not None and cached[0] is group:
            return cached[1]
        by_identity: Dict[Tuple[int, int], List[object]] = {}
        for file in group:
            identity = self._identity(str(file.path))
            if identity is not None:
                by_identity.setdefault(identity[:2], []).append(file)
        pairs = {}
        for files in by_identity.values():
            if len(files) > 1:
                number = len(set(pairs.values()))
                for file in files:
                    pairs[id(file)] = number
        self._pairs[id(group)] = (group, pairs)
        return pairs

    def mark(self, group, file) -> Optional[LinkMark]:
        """The link mark of ``file``, a member of ``group``, or None if it isn't linked."""
        path = str(file.path)
        identity = self._identity(path)
        if identity is None:
            return None
        link_count = identity[2]
        pair = self._group_pairs(group).get(id(file))
        symlinks = self.symlinks.get(_comparable(os.path.realpath(path))) if self.symlinks else None
        folder_link = self.folder_link(os.path.dirname(path))
        if link_count < 2 and pair is None and not symlinks and folder_link is None:
            return None

        parts = []
        # Reached through a linked folder, the file's own name differs from its path here.
        listed = {_comparable(path), _comparable(os.path.realpath(path))}
        if pair is not None:
            same = [str(f.path) for f in group if f is not file and self._group_pairs(group).get(id(f)) == pair]
            listed.update(_comparable(p) for p in same)
            parts.append(_path_list(tr("The same file is also in this group as:"), same))
        if link_count > 1:
            others = [name for name in hard_link_names(path) if _comparable(name) not in listed]
            header = tr("This file has {} names (hard links).").format(link_count)
            if others:
                parts.append(_path_list(header + " " + tr("Its other names:"), others))
            else:
                parts.append(header)
        if symlinks:
            parts.append(_path_list(tr("Symlinks to this file in the scanned folders:"), symlinks))
        if folder_link is not None:
            parts.append(
                tr("Listed through the linked folder {}, which leads to {}.").format(
                    folder_link, os.path.realpath(folder_link)
                )
            )

        if link_count > 1:
            kind = HARD_LINK
        elif symlinks:
            kind = SYMLINK_TARGET
        else:
            # Also a file listed twice in the group, directly and through a linked folder.
            kind = LINKED_FOLDER
        return LinkMark(kind, pair, "\n\n".join(parts))
