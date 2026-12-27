# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

"""Tests for the Pillow-backed imaging pipeline and picture matching."""

import logging
import multiprocessing
import os
import time

import pytest
from PIL import Image

from dupeguru.core.pe import image, matchblock
from dupeguru.core.pe.block import similarity
from dupeguru.core.pe.cache_sqlite import SqliteCache
from dupeguru.core.pe.photo import Photo

# Inverse of the transform applied when displaying each EXIF orientation.
_STORE_TRANSPOSE = {
    1: None,
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_90,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_270,
}


def make_image(width=160, height=120):
    """Create a deterministic, photo-like test image."""
    im = Image.new("RGB", (width, height))
    px = im.load()
    for y in range(height):
        for x in range(width):
            px[x, y] = (
                (x * 255) // width,
                (y * 255) // height,
                (x * 3 + y * 5) % 256,
            )
    return im


def make_photo(path):
    photo = Photo(path)
    photo.is_ref = False
    return photo


def prepare(tmp_path, pictures, cache_name="pictures.db"):
    cache_path = str(tmp_path / cache_name)
    prepared = matchblock.prepare_pictures(
        pictures,
        cache_path=cache_path,
        with_dimensions=True,
    )
    cache = matchblock.get_cache(cache_path)
    ids = {p.name: cache.get_id(p.unicode_path) for p in prepared}
    cache.close()
    picinfo = {ids[p.name]: (p.dimensions, p.is_ref) for p in prepared}
    return cache_path, ids, picinfo


@pytest.mark.parametrize(
    ("suffix", "save_format", "plugin"),
    [
        ("heic", "HEIF", "pillow_heif"),
        ("jxl", "JXL", "pillow_jxl"),
    ],
)
def test_optional_heif_and_jxl_formats(tmp_path, suffix, save_format, plugin):
    pytest.importorskip(plugin)
    reference_path = tmp_path / "reference.png"
    make_image().save(reference_path)
    optional_path = tmp_path / f"sample.{suffix}"
    make_image().save(optional_path, format=save_format)

    assert suffix in image.get_supported_extensions()
    assert suffix in Photo.HANDLED_EXTS
    photo = make_photo(optional_path)
    assert photo.dimensions == (160, 120)
    blocks = photo.get_blocks(15)
    assert len(blocks) == 225
    assert similarity(blocks, image.get_blocks(reference_path, 15)) >= 90


def test_webp_is_decoded_by_core_pipeline(tmp_path):
    base = make_image()
    png_path = tmp_path / "base.png"
    webp_path = tmp_path / "base.webp"
    base.save(png_path)
    base.save(webp_path, quality=90)

    png_photo = make_photo(png_path)
    webp_photo = make_photo(webp_path)
    assert png_photo.dimensions == (160, 120)
    assert webp_photo.dimensions == (160, 120)
    assert len(webp_photo.get_blocks(15)) == 225
    assert similarity(png_photo.get_blocks(15), webp_photo.get_blocks(15)) >= 95

    cache_path, ids, picinfo = prepare(tmp_path, [png_photo, webp_photo])
    matches = matchblock.async_compare(
        [ids[png_path.name]],
        [ids[webp_path.name]],
        cache_path,
        threshold=95,
        picinfo=picinfo,
    )
    assert len(matches) == 1
    assert matches[0][2] >= 95


@pytest.mark.parametrize(
    "mode",
    ["RGB", "RGBA", "L", "P", "1", "I;16"],
)
def test_common_png_modes_are_supported(tmp_path, mode):
    path = tmp_path / ("mode_%s.png" % mode.replace(";", "_"))
    if mode == "P":
        im = make_image().convert("P", palette=Image.Palette.ADAPTIVE)
    elif mode == "I;16":
        im = Image.new("I;16", (40, 30), 0)
        im.putpixel((0, 0), 65535)
    else:
        im = make_image().convert(mode)
    im.save(path)

    photo = make_photo(path)
    expected_dimensions = (40, 30) if mode == "I;16" else (160, 120)
    assert photo.dimensions == expected_dimensions
    blocks = photo.get_blocks(15)
    assert len(blocks) == 225
    assert all(len(block) == 3 for block in blocks)


def test_alpha_is_composited_over_white(tmp_path):
    # Transparent pixels must not leak their hidden RGB values into comparison.
    transparent_red = tmp_path / "red.png"
    transparent_blue = tmp_path / "blue.png"
    Image.new("RGBA", (20, 20), (255, 0, 0, 0)).save(transparent_red)
    Image.new("RGBA", (20, 20), (0, 0, 255, 0)).save(transparent_blue)
    white = tmp_path / "white.png"
    Image.new("RGB", (20, 20), (255, 255, 255)).save(white)

    red_blocks = image.get_blocks(transparent_red, 15)
    blue_blocks = image.get_blocks(transparent_blue, 15)
    white_blocks = image.get_blocks(white, 15)
    assert red_blocks == blue_blocks
    assert similarity(red_blocks, white_blocks) == 100

    # Half-transparent black over white should be a mid gray.
    half_black = tmp_path / "half_black.png"
    Image.new("RGBA", (20, 20), (0, 0, 0, 128)).save(half_black)
    grey = image.get_blocks(half_black, 15)[0]
    assert all(120 <= channel <= 135 for channel in grey)


@pytest.mark.parametrize("orientation", range(1, 9))
def test_exif_orientation_is_applied_for_jpeg_and_png(tmp_path, orientation):
    upright = make_image()
    transpose = _STORE_TRANSPOSE[orientation]
    stored = upright if transpose is None else upright.transpose(transpose)
    exif = Image.Exif()
    exif[0x0112] = orientation

    for suffix in ("jpg", "png"):
        path = tmp_path / ("orientation_%d.%s" % (orientation, suffix))
        if suffix == "jpg":
            stored.save(path, exif=exif, quality=95)
        else:
            stored.save(path, exif=exif)

        blocks = image.get_blocks(path, 15)
        assert len(blocks) == 225

        # The auto-oriented result should match a plain upright reference.
        reference = tmp_path / "upright.png"
        upright.save(reference)
        assert similarity(blocks, image.get_blocks(reference, 15)) >= 99
        assert image.get_dimensions(path) == (160, 120)


def test_prepare_stores_upright_blocks_in_slot_zero(tmp_path):
    upright = make_image()
    exif = Image.Exif()
    exif[0x0112] = 6
    rotated_path = tmp_path / "rotated_exif.jpg"
    upright.transpose(_STORE_TRANSPOSE[6]).save(rotated_path, exif=exif, quality=95)
    upright_path = tmp_path / "upright.png"
    upright.save(upright_path)

    cache_path = str(tmp_path / "cache.db")
    photos = [make_photo(rotated_path), make_photo(upright_path)]
    prepared = matchblock.prepare_pictures(
        photos,
        cache_path=cache_path,
        with_dimensions=True,
    )
    assert len(prepared) == 2

    cache = SqliteCache(cache_path)
    try:
        blocks = cache[str(rotated_path)]
    finally:
        cache.close()
    assert len(blocks) == 8
    assert len(blocks[0]) == 225
    assert all(block == [] for block in blocks[1:])

    # This used to fail because slot 5 was populated and slot 0 was compared.
    cache_path, ids, picinfo = prepare(tmp_path, [photos[0], photos[1]], cache_name="match.db")
    matches = matchblock.async_compare(
        [ids[rotated_path.name]],
        [ids[upright_path.name]],
        cache_path,
        threshold=95,
        picinfo=picinfo,
    )
    assert len(matches) == 1


def test_rotated_matching_uses_all_eight_orientations(tmp_path):
    upright = make_image()
    upright_path = tmp_path / "upright.png"
    upright.save(upright_path)
    rotated_path = tmp_path / "rotated.png"
    upright.transpose(Image.Transpose.ROTATE_90).save(rotated_path)

    photos = [make_photo(rotated_path), make_photo(upright_path)]
    cache_path, ids, picinfo = prepare(tmp_path, photos)

    cache = SqliteCache(cache_path)
    try:
        blocks = cache[str(rotated_path)]
    finally:
        cache.close()
    # Only the upright grid is stored; rotated variants are derived from it
    # by the matching workers instead of being cached eight times.
    assert len(blocks) == 8
    assert len(blocks[0]) == 225
    assert all(block == [] for block in blocks[1:])

    matches = matchblock.async_compare(
        [ids[rotated_path.name]],
        [ids[upright_path.name]],
        cache_path,
        threshold=95,
        picinfo=picinfo,
        match_rotated=True,
    )
    assert len(matches) == 1
    assert matches[0][2] >= 95


def test_rotation_modes_limit_orientation_matching(tmp_path):
    upright = make_image()
    upright_path = tmp_path / "upright.png"
    upright.save(upright_path)
    rotated_path = tmp_path / "rotated90.png"
    upright.transpose(Image.Transpose.ROTATE_90).save(rotated_path)
    mirrored_path = tmp_path / "mirrored.png"
    upright.transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(mirrored_path)

    photos = [make_photo(rotated_path), make_photo(mirrored_path), make_photo(upright_path)]
    cache_path, ids, picinfo = prepare(tmp_path, photos)

    def compare(ref_path, mode):
        return matchblock.async_compare(
            [ids[ref_path.name]],
            [ids[upright_path.name]],
            cache_path,
            threshold=95,
            picinfo=picinfo,
            match_rotation=mode,
        )

    # A quarter-turn rotation matches from Up to 90° onwards.
    assert compare(rotated_path, 0) == []
    assert len(compare(rotated_path, 1)) == 1
    assert len(compare(rotated_path, 2)) == 1
    # A mirrored picture is not a rotation: only All orientations matches it.
    assert compare(mirrored_path, 1) == []
    assert compare(mirrored_path, 2) == []
    assert len(compare(mirrored_path, 3)) == 1


def test_pixel_identical_files_require_equal_digest_for_100_percent(tmp_path):
    im = make_image()
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    im.save(first)
    # Differ in container trailing data while decoding to identical pixels.
    im.save(second)
    with second.open("ab") as fp:
        fp.write(b"\0")
    assert first.read_bytes() != second.read_bytes()

    cache_path = str(tmp_path / "pixel_identical.db")
    photos = [make_photo(first), make_photo(second)]
    assert matchblock.getmatches(photos, cache_path, threshold=100, match_scaled=False, match_rotated=False) == []
    matches = matchblock.getmatches(photos, cache_path, threshold=99, match_scaled=False, match_rotated=False)
    assert len(matches) == 1
    assert matches[0].percentage == 99


def test_similarity_distinguishes_structure(tmp_path):
    im = make_image()
    path = tmp_path / "base.png"
    im.save(path)
    base_blocks = image.get_blocks(path, 15)

    jpeg_path = tmp_path / "compressed.jpg"
    im.save(jpeg_path, quality=40)
    assert similarity(base_blocks, image.get_blocks(jpeg_path, 15)) >= 95

    other_path = tmp_path / "other.png"
    other = Image.new("RGB", (160, 120), (40, 80, 160))
    # Similar overall colours, completely different layout.
    for x in range(20, 140, 20):
        for y in range(20, 100, 20):
            other.putpixel((x, y), (240, 200, 30))
    other.save(other_path)
    assert similarity(base_blocks, image.get_blocks(other_path, 15)) < 80


def test_similarity_weights_small_foreground_over_uniform_background(tmp_path):
    white_box = tmp_path / "white_box.png"
    blue_box = tmp_path / "blue_box.png"
    white = Image.new("RGB", (800, 600), "black")
    blue = Image.new("RGB", (800, 600), "black")
    white.paste((255, 255, 255), (300, 200, 500, 400))
    blue.paste((0, 0, 255), (300, 200, 500, 400))
    white.save(white_box)
    blue.save(blue_box)
    assert similarity(image.get_blocks(white_box, 15), image.get_blocks(blue_box, 15)) < 80

    tiny = tmp_path / "tiny.png"
    large = tmp_path / "large.png"
    Image.new("RGB", (1, 1), "red").save(tiny)
    Image.new("RGB", (600, 400), (200, 20, 20)).save(large)
    assert similarity(image.get_blocks(tiny, 15), image.get_blocks(large, 15)) < 80


def test_invalid_orientation_rejected(tmp_path):
    path = tmp_path / "image.png"
    make_image().save(path)
    with pytest.raises(ValueError):
        image.get_blocks(path, 15, orientation=0)
    with pytest.raises(ValueError):
        image.get_blocks(path, 15, orientation=9)


def test_process_count_respects_worker_limit():
    assert matchblock._get_process_count(0, 0) == 1
    assert matchblock._get_process_count(1, 8) == 1
    assert matchblock._get_process_count(10, 1) == 1
    assert matchblock._get_process_count(100, 2) <= 2
    assert matchblock._get_process_count(100, 0) >= 1


def test_get_chunks_avoids_excessive_chunks_on_many_cores():
    chunks = matchblock.get_chunks(list(range(20000)), process_count=64)
    assert len(chunks) <= 30
    assert sum(len(chunk) for chunk in chunks) == 20000


def test_async_compare_groups_by_dimensions_and_reports_profile_stats(tmp_path):
    same_a = tmp_path / "same_a.png"
    same_b = tmp_path / "same_b.png"
    different = tmp_path / "different.png"
    Image.new("RGB", (100, 80), "red").save(same_a)
    Image.new("RGB", (100, 80), "red").save(same_b)
    Image.new("RGB", (200, 160), "red").save(different)

    photos = [make_photo(same_a), make_photo(same_b), make_photo(different)]
    cache_path, ids, picinfo = prepare(tmp_path, photos)
    results, stats = matchblock._async_compare(
        list(ids.values()),
        None,
        cache_path,
        95,
        picinfo,
        profile_scan=True,
    )
    assert len(results) == 1
    assert stats["pairs_checked"] == 1
    assert stats["similarity_calls"] == 1
    assert stats["cache_load_seconds"] >= 0.0
    assert stats["pair_loop_seconds"] >= 0.0
    assert stats["similarity_seconds"] >= 0.0
    assert stats["compare_seconds"] >= 0.0


def test_getmatches_profile_scan_logs_summary(tmp_path, caplog):
    first = tmp_path / "profile_a.png"
    second = tmp_path / "profile_b.png"
    make_image().save(first)
    make_image().save(second)
    caplog.set_level(logging.INFO)
    matches = matchblock.getmatches(
        [make_photo(first), make_photo(second)],
        str(tmp_path / "profile.db"),
        threshold=95,
        match_scaled=False,
        match_rotated=False,
        profile_scan=True,
    )
    assert len(matches) == 1
    log_text = "\n".join(caplog.messages)
    assert "Picture analysis finished" in log_text
    assert "jpeg_downscale=off" in log_text
    assert "Picture matching finished" in log_text
    assert "1 raw matches" in log_text
    assert "Picture matching profile" in log_text
    assert "cache_load=" in log_text
    assert "pair_loop=" in log_text
    assert "similarity=" in log_text


def test_getmatches_reuses_cached_matches_and_only_compares_new_pictures(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    first = tmp_path / "a.png"
    second = tmp_path / "b.png"
    other = tmp_path / "c.png"
    make_image().save(first)
    make_image().save(second)
    Image.new("RGB", (160, 120), "blue").save(other)
    cache_path = str(tmp_path / "pictures.db")

    def scan(paths):
        return matchblock.getmatches(
            [make_photo(p) for p in paths],
            cache_path,
            threshold=95,
            match_scaled=False,
            match_rotated=False,
            profile_scan=True,
        )

    matches = scan([first, second, other])
    assert len(matches) == 1
    # Matches are stored in tables inside the picture-cache database itself.
    import sqlite3

    conn = sqlite3.connect(cache_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM match_matches").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM match_manifest").fetchone()[0] == 3
    finally:
        conn.close()

    # Identical re-scan: unchanged pairs are not recomputed at all.
    caplog.clear()
    matches = scan([first, second, other])
    assert len(matches) == 1
    assert "pairs=0" in "\n".join(caplog.messages)

    # Adding one identical picture only compares pairs involving it
    # (new vs. the three existing pictures), yet finds all three matches
    # among the identical pictures.
    added = tmp_path / "d.png"
    make_image().save(added)
    caplog.clear()
    matches = scan([first, second, other, added])
    assert len(matches) == 3
    assert "pairs=3" in "\n".join(caplog.messages)


def test_wait_if_paused_sleeps_instead_of_busy_waiting(monkeypatch):
    class FakeEvent:
        def __init__(self):
            self.checks = 0

        def is_set(self):
            self.checks += 1
            return self.checks < 3

    sleeps = []
    monkeypatch.setattr(matchblock, "_worker_pause_event", FakeEvent())
    monkeypatch.setattr(matchblock.time, "sleep", sleeps.append)
    matchblock._wait_if_paused()
    assert sleeps == [matchblock.PAUSE_POLL_INTERVAL, matchblock.PAUSE_POLL_INTERVAL]


def test_worker_pause_gate_blocks_pool_tasks():
    pause_event = multiprocessing.Event()
    pool = multiprocessing.Pool(
        1,
        initializer=matchblock._init_worker,
        initargs=(pause_event,),
    )
    try:
        # Ensure the worker process is started before testing the gate.
        pool.apply_async(matchblock._wait_if_paused).get(timeout=10)

        pause_event.set()
        paused_task = pool.apply_async(matchblock._wait_if_paused)
        time.sleep(0.2)
        assert not paused_task.ready()

        pause_event.clear()
        paused_task.get(timeout=10)
    finally:
        pause_event.clear()
        pool.terminate()
        pool.join()


def test_get_picture_analysis_single_decode(tmp_path):
    path = tmp_path / "analysis.png"
    make_image().save(path)

    dimensions, blocks = image.get_picture_analysis(path, 15)
    assert dimensions == image.get_dimensions(path)
    assert blocks[0] == image.get_blocks(path, 15)
    assert all(slot == [] for slot in blocks[1:])

    dimensions_only, blocks_only = image.get_picture_analysis(path, 15, needs_blocks=False)
    assert dimensions_only == (160, 120)
    assert blocks_only is None

    rotated_dimensions, rotated_blocks = image.get_picture_analysis(path, 15, match_rotated=True)
    assert rotated_dimensions == (160, 120)
    assert len(rotated_blocks) == 8
    assert all(len(slot) == 225 for slot in rotated_blocks)


def test_progress_weights_reflect_workload():
    cold = matchblock._progress_weights(3300.0, 342.0)
    assert sum(cold) == 1000
    assert cold[0] > 800
    cached = matchblock._progress_weights(0.0, 342.0)
    assert sum(cached) == 1000
    assert cached[1] >= 990


def test_estimate_picture_work_counts_cache_state(tmp_path):
    photos = []
    for index in range(3):
        path = tmp_path / f"estimate_{index}.png"
        make_image().save(path)
        photos.append(make_photo(path))
    cache_path = str(tmp_path / "estimate.db")

    cold = matchblock._estimate_picture_work(photos, cache_path, False, False, True, 95)
    assert cold["needs_blocks"] == 3
    assert cold["weights"][0] > 800

    matchblock.prepare_pictures(photos, cache_path, with_dimensions=False)
    cached_photos = [make_photo(photo.path) for photo in photos]
    cached = matchblock._estimate_picture_work(cached_photos, cache_path, False, False, True, 95)
    assert cached["needs_blocks"] == 0
    assert cached["cache_hits"] == 3
    assert cached["weights"][1] >= 990


def test_jpeg_downscale_is_close_and_png_unaffected(tmp_path):
    jpeg_path = tmp_path / "large.jpg"
    make_image(800, 600).save(jpeg_path, quality=90)
    full_blocks = image.get_blocks(jpeg_path, 15)
    draft_blocks = image.get_blocks(jpeg_path, 15, jpeg_downscale=True)
    assert len(draft_blocks) == 225
    assert similarity(full_blocks, draft_blocks) >= 95

    dimensions, analysis_blocks = image.get_picture_analysis(jpeg_path, 15, jpeg_downscale=True)
    assert dimensions == (800, 600)
    assert analysis_blocks[0] == draft_blocks

    png_path = tmp_path / "large.png"
    make_image(200, 150).save(png_path)
    assert image.get_blocks(png_path, 15, jpeg_downscale=True) == image.get_blocks(png_path, 15)


def test_heif_embedded_thumbnail_draft(tmp_path):
    pytest.importorskip("pillow_heif")
    heic_path = tmp_path / "large_with_thumbnail.heic"
    make_image(1200, 900).save(heic_path, format="HEIF", thumbnails=[256])
    full_blocks = image.get_blocks(heic_path, 15)
    dimensions, analysis_blocks = image.get_picture_analysis(heic_path, 15, jpeg_downscale=True)
    assert dimensions == (1200, 900)
    assert len(analysis_blocks[0]) == 225
    assert similarity(full_blocks, analysis_blocks[0]) >= 95
    with Image.open(heic_path) as im:
        im.draft("RGB", image.OTHER_DRAFT_SIZE)
        assert im.size != (1200, 900)  # decoded the embedded thumbnail


def test_image_draft_uses_plugin_for_non_jpeg_formats():
    class FakeImage:
        format = "PNG"

        def __init__(self, error=False):
            self.calls = []
            self.error = error

        def draft(self, mode, size):
            self.calls.append((mode, size))
            if self.error:
                raise ValueError("unsupported")
            return None

    png_image = FakeImage()
    image._apply_image_draft(png_image)
    assert png_image.calls == [("RGB", image.OTHER_DRAFT_SIZE)]

    class FakeJpegImage(FakeImage):
        format = "JPEG"

    jpeg_image = FakeJpegImage()
    image._apply_image_draft(jpeg_image)
    assert jpeg_image.calls == [("RGB", image.JPEG_DRAFT_SIZE)]

    # Plugins without a real draft implementation (or that fail) are ignored.
    image._apply_image_draft(FakeImage(error=True))


def test_prepare_pictures_parallel_cache_and_dimensions(tmp_path):
    photos = []
    for index in range(3):
        path = tmp_path / f"parallel_{index}.png"
        make_image().save(path)
        photos.append(make_photo(path))

    cache_path = str(tmp_path / "parallel.db")
    prepared = matchblock.prepare_pictures(
        photos,
        cache_path=cache_path,
        with_dimensions=True,
    )
    assert [p.name for p in prepared] == [p.name for p in photos]
    assert all(p.dimensions == (160, 120) for p in prepared)

    # Cache hits still need dimensions read independently, but must not re-read blocks.
    cached_photos = [make_photo(p.path) for p in photos]
    cached = matchblock.prepare_pictures(
        cached_photos,
        cache_path=cache_path,
        with_dimensions=True,
    )
    assert [p.name for p in cached] == [p.name for p in photos]
    assert all(p.dimensions == (160, 120) for p in cached)


def test_prepare_pictures_cache_hits_across_symlink_spelling(tmp_path):
    real_path = tmp_path / "real.png"
    make_image().save(real_path)
    link_path = tmp_path / "link.png"
    try:
        os.symlink(real_path, link_path)
    except OSError:
        pytest.skip("symlinks not available")
    cache_path = str(tmp_path / "symlink-cache.db")

    first_stats = {}
    matchblock.prepare_pictures([make_photo(link_path)], cache_path, with_dimensions=False, stats=first_stats)
    assert first_stats["analyzed"] == 1

    second_stats = {}
    matchblock.prepare_pictures([make_photo(real_path)], cache_path, with_dimensions=False, stats=second_stats)
    assert second_stats["cached"] == 1
    assert second_stats["analyzed"] == 0

    estimate = matchblock._estimate_picture_work([make_photo(real_path)], cache_path, False, False, True, 95)
    assert estimate["needs_blocks"] == 0
    assert estimate["cache_hits"] == 1


def test_cache_invalidation_on_nanosecond_mtime(tmp_path):
    path = tmp_path / "image.png"
    make_image().save(path)
    cache_path = str(tmp_path / "cache.db")
    cache = SqliteCache(cache_path)
    blocks = image.get_blocks(path, 15)
    cache[str(path)] = [blocks] + [[] for _ in range(7)]
    assert str(path) in cache
    cache.close()

    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    cache = SqliteCache(cache_path)
    cache.purge_outdated()
    assert str(path) not in cache
    cache.close()


def test_legacy_cache_schema_is_invalidated(tmp_path):
    import sqlite3

    db = tmp_path / "old.db"
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE schema_version (version int PRIMARY KEY, description TEXT)")
    con.execute("INSERT INTO schema_version VALUES (2, 'old')")
    con.execute(
        "CREATE TABLE pictures(path TEXT, mtime_ns INTEGER, blocks BLOB, blocks2 BLOB, "
        "blocks3 BLOB, blocks4 BLOB, blocks5 BLOB, blocks6 BLOB, blocks7 BLOB, blocks8 BLOB)"
    )
    con.execute("INSERT INTO pictures(path, mtime_ns) VALUES ('foo', 1)")
    con.commit()
    con.close()

    cache = SqliteCache(str(db))
    assert len(cache) == 0
    cache.close()


def test_schema3_cache_migrates_keeping_upright_grid(tmp_path):
    import sqlite3

    db = tmp_path / "v3.db"
    stored_path = os.path.realpath(str(tmp_path / "x.png"))
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE schema_version (version int PRIMARY KEY, description TEXT)")
    con.execute("INSERT INTO schema_version VALUES (3, 'old')")
    con.execute(
        "CREATE TABLE pictures(path TEXT, mtime_ns INTEGER, blocks BLOB, blocks2 BLOB, blocks3 BLOB, blocks4 BLOB, "
        "blocks5 BLOB, blocks6 BLOB, blocks7 BLOB, blocks8 BLOB)"
    )
    con.execute(
        "INSERT INTO pictures VALUES (?, 123, ?, ?, ?, ?, ?, ?, ?, ?)",
        [stored_path, b"\x01\x02\x03"] + [b"\x09\x09\x09"] * 7,
    )
    con.commit()
    con.close()

    cache = SqliteCache(str(db))
    try:
        assert len(cache) == 1
        assert cache[stored_path] == [[(1, 2, 3)]] + [[] for _ in range(7)]
    finally:
        cache.close()
    con = sqlite3.connect(str(db))
    try:
        assert con.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 5
    finally:
        con.close()
