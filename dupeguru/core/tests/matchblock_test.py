# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

from multiprocessing.pool import ThreadPool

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
