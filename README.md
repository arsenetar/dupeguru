# dupeGuru

[dupeGuru][dupeguru] is a cross-platform (Linux, OS X, Windows) GUI tool to find duplicate files in
a system. It is written mostly in Python 3 and uses [qt](https://www.qt.io/) for the UI.

## Current status
Still looking for additional help especially with regards to:
* OSX maintenance: reproducing bugs, packaging verification.
* Linux maintenance: reproducing bugs, maintaining PPA repository, Debian package, rpm package.
* Translations: updating missing strings in the [dupeGuru project on Hosted Weblate](https://hosted.weblate.org/projects/dupeguru/).
* Documentation: keeping it up-to-date.

## Contents of this folder

This folder contains the source for dupeGuru. Its documentation is in `help`, but is also
[available online][documentation] in its built form. Here's how this source tree is organized:

* core: Contains the core logic code for dupeGuru. It's Python code.
* qt: UI code for the Qt toolkit. It's written in Python and uses PyQt.
* images: Images used by the different UI codebases.
* pkg: Skeleton files required to create different packages
* help: Help document, written for Sphinx.
* locale: .po files for localization.
* hscommon: A collection of helpers used across HS applications.

## How to build dupeGuru from source

### Windows & macOS specific additional instructions
For windows instructions see the [Windows Instructions](Windows.md).

For macos instructions (qt version) see the [macOS Instructions](macos.md).

### Prerequisites
* [Python 3.11+][python]
* [uv 0.14.0][uv] (for installing development dependencies and refreshing the lockfile)
* [PyQt6][pyqt]

Optional: install the Pillow plugins
[pillow-heif](https://github.com/bigcat88/pillow_heif) (HEIC/HEIF/AVIF) and
[pillow-jxl-plugin](https://github.com/Isotr0py/pillow-jpegxl-plugin) (JPEG XL)
to enable those image formats in Picture mode, for example with
`pip install pillow-heif pillow-jxl-plugin` or `pip install ".[formats]"` from
the source tree. The plugins are not bundled in the Debian package; install
them into the Python environment that runs dupeGuru (or use distro packages
when available). Without them, `.heic`/`.heif`/`.avif`/`.jxl` files are simply
ignored by Picture mode.

### System Setup
When running in a linux based environment the following system packages or equivalents are needed to build:
* python3-pyqt6
* qt6-base-dev-tools (provides Qt 6 `rcc` for resource compilation)
* python3-venv (only if using a virtual environment)
* python3-dev
* build-essential

Note: The Qt resource file (`dupeguru/qt/dg_rc.py`) is generated with Qt 6's `rcc -g python` (see `RCC` in `hscommon/build.py`). If `rcc` is not found automatically, install the Qt 6 development tools or set the `RCC` environment variable to its path.

### Building with Make
dupeGuru comes with a makefile that can be used to build and run:

    $ make && make run

### Building without Make

    $ cd <dupeGuru directory>
    $ python3 -m venv --system-site-packages ./env
    $ source ./env/bin/activate
    $ uv pip install -r pylock.toml
    $ python build.py
    $ python run.py

### Updating application translation catalogs

Run `python build.py --updatepot` after changing translatable strings. Weblate's
gettext add-on merges POT updates into the target POs. Enable its **Remove
obsolete strings** option to match the local workflow. To merge locally, install
GNU gettext (`msgmerge` and `msgattrib`) and run `python build.py --mergepot`.
This keeps fuzzy matches, previous msgids, and source locations. Use gettext
0.23.1 (as shipped in Debian 13) to reproduce Weblate's line wrapping for its
target catalogs. Older versions such as 0.21 can wrap the same strings differently.

The POTs record Weblate's custom flags for rich text and custom-command tokens.
GNU gettext does not copy these custom flags into bilingual target POs.
Set them as additional source-string flags in Weblate to enable the checks
for all target languages.

### Updating help translation catalogs

After changing help source text, run `python build.py --updatedocpot` with Sphinx
and the same GNU gettext version. This extracts the English sources in
`help/en`, keeps the user manual and contributor pages in
`help/locale/dupeguru-help.pot`, and merges the template into the help POs with
the same gettext options as the application catalogs.

### Generating a Debian package
Use a distribution with the build dependencies listed in `pkg/debian/control`,
such as Debian 13 (Trixie). Install those packages and `build-essential` with
your package manager. From the repository root, run:

    $ /usr/bin/python3 package.py

This builds the Qt resources, help, translations, and native extensions from source
and writes the `.deb` to `build/`. No virtual environment, uv install, or separate
application build is needed for this package. The Debian changelog is generated from
`help/changelog`, so that remains the only manually maintained changelog.

## CI packaging and releases

`.github/workflows/package.yml` builds packages on pushes to `master`, version tags, and manual dispatch. Master and manual runs leave the packages as workflow artifacts, retained for 14 days; they do not create releases. Tag builds create or update the matching release and upload the artifacts there as well.

The workflow produces:
* a Debian package containing extension modules for every supported Python version
* an RPM rebuilt directly from the Debian payload by `pkg/rpm/build_rpm.py`
* Windows x86 and x64 installers and portable zip files
* macOS application zips for x86_64 and arm64
* the source archive

The RPM build does not use `alien`. It extracts the Debian payload and writes a minimal RPM spec which only owns dupeGuru's files, avoiding shared system directories and `.build-id` links that converted packages should not manage. Runtime dependency names follow Fedora-oriented RPM packages (`python3-qt6` and `python3-semantic_version`, for example), which may differ on other RPM distributions.

Tag artifacts use the application version in their filenames. Non-tag artifacts use fixed `nightly` filenames inside the workflow artifacts, while the Debian and RPM metadata uses an increasing `<next-patch>~git<timestamp>.<commit>` version. The tilde keeps nightly packages below the next stable package version while still ordering nightlies relative to each other.

Optional signing configuration:
* `MACOS_CERTIFICATE`: base64-encoded `.p12` signing certificate
* `MACOS_CERTIFICATE_PASSWORD`: password for the `.p12`
* `MACOS_SIGNING_IDENTITY`: optional identity override, auto-detected when unset
* `APPLE_ID`, `APPLE_TEAM_ID`, and `APPLE_APP_SPECIFIC_PASSWORD`: notarization credentials
* `GPG_PRIVATE_KEY`: ASCII-armored export of the release signing key
* `GPG_PASSPHRASE`: optional passphrase for that key

Without these secrets, packages are still built and published unsigned. macOS notarization only runs when both signing and Apple notarization credentials are present. GPG signatures are detached binary `.sig` files like previous releases; each platform signs its packages before uploading workflow artifacts, and tag publishing verifies those signatures before uploading the release assets.

## Running tests

The complete test suite is run with [tox 4][tox]. If you have it installed system-wide, you
don't even need to set up a virtualenv. Just `cd` into the root project folder and run `tox`.

If you don't have Tox system-wide, install it in your virtualenv with `pip install tox` and then
run `tox`.

To run the tests without tox, activate your virtual environment and run:

    $ uv pip install -r pylock.toml
    $ python build.py --modules
    $ python -m pytest dupeguru/core dupeguru/hscommon

## Updating dependencies

Runtime dependencies and development dependency groups are declared in `pyproject.toml`.
After editing them, regenerate and commit the cross-platform PEP 751 lockfile:

    $ uv pip compile --universal --python-version 3.11 --group dev pyproject.toml -o pylock.toml

Add `--upgrade` to refresh all pinned versions within the declared bounds. The lockfile
covers both runtime dependencies and the `dev` group, including PyQt6.

[dupeguru]: https://dupeguru.voltaicideas.net/
[cross-toolkit]: http://www.hardcoded.net/articles/cross-toolkit-software
[documentation]: http://dupeguru.voltaicideas.net/help/en/
[python]: http://www.python.org/
[pyqt]: http://www.riverbankcomputing.com
[tox]: https://tox.readthedocs.org/en/latest/
[uv]: https://docs.astral.sh/uv/getting-started/installation/
