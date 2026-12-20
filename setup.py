import sys
from pathlib import Path

from setuptools import Extension, setup

exts = [
    Extension(
        "core.pe._block",
        [
            str(Path("core", "pe", "modules", "block.c")),
            str(Path("core", "pe", "modules", "common.c")),
        ],
        include_dirs=[str(Path("core", "pe", "modules"))],
        libraries=[] if sys.platform == "win32" else ["m"],
    ),
    Extension(
        "core.pe._cache",
        [
            str(Path("core", "pe", "modules", "cache.c")),
            str(Path("core", "pe", "modules", "common.c")),
        ],
        include_dirs=[str(Path("core", "pe", "modules"))],
    ),
]

headers = [str(Path("core", "pe", "modules", "common.h"))]

setup(ext_modules=exts, headers=headers)
