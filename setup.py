import sys
from pathlib import Path

from setuptools import Extension, setup

exts = [
    Extension(
        "dupeguru.core.pe._block",
        [
            str(Path("dupeguru", "core", "pe", "modules", "block.c")),
            str(Path("dupeguru", "core", "pe", "modules", "common.c")),
        ],
        include_dirs=[str(Path("dupeguru", "core", "pe", "modules"))],
        libraries=[] if sys.platform == "win32" else ["m"],
    ),
    Extension(
        "dupeguru.core.pe._cache",
        [
            str(Path("dupeguru", "core", "pe", "modules", "cache.c")),
            str(Path("dupeguru", "core", "pe", "modules", "common.c")),
        ],
        include_dirs=[str(Path("dupeguru", "core", "pe", "modules"))],
    ),
]

setup(ext_modules=exts)
