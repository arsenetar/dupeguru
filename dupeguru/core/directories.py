# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2017 Virgil Dupras
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

import logging
import os
from pathlib import Path
from xml.etree import ElementTree as ET

from dupeguru.core import fs
from dupeguru.hscommon.jobprogress import job
from dupeguru.hscommon.trans import tr
from dupeguru.hscommon.util import FileOrPath

__all__ = [
    "Directories",
    "DirectoryState",
    "AlreadyThereError",
    "InvalidPathError",
    "UnreachablePathError",
]


def _real_path(path) -> str:
    """``path`` with its links resolved, in the case reported by the operating system."""
    return os.path.realpath(path)


class DirectoryState:
    """Enum describing how a folder should be considered.

    * DirectoryState.Normal: Scan all files normally
    * DirectoryState.Reference: Scan files, but make sure never to delete any of them
    * DirectoryState.Excluded: Don't scan this folder
    """

    NORMAL = 0
    REFERENCE = 1
    EXCLUDED = 2


class AlreadyThereError(Exception):
    """The path being added is already in the directory list"""


class InvalidPathError(Exception):
    """The path being added is invalid"""


class UnreachablePathError(InvalidPathError):
    """The path being added can't be probed at all

    We don't know whether it exists: it might be a disconnected network share, or a folder
    we don't have the permission to access.
    """


class Directories:
    """Holds user folder selection.

    Manages the selection that the user make through the folder selection dialog. It also manages
    folder states, and how recursion applies to them.

    Then, when the user starts the scan, :meth:`get_files` is called to retrieve all files (wrapped
    in :mod:`dupeguru.core.fs`) that have to be scanned according to the chosen folders/states.
    """

    # ---Override
    def __init__(self, exclude_list=None):
        self._dirs = []
        # {path: state}
        self.states = {}
        self._default_states = set()
        self._exclude_list = exclude_list
        self.app_mode = None
        self.scan_type = None

    def __contains__(self, path):
        for p in self._dirs:
            if path == p or p in path.parents:
                return True
        return False

    def __delitem__(self, key):
        self._dirs.__delitem__(key)

    def __getitem__(self, key):
        return self._dirs.__getitem__(key)

    def __len__(self):
        return len(self._dirs)

    # ---Private
    def _default_state_for_path(self, path):
        # New logic with regex filters
        if self._exclude_list is not None and self._exclude_list.mark_count > 0:
            # We iterate even if we only have one item here
            for denied_path_re in self._exclude_list.compiled:
                if denied_path_re.match(str(path.name)):
                    return DirectoryState.EXCLUDED
            return DirectoryState.NORMAL
        # Override this in subclasses to specify the state of some special folders.
        if path.name.startswith("."):
            return DirectoryState.EXCLUDED
        return DirectoryState.NORMAL

    @staticmethod
    def _state_scan_priority(state):
        if state == DirectoryState.REFERENCE:
            return 0
        if state == DirectoryState.NORMAL:
            return 1
        return 2

    def _path_scan_priority(self, path):
        return self._state_scan_priority(self.get_state(Path(path)))

    def _pop_highest_priority_link(self, linked):
        index = min(range(len(linked)), key=lambda i: self._path_scan_priority(linked[i]))
        return linked.pop(index)

    def _should_skip_dirs(self, state, root_path):
        # If we have no un-excluded dirs under this directory, skip going deeper.
        return state == DirectoryState.EXCLUDED and not any(
            p.parts[: len(root_path.parts)] == root_path.parts for p in self.states
        )

    def _get_subdirectory_files(self, item, fileclasses, j, real_path, walked, linked, skip_dirs):
        if skip_dirs:
            return
        if fs.is_link(item):
            linked.append(item.path)
            return
        item_real_path = os.path.join(real_path, item.name)
        yield from self._get_files(item.path, fileclasses, j, item_real_path, walked, linked)

    def _get_file(self, item, from_path, state, fileclasses):
        if state == DirectoryState.EXCLUDED:
            return None
        if (
            self._exclude_list is not None
            and self._exclude_list.mark_count
            and self._exclude_list.is_excluded(str(from_path), item.name)
        ):
            return None
        file = fs.get_file(item, fileclasses=fileclasses)
        if file:
            file.is_ref = state == DirectoryState.REFERENCE
        return file

    def _get_files(self, from_path, fileclasses, j, real_path, walked, linked):
        # A folder reached through a symlink or a junction is the same folder as its target:
        # walking both would list each of its files twice, and the scan would then offer to
        # delete a file as a duplicate of itself. ``walked`` holds the real path of each folder
        # walked, split by whether its state excludes it so that an excluded walk doesn't block
        # an included alias. The folders behind links wait in ``linked`` until everything else is
        # walked, so that a file keeps its own path when it can be reached without a link.
        root_path = Path(from_path)
        state = self.get_state(root_path)
        walk_key = (real_path, state != DirectoryState.EXCLUDED)
        if walk_key in walked:
            return
        walked.add(walk_key)
        try:
            with os.scandir(from_path) as iter:
                skip_dirs = self._should_skip_dirs(state, root_path)
                count = 0
                for item in iter:
                    j.check_if_cancelled()
                    try:
                        if item.is_dir():
                            yield from self._get_subdirectory_files(
                                item, fileclasses, j, real_path, walked, linked, skip_dirs
                            )
                            continue
                        file = self._get_file(item, from_path, state, fileclasses)
                        if file:
                            count += 1
                            yield file
                    except (OSError, fs.InvalidPath):
                        pass
                logging.debug("Collected %d files in folder", count)
        except OSError:
            pass

    def _get_folders(self, from_folder, j):
        j.check_if_cancelled()
        try:
            for subfolder in from_folder.subfolders:
                yield from self._get_folders(subfolder, j)
            state = self.get_state(from_folder.path)
            if state != DirectoryState.EXCLUDED:
                from_folder.is_ref = state == DirectoryState.REFERENCE
                logging.debug("Yielding Folder state: %d", state)
                yield from_folder
        except (OSError, fs.InvalidPath):
            pass

    # ---Public
    def add_path(self, path):
        """Adds ``path`` to self, if not already there.

        Raises :exc:`AlreadyThereError` if ``path`` is already in self. If path is a directory
        containing some of the directories already present in self, ``path`` will be added, but all
        directories under it will be removed. Can also raise :exc:`InvalidPathError` if ``path``
        does not exist, or its :exc:`UnreachablePathError` subclass if we can't even tell whether
        it exists.

        :param Path path: path to add
        """
        if path in self:
            raise AlreadyThereError()
        try:
            if not path.exists():
                raise InvalidPathError(f"'{path}' does not exist")
        except OSError as e:
            # Path.exists() only swallows a handful of "not found" errors. Anything else
            # (unreachable network share, unauthenticated SMB guest access, permission
            # denied, ...) propagates and would otherwise crash our callers.
            raise UnreachablePathError(f"'{path}' could not be probed: {e}") from e
        self._dirs = [p for p in self._dirs if path not in p.parents]
        self._dirs.append(path)

    @staticmethod
    def get_subfolders(path):
        """Returns a sorted list of paths corresponding to subfolders in ``path``.

        :param Path path: get subfolders from there
        :rtype: list of Path
        """
        try:
            subpaths = [p for p in path.glob("*") if p.is_dir()]
            subpaths.sort(key=lambda x: x.name.lower())
            return subpaths
        except OSError:
            return []

    def get_files(self, fileclasses=None, j=job.nulljob):
        """Returns a list of all files that are not excluded.

        Returned files also have their ``is_ref`` attr set if applicable.
        """
        if fileclasses is None:
            fileclasses = [fs.File]
        file_count = 0
        walked = set()
        linked = []
        # The added folders reached without a link first, as with the folders found in them.
        paths = sorted(
            self._dirs,
            key=lambda path: (
                os.path.normcase(_real_path(path)) != os.path.normcase(os.path.abspath(path)),
                self._path_scan_priority(path),
            ),
        )
        while paths or linked:
            path = paths.pop(0) if paths else self._pop_highest_priority_link(linked)
            for file in self._get_files(path, fileclasses, j, _real_path(path), walked, linked):
                file_count += 1
                if not isinstance(j, job.NullJob):
                    j.set_progress(-1, tr("Collected {} files to scan").format(file_count))
                yield file

    def get_folders(self, folderclass=None, j=job.nulljob):
        """Returns a list of all folders that are not excluded.

        Returned folders also have their ``is_ref`` attr set if applicable.
        """
        if folderclass is None:
            folderclass = fs.Folder
        folder_count = 0
        for path in self._dirs:
            from_folder = folderclass(path)
            for folder in self._get_folders(from_folder, j):
                folder_count += 1
                if not isinstance(j, job.NullJob):
                    j.set_progress(-1, tr("Collected {} folders to scan").format(folder_count))
                yield folder

    def get_state(self, path):
        """Returns the state of ``path``.

        :rtype: :class:`DirectoryState`
        """
        # direct match? easy result.
        if path in self.states:
            return self.states[path]
        state = self._default_state_for_path(path)
        # Save non-default states in cache, necessary for _get_files()
        if state != DirectoryState.NORMAL:
            self.states[path] = state
            self._default_states.add(path)
            return state
        # find the longest parent path that is in states and return that state if found
        # NOTE: path.parents is ordered longest to shortest
        for parent_path in path.parents:
            if parent_path in self.states:
                return self.states[parent_path]
        return state

    def has_any_file(self):
        """Returns whether selected folders contain any file.

        Because it stops at the first file it finds, it's much faster than get_files().

        :rtype: bool
        """
        try:
            next(self.get_files())
            return True
        except StopIteration:
            return False

    def load_from_file(self, infile):
        """Load folder selection from ``infile``.

        :param file infile: path or file pointer to XML generated through :meth:`save_to_file`
        """
        self.app_mode = None
        self.scan_type = None
        try:
            root = ET.parse(infile).getroot()
        except Exception:
            return
        try:
            if "app_mode" in root.attrib:
                self.app_mode = int(root.attrib["app_mode"])
            if "scan_type" in root.attrib:
                self.scan_type = int(root.attrib["scan_type"])
        except (TypeError, ValueError):
            pass
        for rdn in root.iter("root_directory"):
            attrib = rdn.attrib
            if "path" not in attrib:
                continue
            path = attrib["path"]
            try:
                self.add_path(Path(path))
            except AlreadyThereError:
                # Not a failure: the file we're loading has both a folder and one of its
                # subfolders in it, and add_path() legitimately keeps only the parent.
                logging.debug("Directory %s is already covered by another one", path)
            except (InvalidPathError, OSError, ValueError) as e:
                # Don't let a folder that became unavailable since the last session
                # (unplugged drive, disconnected network share, malformed path, ...)
                # prevent the rest of the selection from loading.
                logging.warning("Could not load directory %s from the last session: %s", path, e)
        for sn in root.iter("state"):
            attrib = sn.attrib
            if not ("path" in attrib and "value" in attrib):
                continue
            path = Path(attrib["path"])
            state = attrib["value"]
            self.states[path] = int(state)
            self._default_states.discard(path)

    def save_to_file(self, outfile, app_mode=None, scan_type=None):
        """Save folder selection as XML to ``outfile``.

        :param file outfile: path or file pointer to XML file to save to.
        :param int app_mode: optional application mode to store with the list.
        :param int scan_type: optional scan type to store with the list.
        """
        if app_mode is None:
            app_mode = self.app_mode
        if scan_type is None:
            scan_type = self.scan_type
        with FileOrPath(outfile, "wb") as fp:
            root = ET.Element("directories")
            if app_mode is not None:
                root.set("app_mode", str(int(app_mode)))
            if scan_type is not None:
                root.set("scan_type", str(int(scan_type)))
            for root_path in self:
                root_path_node = ET.SubElement(root, "root_directory")
                root_path_node.set("path", str(root_path))
            for path, state in self.states.items():
                if path in self._default_states:
                    continue
                state_node = ET.SubElement(root, "state")
                state_node.set("path", str(path))
                state_node.set("value", str(state))
            tree = ET.ElementTree(root)
            tree.write(fp, encoding="utf-8")

    def set_state(self, path, state):
        """Set the state of folder at ``path``.

        :param Path path: path of the target folder
        :param state: state to set folder to
        :type state: :class:`DirectoryState`
        """
        if self.get_state(path) == state:
            return
        for iter_path in list(self.states.keys()):
            if path in iter_path.parents:
                del self.states[iter_path]
                self._default_states.discard(iter_path)
        self.states[path] = state
        self._default_states.discard(path)

    def forget_default_states(self):
        """Discard cached defaults so changed exclude rules take effect."""
        for path in self._default_states:
            self.states.pop(path, None)
        self._default_states.clear()
