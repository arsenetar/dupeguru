# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 Andrew Senetar and dupeGuru contributors

from multiprocessing.pool import ThreadPool
from unittest.mock import patch

import pytest
from PIL import Image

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
            Image.new("RGB", (15, 15), "red").save(path)
            picture = CachedPhoto(path)
            picture.is_ref = False
            picture.dimensions = (15, 15)
            picture.digest = digest
            cache[picture.unicode_path] = [blocks] + [[] for _ in range(7)]
            pictures.append(picture)
    finally:
        cache.close()
    monkeypatch.setattr(matchblock.multiprocessing, "Pool", lambda *args, **kwargs: ThreadPool(1))

    matches = matchblock.getmatches(pictures, cache_path, threshold)

    assert [match.percentage for match in matches] == percentages


def test_getmatches_when_worker_creation_denied(tmp_path):
    pictures = []
    for name in ("first.png", "second.png"):
        path = tmp_path / name
        Image.new("RGB", (30, 30), (10, 20, 30)).save(path)
        picture = Photo(path)
        picture.is_ref = False
        pictures.append(picture)
    with (tmp_path / "second.png").open("ab") as fp:
        fp.write(b"\0")

    with patch.object(matchblock.multiprocessing, "Pool", side_effect=PermissionError("Access denied")):
        matches = matchblock.getmatches(pictures, str(tmp_path / "cache.db"), threshold=90)

    # Identical blocks with different digests still go through final verification.
    assert len(matches) == 1
    assert matches[0].percentage == 99
