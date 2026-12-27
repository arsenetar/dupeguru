# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from dupeguru.core.scanner import Scanner as ScannerBase
from dupeguru.core.scanner import ScanOption, ScanType
from dupeguru.hscommon.trans import tr


class ScannerSE(ScannerBase):
    @staticmethod
    def get_scan_options():
        return [
            ScanOption(ScanType.FILENAME, tr("Filename")),
            ScanOption(ScanType.CONTENTS, tr("Contents")),
            ScanOption(ScanType.FOLDERS, tr("Folders")),
        ]
