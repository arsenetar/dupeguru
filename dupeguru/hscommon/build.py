# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2009 Virgil Dupras
# SPDX-FileCopyrightText: 2015 Hardcoded Software
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors

"""This module is a collection of function to help in HS apps build process."""

import glob
import importlib
import os
import os.path as op
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from argparse import ArgumentParser
from datetime import datetime, time, timezone
from email.utils import format_datetime
from subprocess import Popen
from typing import Any, AnyStr, Callable, Dict, List, Union

from dupeguru.hscommon.plat import ISWINDOWS


def print_and_do(cmd: str) -> int:
    """Prints ``cmd`` and executes it in the shell."""
    print(cmd)
    p = Popen(cmd, shell=True)
    return p.wait()


def _perform(src: os.PathLike, dst: os.PathLike, action: Callable, actionname: str) -> None:
    if not op.lexists(src):
        print("Copying %s failed: it doesn't exist." % src)
        return
    if op.lexists(dst):
        if op.isdir(dst):
            shutil.rmtree(dst)
        else:
            os.remove(dst)
    print("{} {} --> {}".format(actionname, src, dst))
    action(src, dst)


def copy_file_or_folder(src: os.PathLike, dst: os.PathLike) -> None:
    if op.isdir(src):
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy(src, dst)


def move(src: os.PathLike, dst: os.PathLike) -> None:
    _perform(src, dst, os.rename, "Moving")


def copy(src: os.PathLike, dst: os.PathLike) -> None:
    _perform(src, dst, copy_file_or_folder, "Copying")


def _perform_on_all(pattern: AnyStr, dst: os.PathLike, action: Callable) -> None:
    # pattern is a glob pattern, example "folder/foo*". The file is moved directly in dst, no folder
    # structure from src is kept.
    filenames = glob.glob(pattern)
    for fn in filenames:
        destpath = op.join(dst, op.basename(fn))
        action(fn, destpath)


def move_all(pattern: AnyStr, dst: os.PathLike) -> None:
    _perform_on_all(pattern, dst, move)


def copy_all(pattern: AnyStr, dst: os.PathLike) -> None:
    _perform_on_all(pattern, dst, copy)


def filereplace(filename: os.PathLike, outfilename: Union[os.PathLike, None] = None, **kwargs) -> None:
    """Reads `filename`, replaces all {variables} in kwargs, and writes the result to `outfilename`."""
    if outfilename is None:
        outfilename = filename
    fp = open(filename, encoding="utf-8")
    contents = fp.read()
    fp.close()
    # We can't use str.format() because in some files, there might be {} characters that mess with it.
    for key, item in kwargs.items():
        contents = contents.replace(f"{{{key}}}", item)
    fp = open(outfilename, "wt", encoding="utf-8")
    fp.write(contents)
    fp.close()


def get_module_version(modulename: str) -> str:
    mod = importlib.import_module(modulename)
    return mod.__version__


def setup_package_argparser(parser: ArgumentParser):
    parser.add_argument(
        "--sign",
        dest="sign_identity",
        help="Sign app under specified identity before packaging (OS X only)",
    )
    parser.add_argument(
        "--nosign",
        action="store_true",
        dest="nosign",
        help="Don't sign the packaged app (OS X only)",
    )
    parser.add_argument(
        "--src-pkg",
        action="store_true",
        dest="src_pkg",
        help="Build a tar.gz of the current source.",
    )
    parser.add_argument(
        "--arch-pkg",
        action="store_true",
        dest="arch_pkg",
        help="Force Arch Linux packaging type, regardless of distro name.",
    )


# `args` come from an ArgumentParser updated with setup_package_argparser()
def package_cocoa_app_in_dmg(app_path: os.PathLike, destfolder: os.PathLike, args) -> None:
    # Rather than signing our app in XCode during the build phase, we sign it during the package
    # phase because running the app before packaging can modify it and we want to be sure to have
    # a valid signature.
    if args.sign_identity:
        sign_identity = f"Developer ID Application: {args.sign_identity}"
        result = print_and_do(f'codesign --force --deep --sign "{sign_identity}" "{app_path}"')
        if result != 0:
            print("ERROR: Signing failed. Aborting packaging.")
            return
    elif not args.nosign:
        print("ERROR: Either --nosign or --sign argument required.")
        return
    build_dmg(app_path, destfolder)


def build_dmg(app_path: os.PathLike, destfolder: os.PathLike) -> None:
    """Builds a DMG volume with application at ``app_path`` and puts it in ``dest_path``.

    The name of the resulting DMG volume is determined by the app's name and version.
    """
    print(repr(op.join(app_path, "Contents", "Info.plist")))
    with open(op.join(app_path, "Contents", "Info.plist"), "rb") as fp:
        plist = plistlib.load(fp)
    workpath = tempfile.mkdtemp()
    dmgpath = op.join(workpath, plist["CFBundleName"])
    os.mkdir(dmgpath)
    print_and_do('cp -R "{}" "{}"'.format(app_path, dmgpath))
    print_and_do('ln -s /Applications "%s"' % op.join(dmgpath, "Applications"))
    dmgname = "{}_osx_{}.dmg".format(
        plist["CFBundleName"].lower().replace(" ", "_"),
        plist["CFBundleVersion"].replace(".", "_"),
    )
    print("Building %s" % dmgname)
    # UDBZ = bzip compression. UDZO (zip compression) was used before, but it compresses much less.
    print_and_do(
        'hdiutil create "{}" -format UDBZ -nocrossdev -srcdir "{}"'.format(op.join(destfolder, dmgname), dmgpath)
    )
    print("Build Complete")


def add_to_pythonpath(path: os.PathLike) -> None:
    """Adds ``path`` to both ``PYTHONPATH`` env and ``sys.path``."""
    abspath = op.abspath(path)
    pythonpath = os.environ.get("PYTHONPATH", "")
    pathsep = ";" if ISWINDOWS else ":"
    pythonpath = pathsep.join([abspath, pythonpath]) if pythonpath else abspath
    os.environ["PYTHONPATH"] = pythonpath
    sys.path.insert(1, abspath)


# This is a method to hack around those freakingly tricky data inclusion/exlusion rules
# in setuptools. We copy the packages *without data* in a build folder and then build the plugin
# from there.
def copy_packages(
    packages_names: List[str],
    dest: os.PathLike,
    create_links: bool = False,
    extra_ignores: Union[List[str], None] = None,
) -> None:
    """Copy python packages ``packages_names`` to ``dest``, spurious data.

    Copy will happen without tests, testdata, mercurial data or C extension module source with it.
    ``py2app`` include and exclude rules are **quite** funky, and doing this is the only reliable
    way to make sure we don't end up with useless stuff in our app.
    """
    if ISWINDOWS:
        create_links = False
    if not extra_ignores:
        extra_ignores = []
    ignore = shutil.ignore_patterns(".hg*", "tests", "testdata", "modules", "docs", "locale", *extra_ignores)
    for package_name in packages_names:
        if op.exists(package_name):
            source_path = package_name
        else:
            mod = __import__(package_name)
            assert mod.__file__ is not None
            source_path = mod.__file__
            if mod.__file__.endswith("__init__.py"):
                source_path = op.dirname(source_path)
        dest_name = op.basename(source_path)
        dest_path = op.join(dest, dest_name)
        if op.exists(dest_path):
            if op.islink(dest_path):
                os.unlink(dest_path)
            else:
                shutil.rmtree(dest_path)
        print(f"Copying package at {source_path} to {dest_path}")
        if create_links:
            os.symlink(op.abspath(source_path), dest_path)
        else:
            if op.isdir(source_path):
                shutil.copytree(source_path, dest_path, ignore=ignore)
            else:
                shutil.copy(source_path, dest_path)


def build_debian_changelog(
    changelogpath: os.PathLike,
    destfile: os.PathLike,
    pkgname: str,
    from_version: str | None = None,
    distribution: str = "unstable",
    fix_version: str | None = None,
    fix_date: datetime | None = None,
    maintainer: str = "Andrew Senetar <arsenetar@voltaicideas.net>",
) -> None:
    """Build a Debian changelog from the user-facing changelog.

    ``fix_version`` and ``fix_date`` replace the newest entry's version and date, which allows
    development snapshots to have increasing package versions without maintaining a second
    changelog file.
    """

    def desc2list(desc):
        desc = desc.replace("\n", " ")
        desc = desc.replace("  ", " ")
        result = desc.split("*")
        return [s.strip() for s in result if s.strip()]

    entry_model = "{pkg} ({version}) {distribution}; urgency=medium\n\n{changes}\n -- {maintainer}  {date}\n\n"
    change_model = "  * {description}\n"
    changelogs = read_changelog_file(changelogpath)
    if from_version:
        for index, log in enumerate(changelogs):
            if log["version"] == from_version:
                changelogs = changelogs[: index + 1]
                break
    if fix_version:
        changelogs[0]["version"] = fix_version
    if fix_date:
        changelogs[0]["date"] = fix_date
    rendered_logs = []
    for log in changelogs:
        rendered_date = format_datetime(datetime.combine(log["date"], time.min, tzinfo=timezone.utc))
        rendered_descs = [change_model.format(description=d) for d in desc2list(log["description"])]
        rendered_logs.append(
            entry_model.format(
                pkg=pkgname,
                version=log["version"],
                changes="".join(rendered_descs),
                date=rendered_date,
                distribution=distribution,
                maintainer=maintainer,
            )
        )
    with open(destfile, "w", encoding="utf-8") as fp:
        fp.write("".join(rendered_logs))


re_changelog_header = re.compile(r"=== ([\d.b]*) \(([\d\-]*)\)")


def read_changelog_file(filename: os.PathLike) -> List[Dict[str, Any]]:
    def iter_by_three(it):
        while True:
            try:
                version = next(it)
                date = next(it)
                description = next(it)
            except StopIteration:
                return
            yield version, date, description

    with open(filename, encoding="utf-8") as fp:
        contents = fp.read()
    splitted = re_changelog_header.split(contents)[1:]  # the first item is empty
    result = []
    for version, date_str, description in iter_by_three(iter(splitted)):
        date = datetime.strptime(date_str, "%Y-%m-%d").date()
        d = {
            "date": date,
            "date_str": date_str,
            "version": version,
            "description": description.strip(),
        }
        result.append(d)
    return result


def _is_qt6_rcc(path: str) -> bool:
    """Return whether ``path`` is an executable Qt 6 ``rcc``."""
    try:
        result = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    output = f"{result.stdout}\n{result.stderr}"
    return result.returncode == 0 and re.search(r"(?i)\brcc\b[^\n]*\b6\.\d+", output) is not None


def find_rcc() -> str:
    """Locate the Qt 6 resource compiler (``rcc``)."""
    candidates = []
    if os.environ.get("RCC"):
        candidates.append(os.environ["RCC"])
    candidates.extend(["qt6-rcc", "rcc6"])
    try:
        from PyQt6.QtCore import QLibraryInfo

        for path in (
            QLibraryInfo.path(QLibraryInfo.LibraryPath.LibraryExecutablesPath),
            QLibraryInfo.path(QLibraryInfo.LibraryPath.BinariesPath),
        ):
            candidates.extend([op.join(path, "rcc"), op.join(path, "rcc.exe")])
    except Exception:
        pass
    try:
        import PyQt6

        pyqt_dir = op.dirname(op.abspath(PyQt6.__file__))
        for subdir in (("Qt6", "libexec"), ("Qt6", "bin"), ("Qt", "libexec"), ("Qt", "bin")):
            candidates.extend([op.join(pyqt_dir, *subdir, "rcc"), op.join(pyqt_dir, *subdir, "rcc.exe")])
    except Exception:
        pass
    for suffix in (
        ("usr", "lib", "qt6", "libexec", "rcc"),
        ("usr", "lib", "qt6", "bin", "rcc"),
        ("usr", "lib", "x86_64-linux-gnu", "qt6", "libexec", "rcc"),
        ("usr", "lib", "x86_64-linux-gnu", "qt6", "bin", "rcc"),
        ("usr", "lib64", "qt6", "libexec", "rcc"),
        ("usr", "lib64", "qt6", "bin", "rcc"),
        ("opt", "homebrew", "opt", "qtbase", "bin", "rcc"),
        ("opt", "homebrew", "opt", "qtbase", "libexec", "rcc"),
        ("opt", "homebrew", "opt", "qt", "bin", "rcc"),
        ("opt", "homebrew", "opt", "qt", "libexec", "rcc"),
        ("usr", "local", "opt", "qtbase", "bin", "rcc"),
        ("usr", "local", "opt", "qtbase", "libexec", "rcc"),
        ("usr", "local", "opt", "qt", "bin", "rcc"),
        ("usr", "local", "opt", "qt", "libexec", "rcc"),
    ):
        candidates.append(op.join(op.sep, *suffix))
    # An unversioned rcc may be a Qt 5 qtchooser wrapper; only accept it after
    # validating its reported version above.
    candidates.extend(
        [
            "rcc",
            op.join(op.sep, "usr", "local", "bin", "rcc"),
            op.join(op.sep, "opt", "homebrew", "bin", "rcc"),
        ]
    )
    seen = set()
    for candidate in candidates:
        paths = []
        if op.isfile(candidate):
            paths.append(candidate)
        found = shutil.which(candidate)
        if found and found not in paths:
            paths.append(found)
        for path in paths:
            if path in seen:
                continue
            seen.add(path)
            if os.access(path, os.X_OK) and _is_qt6_rcc(path):
                return path
    raise RuntimeError(
        "Could not find the Qt 6 resource compiler (rcc). Install the Qt 6 development tools "
        "or set the RCC environment variable to its path."
    )


def build_qt_resources(qrc_path: os.PathLike, dest_path: os.PathLike) -> None:
    """Compile a ``.qrc`` file into a PyQt6 Python resource module.

    Qt 6's ``rcc -g python`` emits a module targeting PySide6. The resource
    registration API is the same in PyQt6, so we rewrite that single import.
    """
    rcc = find_rcc()
    print(f"Generating Qt resources {qrc_path} -> {dest_path}")
    result = subprocess.run([rcc, "-g", "python", str(qrc_path)], check=True, capture_output=True)
    contents = result.stdout.replace(b"from PySide6 import QtCore", b"from PyQt6 import QtCore")
    if b"from PyQt6 import QtCore" not in contents:
        raise RuntimeError(f"Unexpected output from Qt resource compiler: {rcc}")
    fix_qt_resource_file_contents(contents, dest_path)


def fix_qt_resource_file_contents(contents: bytes, path: os.PathLike) -> None:
    lines = contents.split(b"\n")
    # Only strip the leading header comments. Resource data literals can contain
    # lines that happen to start with '#', so filtering the whole file corrupts them.
    while lines and lines[0].startswith(b"#"):
        lines.pop(0)
    while lines and not lines[0].strip():
        lines.pop(0)
    with open(path, "wb") as fp:
        fp.write(b"\n".join(lines))


def fix_qt_resource_file(path: os.PathLike) -> None:
    # Resource compilers on non-English Windows locales can emit source files with dates
    # containing accented characters, breaking freezing tools. Strip comments and save UTF-8/ASCII.
    with open(path, "rb") as fp:
        contents = fp.read()
    fix_qt_resource_file_contents(contents, path)
