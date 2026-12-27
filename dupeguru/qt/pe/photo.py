# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

"""Qt-specific picture class.

Image decoding and block extraction live in :mod:`dupeguru.core.pe.image` (Pillow), so
this class no longer depends on Qt at all. It is kept as the platform photo
class hook used by ``dupeguru.qt.app`` for backward compatibility.
"""

from dupeguru.core.pe.photo import Photo as PhotoBase


class File(PhotoBase):
    pass
