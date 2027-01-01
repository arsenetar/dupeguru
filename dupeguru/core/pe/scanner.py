# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

from dupeguru.core.pe import matchblock, matchexif
from dupeguru.core.scanner import Scanner, ScanOption, ScanType
from dupeguru.hscommon.trans import tr


class ScannerPE(Scanner):
    cache_path = None
    match_scaled = False
    match_rotated = False
    match_rotation = 0
    max_workers = 0
    profile_scan = False
    use_jpeg_downscale = True

    @staticmethod
    def get_scan_options():
        return [
            ScanOption(ScanType.FUZZYBLOCK, tr("Contents")),
            ScanOption(ScanType.EXIFTIMESTAMP, tr("EXIF Timestamp")),
        ]

    def _getmatches(self, files, j):
        if self.scan_type == ScanType.FUZZYBLOCK:
            rotation_mode = matchblock._rotation_mode(self.match_rotated, self.match_rotation or None)
            return matchblock.getmatches(
                files,
                cache_path=self.cache_path,
                threshold=self.min_match_percentage,
                match_scaled=self.match_scaled,
                match_rotation=rotation_mode,
                j=j,
                max_workers=self.max_workers,
                profile_scan=self.profile_scan,
                jpeg_downscale=self.use_jpeg_downscale,
            )
        elif self.scan_type == ScanType.EXIFTIMESTAMP:
            return matchexif.getmatches(files, self.match_scaled, j)
        else:
            raise ValueError("Invalid scan type")
