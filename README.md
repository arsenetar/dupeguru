# dupeGuru

[dupeGuru][dupeguru] is a cross-platform (Linux, OS X, Windows) GUI tool to find duplicate files in
a system. It is written mostly in Python 3 and uses [qt](https://www.qt.io/) for the UI.

## Current status
Still looking for additional help especially with regards to:
* OSX maintenance: reproducing bugs, packaging verification.
* Linux maintenance: reproducing bugs, maintaining PPA repository, Debian package, rpm package.
* Translations: updating missing strings, transifex project at https://www.transifex.com/voltaicideas/dupeguru-1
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
* PyQt6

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
* qt6-base-dev-tools (provides the Qt 6 resource compiler, rcc)
* python3-venv (only if using a virtual environment)
* python3-dev
* build-essential

Note: Qt 6 resource compilation uses `rcc` (not `pyrcc5`). On Debian/Ubuntu it is provided by `qt6-base-dev-tools`; on other distributions it comes with the Qt 6 development tools. The build scripts locate `rcc` automatically, or you can point `RCC` at the executable. Qt 6's `rcc -g python` output targets PySide6, so dupeGuru rewrites the generated import to PyQt6 during the build.

To create packages the following are also needed:
* python3-setuptools
* debhelper

### Building with Make
dupeGuru comes with a makefile that can be used to build and run:

    $ make && make run

### Building without Make

    $ cd <dupeGuru directory>
    $ python3 -m venv --system-site-packages ./env
    $ source ./env/bin/activate
    $ pip install -e ".[test,lint,docs]"
    $ python build.py
    $ python run.py

### Generating Debian/Ubuntu package
To generate packages the extra requirements in requirements-extra.txt must be installed, the
steps are as follows:

    $ cd <dupeGuru directory>
    $ python3 -m venv --system-site-packages ./env
    $ source ./env/bin/activate
    $ pip install -r requirements.txt -r requirements-extra.txt
    $ python build.py --clean
    $ python package.py

This can be made a one-liner (once in the directory) as:

    $ bash -c "python3 -m venv --system-site-packages env && source env/bin/activate && pip install -r requirements.txt -r requirements-extra.txt && python build.py --clean && python package.py"

## Running tests

The complete test suite is run with [Tox 1.7+][tox]. If you have it installed system-wide, you
don't even need to set up a virtualenv. Just `cd` into the root project folder and run `tox`.

If you don't have Tox system-wide, install it in your virtualenv with `pip install tox` and then
run `tox`.

You can also run automated tests without Tox by installing the development extras and running
pytest directly:

    $ pip install -e ".[test,lint]"
    $ python build.py --modules
    $ pytest core hscommon qt

[dupeguru]: https://dupeguru.voltaicideas.net/
[cross-toolkit]: http://www.hardcoded.net/articles/cross-toolkit-software
[documentation]: http://dupeguru.voltaicideas.net/help/en/
[python]: http://www.python.org/
[pyqt]: http://www.riverbankcomputing.com
[tox]: https://tox.readthedocs.org/en/latest/
