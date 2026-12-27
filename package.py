# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2017 Virgil Dupras
# SPDX-FileCopyrightText: 2017-2026 Andrew Senetar and dupeGuru contributors

import compileall
import json
import os
import os.path as op
import platform
import re
import shutil
import subprocess
import sys
from argparse import ArgumentParser

import distro

from dupeguru.hscommon.build import (
    build_debian_changelog,
    copy_packages,
    filereplace,
    get_module_version,
    print_and_do,
    setup_package_argparser,
)

ENTRY_SCRIPT = "run.py"
LOCALE_DIR = "build/locale"
HELP_DIR = "build/help"


def parse_args():
    parser = ArgumentParser()
    setup_package_argparser(parser)
    return parser.parse_args()


def check_loc_doc():
    if not op.exists(LOCALE_DIR):
        print('Locale files are missing. Have you run "build.py --loc"?')
    # include help files if they are built otherwise exit as they should be included?
    if not op.exists(HELP_DIR):
        print('Help files are missing. Have you run "build.py --doc"?')
    return op.exists(LOCALE_DIR) and op.exists(HELP_DIR)


def copy_files_to_package(destpath, packages):
    if op.exists(destpath):
        shutil.rmtree(destpath)
    os.makedirs(destpath)
    shutil.copy(ENTRY_SCRIPT, op.join(destpath, ENTRY_SCRIPT))
    copy_packages(packages, destpath)
    # include locale files if they are built otherwise exit as it will break
    # the localization
    if not check_loc_doc():
        print("Exiting...")
        return
    shutil.copytree(op.join("build", "help"), op.join(destpath, "help"))
    shutil.copytree(op.join("build", "locale"), op.join(destpath, "locale"))
    compileall.compile_dir(destpath)


def package_debian():
    print("Packaging for Debian/Ubuntu")
    destpath = op.join("build", f"dupeguru-{get_module_version('dupeguru.core')}")
    ignore = shutil.ignore_patterns(
        ".git",
        ".venv",
        "env*",
        "venv",
        "build",
        "dist",
        ".tox",
        ".pybuild",
        ".eggs",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
        "*.pyc",
        "*.so",
        "*.mo",
        "*.egg-info",
        "dg_rc.py",
    )
    if op.exists(destpath):
        shutil.rmtree(destpath)
    shutil.copytree(".", destpath, ignore=ignore)
    shutil.copytree(op.join("pkg", "debian"), op.join(destpath, "debian"))
    build_debian_changelog(
        op.join("help", "changelog"),
        op.join(destpath, "debian", "changelog"),
        "dupeguru",
        from_version="2.9.2",
    )
    subprocess.run(["dpkg-buildpackage", "-us", "-uc", "-b"], cwd=destpath, check=True)


def package_arch():
    # For now, package_arch() will only copy the source files into build/. It copies less packages
    # than package_debian because there are more python packages available in Arch (so we don't
    # need to include them).
    print("Packaging for Arch")
    srcpath = op.join("build", "dupeguru-arch")
    packages = ["dupeguru"]
    copy_files_to_package(srcpath, packages)
    shutil.copy(op.join("images", "dgse_logo_128.png"), srcpath)
    debopts = json.load(open(op.join("pkg", "arch", "dupeguru.json")))
    filereplace(op.join("pkg", "arch", "dupeguru.desktop"), op.join(srcpath, "dupeguru.desktop"), **debopts)


def package_source_txz():
    print("Creating git archive")
    app_version = get_module_version("dupeguru.core")
    name = "dupeguru-src-{}.tar".format(app_version)
    base_path = os.getcwd()
    build_path = op.join(base_path, "build")
    dest = op.join(build_path, name)
    print_and_do("git archive -o {} HEAD".format(dest))
    print_and_do("xz {}".format(dest))


def package_windows():
    app_version = get_module_version("dupeguru.core")
    arch = platform.architecture()[0]
    # Information to pass to pyinstaller and NSIS
    match = re.search("[0-9]+.[0-9]+.[0-9]+", app_version)
    version_array = match.group(0).split(".")
    match = re.search("[0-9]+", arch)
    bits = match.group(0)
    if bits == "64":
        arch = "x64"
    else:
        arch = "x86"
    # include locale files if they are built otherwise exit as it will break
    # the localization
    if not check_loc_doc():
        print("Exiting...")
        return
    # create version information file from template
    try:
        version_template = open("win_version_info.temp", "r")
        version_info = version_template.read()
        version_template.close()
        version_info_file = open("win_version_info.txt", "w")
        version_info_file.write(version_info.format(version_array[0], version_array[1], version_array[2], bits))
        version_info_file.close()
    except Exception:
        print("Error creating version info file, exiting...")
        return
    # run pyinstaller from here:
    import PyInstaller.__main__

    # UCRT dlls are included if the system has the windows kit installed
    PyInstaller.__main__.run(
        [
            "--name=dupeguru-win{0}".format(bits),
            "--windowed",
            "--noconfirm",
            "--icon=images/dgse_logo.ico",
            "--add-data={0};locale".format(LOCALE_DIR),
            "--add-data={0};help".format(HELP_DIR),
            "--version-file=win_version_info.txt",
            "--paths=C:\\Program Files (x86)\\Windows Kits\\10\\Redist\\ucrt\\DLLs\\{0}".format(arch),
            ENTRY_SCRIPT,
        ]
    )
    # remove version info file
    os.remove("win_version_info.txt")
    # Call NSIS (TODO update to not use hardcoded path)
    cmd = (
        '"C:\\Program Files (x86)\\NSIS\\Bin\\makensis.exe" '
        "/DVERSIONMAJOR={0} /DVERSIONMINOR={1} /DVERSIONPATCH={2} /DBITS={3} setup.nsi"
    )
    print_and_do(cmd.format(version_array[0], version_array[1], version_array[2], bits))


def generate_macos_spec():
    spec_dir = op.join("build", "pyinstaller")
    os.makedirs(spec_dir, exist_ok=True)
    icon_path = op.relpath(op.abspath("images/dupeguru.icns"), op.abspath(spec_dir))
    subprocess.check_call(
        [
            sys.executable,
            "-m",
            "PyInstaller.utils.cliutils.makespec",
            "--name=dupeguru",
            "--windowed",
            "--icon",
            icon_path,
            "--osx-bundle-identifier",
            "com.hardcoded-software.dupeguru",
            "--add-data",
            "{}:locale".format(op.abspath(LOCALE_DIR)),
            "--add-data",
            "{}:help".format(op.abspath(HELP_DIR)),
            "--specpath",
            spec_dir,
            op.abspath(ENTRY_SCRIPT),
        ]
    )
    spec_path = op.join(spec_dir, "dupeguru.spec")
    with open(spec_path) as fp:
        spec = fp.read()
    executable_name = "    name='dupeguru',\n    debug="
    if executable_name not in spec:
        raise RuntimeError("Unable to locate the executable name in the generated PyInstaller spec")
    # PyInstaller 5 places collected extensions next to the executable in Contents/MacOS. The executable cannot
    # keep the same name as the top-level dupeguru package directory without colliding with it there.
    spec = spec.replace(executable_name, "    name='dupeguru-bin',\n    debug=", 1)
    with open(spec_path, "w") as fp:
        fp.write(spec)
    return spec_path


def package_macos():
    # include locale files if they are built otherwise exit as it will break
    # the localization
    if not check_loc_doc():
        print("Exiting")
        return
    # run pyinstaller from here:
    import PyInstaller.__main__

    PyInstaller.__main__.run(
        [
            "--noconfirm",
            "--distpath",
            "dist",
            "--workpath",
            "build",
            generate_macos_spec(),
        ]
    )


def main():
    args = parse_args()
    if args.src_pkg:
        print("Creating source package for dupeGuru")
        package_source_txz()
        return
    print("Packaging dupeGuru with UI qt")
    if sys.platform == "win32":
        package_windows()
    elif sys.platform == "darwin":
        package_macos()
    else:
        if not args.arch_pkg:
            distname = distro.id()
        else:
            distname = "arch"
        if distname == "arch":
            package_arch()
        else:
            package_debian()


if __name__ == "__main__":
    main()
