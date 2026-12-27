#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

import argparse
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

RPM_ARCHES = {
    "amd64": "x86_64",
    "arm64": "aarch64",
    "i386": "i386",
}

DEBIAN_ONLY_FILES = [
    "/usr/share/doc-base/dupeguru.dupeguru",
    "/usr/share/python3/runtime.d/dupeguru.rtupdate",
]

PACKAGE_FILES = [
    "/usr/bin/dupeguru",
    "/usr/lib/dupeguru",
    "/usr/share/applications/dupeguru.desktop",
    "/usr/share/doc/dupeguru",
    "/usr/share/dupeguru",
    "/usr/share/man/man1/dupeguru.1.gz",
    "/usr/share/pixmaps/dupeguru.png",
]


def deb_field(deb_path, field):
    return subprocess.check_output(["dpkg-deb", "-f", str(deb_path), field], text=True).strip()


def rpm_escape(value):
    return value.replace("%", "%%")


def dependency_versions(depends):
    minimum_match = re.search(r"python3 \(>=\s*([0-9.]+)\)", depends)
    maximum_match = re.search(r"python3 \(<<\s*([0-9.]+)\)", depends)
    minimum = minimum_match.group(1) if minimum_match else "3.11"
    maximum = maximum_match.group(1) if maximum_match else "3.16"
    return minimum, maximum


def write_spec(spec_path, metadata, release):
    minimum_python, maximum_python = dependency_versions(metadata["Depends"])
    description_lines = metadata["Description"].splitlines()
    summary = description_lines[0].strip()
    description = "\n".join(line.strip() for line in description_lines[1:] if line.strip())
    files = "\n".join(PACKAGE_FILES)
    spec = f"""%global debug_package %{{nil}}
%define _binary_payload w9.zstdio

Name: {metadata["Package"]}
Version: {metadata["Version"]}
Release: {release}
Summary: {rpm_escape(summary)}
License: GPL-3.0-only
URL: {metadata.get("Homepage", "https://dupeguru.voltaicideas.net")}

Requires: python3 >= {minimum_python}
Requires: python3 < {maximum_python}
Requires: python3-mutagen
Requires: python3-pillow
Requires: python3-qt6
Requires: python3-semantic_version
Requires: python3-send2trash
Recommends: python3-xxhash

%description
{rpm_escape(description)}

%install
rm -rf %{{buildroot}}
mkdir -p %{{buildroot}}
cp -a %{{_sourcedir}}/payload/. %{{buildroot}}/

%files
%defattr(-,root,root,-)
{files}
"""
    spec_path.write_text(spec)


def build_rpm(deb_path, output_dir, release, output_name=None):
    deb_path = deb_path.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    metadata = {
        field: deb_field(deb_path, field)
        for field in ["Package", "Version", "Architecture", "Depends", "Description", "Homepage"]
    }
    rpm_arch = RPM_ARCHES.get(metadata["Architecture"], metadata["Architecture"])
    with tempfile.TemporaryDirectory(prefix="dupeguru-rpm-") as temp_dir:
        temp_path = Path(temp_dir)
        payload_path = temp_path / "payload"
        subprocess.check_call(["dpkg-deb", "-x", str(deb_path), str(payload_path)])
        for path in DEBIAN_ONLY_FILES:
            (payload_path / path.lstrip("/")).unlink(missing_ok=True)
        for path in [
            "/usr/share/doc-base",
            "/usr/share/python3/runtime.d",
            "/usr/share/python3",
        ]:
            directory = payload_path / path.lstrip("/")
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        missing_paths = [path for path in PACKAGE_FILES if not (payload_path / path.lstrip("/")).exists()]
        if missing_paths:
            raise RuntimeError("Debian package is missing expected payload paths: " + ", ".join(missing_paths))
        topdir = temp_path / "rpmbuild"
        sources_dir = topdir / "SOURCES"
        specs_dir = topdir / "SPECS"
        for directory in [sources_dir, specs_dir, topdir / "BUILD", topdir / "RPMS"]:
            directory.mkdir(parents=True)
        shutil.copytree(payload_path, sources_dir / "payload", symlinks=True)
        spec_path = specs_dir / f"{metadata['Package']}.spec"
        write_spec(spec_path, metadata, release)
        subprocess.check_call(
            [
                "rpmbuild",
                "-bb",
                "--target",
                rpm_arch,
                "--define",
                f"_topdir {topdir}",
                str(spec_path),
            ]
        )
        rpm_name = f"{metadata['Package']}-{metadata['Version']}-{release}.{rpm_arch}.rpm"
        built_rpm = topdir / "RPMS" / rpm_arch / rpm_name
        if not built_rpm.exists():
            candidates = list((topdir / "RPMS").rglob("*.rpm"))
            if len(candidates) != 1:
                raise RuntimeError(f"Unable to locate built RPM in {topdir / 'RPMS'}")
            built_rpm = candidates[0]
        output_path = output_dir / (output_name or built_rpm.name)
        shutil.copy2(built_rpm, output_path)
        print(output_path)


def parse_args():
    parser = argparse.ArgumentParser(description="Build a dupeGuru RPM from the Debian package payload")
    parser.add_argument("deb", type=Path, help="Path to the Debian package")
    parser.add_argument("--output-dir", type=Path, default=Path("dist-packages"))
    parser.add_argument("--release", default="2", help="RPM release number")
    parser.add_argument("--output-name", help="Name to use for the resulting RPM file")
    return parser.parse_args()


def main():
    args = parse_args()
    build_rpm(args.deb, args.output_dir, args.release, args.output_name)


if __name__ == "__main__":
    main()
