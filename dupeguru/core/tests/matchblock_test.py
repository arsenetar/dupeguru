# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

from multiprocessing.pool import ThreadPool
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from dupeguru.core.pe import matchblock
from dupeguru.core.pe.photo import Photo


class CachedPhoto(Photo):
    pass


@pytest.mark.parametrize(
    ("digests", "threshold", "percentages"),
    [
        ((None, None), 99, [99]),
        ((None, None), 100, []),
        ((None, b"digest"), 99, [99]),
        ((b"digest", b"digest"), 100, [100]),
    ],
)
def test_exact_block_match_requires_equal_available_digests(tmp_path, monkeypatch, digests, threshold, percentages):
    cache_path = str(tmp_path / "picture-cache.db")
    cache = matchblock.get_cache(cache_path)
    blocks = [(0, 0, 0)] * (matchblock.BLOCK_COUNT_PER_SIDE**2)
    pictures = []
    try:
        for name, digest in zip(("a.png", "b.png"), digests, strict=True):
            path = tmp_path / name
            path.touch()
            picture = CachedPhoto(path)
            picture.is_ref = False
            picture.dimensions = (15, 15)
            picture.digest = digest
            cache[picture.unicode_path] = [blocks] + [[] for _ in range(7)]
            pictures.append(picture)
    finally:
        cache.close()
    monkeypatch.setattr(matchblock.multiprocessing, "Pool", lambda: ThreadPool(1))

    matches = matchblock.getmatches(pictures, cache_path, threshold)

    assert [match.percentage for match in matches] == percentages


def test_getmatches_when_worker_creation_denied(tmp_path: Path) -> None:
    pictures = []
    for name in ("first", "second"):
        path = tmp_path / name
        picture = Mock(path=path, unicode_path=str(path), dimensions=(30, 30), is_ref=False, digest=name)
        picture.get_orientation.return_value = 1
        picture.get_blocks.return_value = [(10, 20, 30)] * 225
        pictures.append(picture)

    with patch.object(matchblock.multiprocessing, "Pool", side_effect=PermissionError("Access denied")):
        matches = matchblock.getmatches(pictures, str(tmp_path / "cache.db"), threshold=90)

    # Identical blocks with different digests still go through final verification.
    assert matches == [(pictures[0], pictures[1], 99)]
