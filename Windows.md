## How to build dupeGuru for Windows

### Prerequisites

- [Python 3.11+][python]
- [uv 0.14.0][uv]
- [Qt 6](https://www.qt.io/download-qt-installer) development tools (`rcc.exe`; install Qt 6 with the MSVC 2019/2022 64-bit kit and add its `bin` directory to `PATH`, or set `RCC` to `rcc.exe`). Headless alternative: `pip install aqtinstall`, then `aqt install-qt windows desktop 6.8.3 win64_msvc2022_64 -m qtbase` and point `RCC` at `C:\Qt\6.8.3\msvc2022_64\bin\rcc.exe`.
- [Visual Studio 2019][vs] or [Visual Studio Build Tools 2019][vsBuildTools] with the Windows 10 SDK
- [nsis][nsis] (for installer creation)
- [msys2][msys2] (for using makefile method)

NOTE: When installing Visual Studio or the Visual Studio Build Tools with the Windows 10 SDK on versions of Windows below 10 be sure to make sure that the Universal CRT is installed before installing Visual studio as noted in the [Windows 10 SDK Notes][win10sdk] and found at [KB2999226][KB2999226].

More details on setting up python for compiling packages on windows can be found on the [python wiki][pythonWindowsCompilers] Take note of the required vc++ versions.

### With build.py (preferred)
To build with a different supported Python version or architecture (32-bit or 64-bit), select that interpreter with the `py` command below instead of `-3.11`.  If you want to build additional versions while keeping all virtual environments setup use a different location for each virtual environment.

    $ cd <dupeGuru directory>
    $ py -3.11 -m venv .\env
    $ .\env\Scripts\activate
    $ uv pip install -r pylock.toml
    $ python build.py
    $ python run.py

### With makefile
It is possible to build dupeGuru with the makefile on windows using a compatable POSIX environment.  The following steps have been tested using [msys2][msys2]. Before running make:
1. Install msys2 or other POSIX environment
2. Install PyQt6 globally via pip
3. Use the respective console for msys2 it is `msys2 msys`

Then the following execution of the makefile should work.  Pass the correct value for PYTHON to the makefile if not on the path as python3.

    $ cd <dupeGuru directory>
    $ make PYTHON='py -3.11'
    $ make run

### Generate Windows Installer Packages
Use the x86 or x64 version of Python for the respective 32-bit or 64-bit build. The build scripts detect the Python architecture automatically. After building and running dupeGuru, run the following in the same virtual environment. The lockfile already includes PyInstaller, and `package.py` looks for `makensis` in the default location for a 64-bit Windows system.

    $ python package.py

### Running tests
Run the test suite with tox or follow the [manual instructions](README.md#running-tests).

[python]: http://www.python.org/
[nsis]: http://nsis.sourceforge.net/Main_Page
[vs]: https://www.visualstudio.com/downloads/#visual-studio-community-2019
[vsBuildTools]: https://www.visualstudio.com/downloads/#build-tools-for-visual-studio-2019
[win10sdk]: https://developer.microsoft.com/en-us/windows/downloads/windows-10-sdk
[KB2999226]: https://support.microsoft.com/en-us/help/2999226/update-for-universal-c-runtime-in-windows
[pythonWindowsCompilers]: https://wiki.python.org/moin/WindowsCompilers
[msys2]: http://www.msys2.org/
[uv]: https://docs.astral.sh/uv/getting-started/installation/
