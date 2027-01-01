#!/usr/bin/python3
# Copyright 2017 Virgil Dupras
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

import gc
import os.path as op
import sys

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import QApplication

from dupeguru.core import __appid__, __version__
from dupeguru.hscommon.trans import install_gettext_trans_under_qt
from dupeguru.qt import dg_rc  # noqa: F401
from dupeguru.qt.error_report_dialog import install_excepthook
from dupeguru.qt.platform import BASE_PATH
from dupeguru.qt.util import (
    create_qsettings,
    ensure_kde_auto_extension_default,
    migrate_lowercase_config_file,
    offer_legacy_data_migration,
    relocate_config_cache_databases,
    setup_qt_logging,
)

# SIGQUIT is not defined on Windows
if sys.platform == "win32":
    from signal import SIGINT, SIGTERM, signal

    SIGQUIT = SIGTERM
else:
    from signal import SIGINT, SIGQUIT, SIGTERM, signal

global dgapp
dgapp = None


def signal_handler(sig, frame):
    global dgapp
    if dgapp is None:
        return
    if sig in (SIGINT, SIGTERM, SIGQUIT):
        dgapp.SIGTERM.emit()


def setup_signals():
    signal(SIGINT, signal_handler)
    signal(SIGTERM, signal_handler)
    signal(SIGQUIT, signal_handler)


def main():
    if "--version" in sys.argv or "-V" in sys.argv:
        print(__version__)
        return 0
    app = QApplication(sys.argv)
    app.setDesktopFileName("dupeguru")
    QCoreApplication.setOrganizationName(__appid__)
    QCoreApplication.setApplicationName(__appid__)
    QCoreApplication.setApplicationVersion(__version__)
    ensure_kde_auto_extension_default()
    relocate_config_cache_databases()
    offer_legacy_data_migration()
    migrate_lowercase_config_file()
    setup_qt_logging()
    settings = create_qsettings()
    lang = settings.value("Language")
    locale_folder = op.join(BASE_PATH, "locale")
    install_gettext_trans_under_qt(locale_folder, lang)
    # Handle OS signals
    setup_signals()
    # Let the Python interpreter runs every 500ms to handle signals.  This is
    # required because Python cannot handle signals while the Qt event loop is
    # running.
    from PyQt6.QtCore import QTimer

    timer = QTimer()
    timer.start(500)
    timer.timeout.connect(lambda: None)
    # Many strings are translated at import time, so this is why we only import after the translator
    # has been installed
    from dupeguru.qt.app import DupeGuru

    app.setWindowIcon(QIcon(QPixmap(f":/{DupeGuru.LOGO_NAME}")))
    global dgapp
    dgapp = DupeGuru()
    install_excepthook("https://github.com/arsenetar/dupeguru/issues")
    result = app.exec()
    # I was getting weird crashes when quitting under Windows, and manually deleting main app
    # references with gc.collect() in between seems to fix the problem.
    del dgapp
    gc.collect()
    del app
    gc.collect()
    return result


if __name__ == "__main__":
    sys.exit(main())
