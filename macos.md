## How to build dupeGuru for macos
These instructions are for the Qt version of the UI on macOS.

*Note: The Cocoa UI of dupeGuru is hosted in a separate repo: https://github.com/arsenetar/dupeguru-cocoa and is no longer "supported".*
### Prerequisites

- [Python 3.11+][python]
- [uv 0.14.0][uv]
- [Xcode 12.3][xcode] or just Xcode command line tools (older versions can be used if not interested in arm macs)
- [Homebrew][homebrew]
- [qt5](https://www.qt.io/)

#### Prerequisite setup
1. Install Xcode if desired
2. Install [Homebrew][homebrew], if not on the path after install (arm based Macs) create `~/.zshrc`
with `export PATH="/opt/homebrew/bin:$PATH"`. Will need to reload terminal or source the file to take
effect.
3. Install qt5 with `brew`. If you are using a version of macos without system python 3.11+ then you will
also need to install that via brew or with pyenv.

        $ brew install qt5

    NOTE: Using `brew` to install qt5 is to allow pyqt5 to build without a native wheel
    available.  If you are using an intel based mac you can probably skip this step.

4. May need to launch a new terminal to have everything working.

### With build.py
Use a universal build of Python 3.11 or newer to produce a universal build of dupeGuru.
If building PyQt5 from source, add Qt to your path as shown below for an ARM Mac.

    $ export PATH="/opt/homebrew/opt/qt/bin:$PATH"
    $ cd <dupeGuru directory>
    $ python3 -m venv ./env
    $ source ./env/bin/activate
    $ uv pip install -r pylock.toml
    $ python build.py
    $ python run.py

### Generate OSX Packages
The lockfile already includes PyInstaller. Run the following in the same virtual environment:

    $ python package.py

This will produce a dupeGuru.app in the dist folder.

### Running tests
Run the test suite with tox or follow the [manual instructions](README.md#running-tests).

[python]: http://www.python.org/
[homebrew]: https://brew.sh/
[xcode]: https://developer.apple.com/xcode/
[uv]: https://docs.astral.sh/uv/getting-started/installation/

### Homebrew
Each release publishes a rendered Homebrew formula (`dupeguru.rb`) as a release asset. To install from it:

    $ curl -LO https://github.com/arsenetar/dupeguru/releases/latest/download/dupeguru.rb
    $ brew install --build-from-source ./dupeguru.rb

(Homebrew only accepts relative `./` paths for formula files, not absolute paths.)

The formula itself is generated from the template at `pkg/homebrew/dupeguru.rb` by `pkg/update_homebrew.py`,
which fills in the release tarball URL/checksum and builds the Python resource blocks from `pylock.toml`.
Dependency updates and version bumps therefore require no manual formula edits. To test the formula from a
local checkout, render it against a local tarball first:

    $ version=$(python3 -c 'import re; print(re.search(r"__version__\s*=\s*\"([^\"]+)\"", open("dupeguru/core/__init__.py").read()).group(1))')
    $ git archive --format=tar.gz --prefix="dupeguru-$version/" -o /tmp/dupeguru-$version.tar.gz HEAD
    $ python3 pkg/update_homebrew.py --output dupeguru.rb \
        --tarball-url "file:///tmp/dupeguru-$version.tar.gz" \
        --tarball-sha256 "$(shasum -a 256 /tmp/dupeguru-$version.tar.gz | awk '{print $1}')"
    $ brew install --build-from-source ./dupeguru.rb
