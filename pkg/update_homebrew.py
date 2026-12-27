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

# Dependencies provided by Homebrew itself (pyqt/PyQt6, pillow) or irrelevant
# on macOS (pywin32) are excluded. Build-only packages are added because the formula
# builds locale and help files during installation. Homebrew installs resources
# with --no-deps, so include the complete non-Sphinx transitive closure here.
BREW_PROVIDED = {"pillow", "pyqt6", "pywin32"}
EXTRA_PACKAGES = [
    "accessible-pygments",
    "beautifulsoup4",
    "docutils",
    "furo",
    "jinja2",
    "markdown-it-py",
    "markupsafe",
    "mdit-py-plugins",
    "mdurl",
    "myst-parser",
    "polib",
    "pygments",
    "pyyaml",
    "soupsieve",
    "sphinx-basic-ng",
    "typing-extensions",
]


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", default=None, help="Release version (default: dupeguru.core.__version__)")
    parser.add_argument(
        "--local-tarball",
        default=None,
        help="Render against a local checkout tarball (file://) for testing instead of the release tarball",
    )
    args = parser.parse_args()

    version = args.version or project_version()
    print(render(version, args.local_tarball), end="")


if __name__ == "__main__":
    main()
