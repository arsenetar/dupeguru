# Agent Instructions

## Copyright and SPDX headers

`LICENSE` is the canonical license for dupeGuru. Per-file SPDX headers provide machine-readable attribution but do not replace the license or notices for bundled code.

Use this header for new dupeGuru source files, adapting the comment syntax to the file type:

```python
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: <year> Andrew Senetar and dupeGuru contributors
```

When making a substantive change to an existing source file, migrate its legacy copyright header to SPDX if the file's license and attribution are clear, preserving every existing copyright holder and year and adding or updating the range for `Andrew Senetar and dupeGuru contributors` (backdating the start year from git history when migrating a file with prior contributions):

```python
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2017 Virgil Dupras
# SPDX-FileCopyrightText: 2019-2026 Andrew Senetar and dupeGuru contributors
```

Rules for updating headers:

- Preserve all existing copyright holders and years. If a conversion is unclear, leave the existing notice intact.
- Add or update a copyright line/range only for substantive copyrightable changes, not for purely mechanical formatting, linting, or generated changes.
- Do not bulk-migrate files only to change headers.
- Preserve the actual license of each bundled or differently licensed file. Do not change license terms as part of routine edits.

## Build and checks

Use Python 3.11 or newer. Run these commands from the repository root in an active virtual environment:

```sh
uv --preview-features pylock pip install -r pylock.toml
python build.py --modules
python -m pytest dupeguru/core dupeguru/hscommon
ruff check .
ruff format --check .
mypy
pre-commit run --all-files
```

Install pre-commit separately if needed. For a full Linux application build, use a virtual environment with access to system PyQt5 and install `pyrcc5`; see `README.md`. The native-only `--modules` build needs a C compiler and Python development headers but not PyQt5, Sphinx, or polib.

Declare dependencies in `pyproject.toml`. After changing runtime dependencies or development groups, regenerate and commit the cross-platform lockfile:

```sh
uv pip compile --universal --python-version 3.11 --group dev pyproject.toml -o pylock.toml
```

## Packaging dependency metadata

Runtime dependency changes in `pyproject.toml` must also be reflected in the distro packaging metadata:

- `pkg/debian/control` for Debian package dependencies and recommendations, plus `pkg/debian/py3dist-overrides` when a generated Python dependency should be weakened or omitted.
- `pkg/rpm/build_rpm.py` for the Fedora-oriented RPM dependency names in the generated spec.

Keep these values aligned when adding, removing, or renaming runtime dependencies. Debian and RPM package names are distribution-specific and cannot always be derived mechanically from the Python project name.
