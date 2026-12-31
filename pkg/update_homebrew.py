#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

"""Render the Homebrew formula from the template in pkg/homebrew/dupeguru.rb.

The vendored file is a template with placeholder tokens; this script produces
the installable formula so no Ruby editing is needed at release time:

- __TARBALL_URL__ / __TARBALL_SHA256__: the release source tarball. By default
  the GitHub archive for the current dupeguru.core version, downloaded and
  hashed on the fly. CI passes a local checkout tarball (--local-tarball) to
  test the formula before the release tag exists.
- __RESOURCES__: Python resource blocks rebuilt from pylock.toml, so they
  always match the locked dependency versions exactly. The package list is
  derived from pyproject.toml (excluding Homebrew-provided or non-macOS
  dependencies) plus build-time-only polib.

The rendered formula is written to stdout; redirect it into place. The local
tarball used for testing must live inside the current working directory.

Usage:

    # Render the release formula (requires the tag to exist on GitHub):
    python pkg/update_homebrew.py > dupeguru.rb

    # Render against a local checkout tarball for testing:
    python pkg/update_homebrew.py --local-tarball dupeguru-test.tar.gz > dupeguru.rb
"""

import argparse
import hashlib
import re
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = ROOT / "pkg" / "homebrew" / "dupeguru.rb"
CASK_TEMPLATE_PATH = ROOT / "pkg" / "homebrew" / "dupeguru.cask.rb"

# Dependencies provided by Homebrew itself (pyqt@5) or irrelevant on macOS
# (pywin32) are excluded; polib is added because build.py --loc needs it.
BREW_PROVIDED = {"pyqt5", "pywin32"}
EXTRA_PACKAGES = ["polib"]


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def project_version() -> str:
    init = (ROOT / "dupeguru" / "core" / "__init__.py").read_text()
    match = re.search(r'__version__\s*=\s*"([^"]+)"', init)
    if not match:
        raise SystemExit("Could not read __version__ from dupeguru/core/__init__.py")
    return match.group(1)


def dependency_names() -> list[str]:
    with open(ROOT / "pyproject.toml", "rb") as fp:
        pyproject = tomllib.load(fp)
    names = []
    for dep in pyproject["project"]["dependencies"]:
        name = normalize(re.split(r"[<>=!~;\s\[]", dep, maxsplit=1)[0])
        if name not in BREW_PROVIDED and name not in names:
            names.append(name)
    for extra in EXTRA_PACKAGES:
        if extra not in names:
            names.append(extra)
    return sorted(names)


def locked_resources() -> dict[str, tuple[str, str]]:
    """Map normalized package name to (sdist url, sha256) from pylock.toml."""
    with open(ROOT / "pylock.toml", "rb") as fp:
        lock = tomllib.load(fp)
    resources = {}
    for package in lock["packages"]:
        sdist = package.get("sdist")
        if sdist and "sha256" in sdist.get("hashes", {}):
            resources[normalize(package["name"])] = (sdist["url"], sdist["hashes"]["sha256"])
    return resources


def resource_blocks() -> str:
    locked = locked_resources()
    blocks = []
    missing = []
    for name in dependency_names():
        if name not in locked:
            missing.append(name)
            continue
        url, sha256 = locked[name]
        blocks.append(f'  resource "{name}" do\n    url "{url}"\n    sha256 "{sha256}"\n  end')
    if missing:
        raise SystemExit(f"No locked sdist for dependencies: {', '.join(missing)}")
    return "\n\n".join(blocks)


def sha256_of_url(url: str) -> str:
    digest = hashlib.sha256()
    with urllib.request.urlopen(url) as response:
        while chunk := response.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def render(version: str, local_tarball: str | None) -> str:
    if local_tarball is not None:
        path = Path(local_tarball).resolve()
        if not path.is_relative_to(Path.cwd()):
            raise SystemExit("Local tarball must be inside the current working directory")
        if not path.is_file():
            raise SystemExit(f"Local tarball not found: {local_tarball}")
        tarball_url = path.as_uri()
        tarball_sha256 = sha256_of_file(path)
    else:
        if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z._+-]*", version):
            raise SystemExit(f"Invalid version for release tarball URL: {version!r}")
        tarball_url = f"https://github.com/arsenetar/dupeguru/archive/refs/tags/{version}.tar.gz"
        tarball_sha256 = sha256_of_url(tarball_url)
    text = TEMPLATE_PATH.read_text()
    for token, value in (
        ("__TARBALL_URL__", tarball_url),
        ("__TARBALL_SHA256__", tarball_sha256),
    ):
        quoted = f'"{token}"'
        if text.count(quoted) != 1:
            raise SystemExit(f"Expected exactly one quoted {token} token in {TEMPLATE_PATH}")
        text = text.replace(quoted, f'"{value}"')
    lines = text.splitlines(keepends=True)
    token_lines = [i for i, line in enumerate(lines) if line.strip() == "__RESOURCES__"]
    if len(token_lines) != 1:
        raise SystemExit(f"Expected exactly one __RESOURCES__ token in {TEMPLATE_PATH}")
    lines[token_lines[0]] = resource_blocks() + "\n"
    return "".join(lines)


def render_cask(version: str, sha256_arm64: str | None, sha256_x86_64: str | None) -> str:
    shas = {}
    for arch, given in (("arm64", sha256_arm64), ("x86_64", sha256_x86_64)):
        if given is None:
            url = f"https://github.com/arsenetar/dupeguru/releases/download/{version}/dupeguru_macOS_Qt_{arch}_{version}.zip"
            given = sha256_of_url(url)
        elif not re.fullmatch(r"[0-9a-f]{64}", given):
            raise SystemExit(f"Invalid sha256 for {arch}: {given!r}")
        shas[arch] = given
    text = CASK_TEMPLATE_PATH.read_text()
    for token, value in (
        ("__VERSION__", version),
        ("__SHA256_ARM64__", shas["arm64"]),
        ("__SHA256_X86_64__", shas["x86_64"]),
    ):
        quoted = f'"{token}"'
        if text.count(quoted) != 1:
            raise SystemExit(f"Expected exactly one quoted {token} token in {CASK_TEMPLATE_PATH}")
        text = text.replace(quoted, f'"{value}"')
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", default=None, help="Release version (default: dupeguru.core.__version__)")
    parser.add_argument(
        "--local-tarball",
        default=None,
        help="Render against a local checkout tarball (file://) for testing instead of the release tarball",
    )
    parser.add_argument("--cask", action="store_true", help="Render the cask instead of the formula")
    parser.add_argument("--cask-sha256-arm64", default=None, help="Override the arm64 release zip sha256")
    parser.add_argument("--cask-sha256-x86-64", default=None, help="Override the x86_64 release zip sha256")
    args = parser.parse_args()

    version = args.version or project_version()
    if args.cask:
        print(render_cask(version, args.cask_sha256_arm64, args.cask_sha256_x86_64), end="")
    else:
        print(render(version, args.local_tarball), end="")


if __name__ == "__main__":
    main()
