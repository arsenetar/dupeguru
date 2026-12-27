# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import os.path as op
import sys

from dupeguru.hscommon.plat import ISLINUX, ISOSX, ISWINDOWS

if op.exists(__file__):
    # We want to get the absolute path or our root folder. We know that in that folder we're
    # inside dupeguru/qt/, so we go back two levels.
    BASE_PATH = op.abspath(op.join(op.dirname(__file__), "..", ".."))
else:
    # Should be a frozen environment
    if ISOSX:
        # The executable is in Contents/MacOS, while bundled data files are in Contents/Resources. Deriving the
        # bundle path from the executable avoids depending on the frozen module's package depth or PyInstaller layout.
        BASE_PATH = op.abspath(op.join(op.dirname(sys.executable), "..", "Resources"))
    elif hasattr(sys, "_MEIPASS"):
        # PyInstaller bundle: data files (help, locale) are in _MEIPASS, which is the
        # bundle directory itself in PyInstaller <= 5 and the "_internal" subdirectory
        # in PyInstaller 6+.
        BASE_PATH = sys._MEIPASS
    else:
        # For others our base path is ''.
        BASE_PATH = ""
HELP_PATH = op.join(BASE_PATH, "help", "en")

if ISWINDOWS:
    INITIAL_FOLDER_IN_DIALOGS = "C:\\"
elif ISOSX:
    INITIAL_FOLDER_IN_DIALOGS = "/"
elif ISLINUX:
    INITIAL_FOLDER_IN_DIALOGS = "/"
else:
    # unsupported platform, however '/' is a good guess for a path which is available
    INITIAL_FOLDER_IN_DIALOGS = "/"
