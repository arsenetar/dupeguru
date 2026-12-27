# Copyright 2026 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

"""Qt-independent image decoding and block extraction.

All image analysis goes through Pillow. This keeps the picture scanner
independent from the UI toolkit (and its platform-specific image plugins), makes
WebP/PNG/JPEG/TIFF decoding consistent across platforms and gives us one place
to define canonicalization rules:

* Animated images are analysed using their first frame.
* EXIF orientation is applied before any other processing.
* Transparent pixels are composited over a solid white background.
* All images are converted to sRGB-like 8-bit RGB.

Optional Pillow plugins are registered when available: ``pillow-heif`` adds
HEIC/HEIF/AVIF support and ``pillow-jxl-plugin`` adds JPEG XL support.

These rules are part of the cache format: changing them requires bumping the
picture cache schema version in :mod:`dupeguru.core.pe.cache_sqlite`.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable, List, Tuple

from PIL import Image, ImageOps

from dupeguru.hscommon.util import sanitize_log_text

PathLike = str | Path
Block = Tuple[int, int, int]

BASE_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "bmp", "tiff", "tif", "webp"}
OPTIONAL_EXTENSIONS = {"heic", "heif", "hif", "avif", "jxl"}
_IMAGE_READ_ERROR = "Could not read image (%s): %s"


def _register_optional_plugins() -> None:
    try:
        from pillow_heif import register_heif_opener
    except ImportError:
        pass
    except Exception as e:
        logging.warning("Could not initialize HEIF/HEIC decoder (%s)", type(e).__name__)
    else:
        try:
            register_heif_opener()
        except Exception as e:
            logging.warning("Could not initialize HEIF/HEIC decoder (%s)", type(e).__name__)
    try:
        import pillow_jxl  # noqa: F401
    except ImportError:
        pass
    except Exception as e:
        logging.warning("Could not initialize JPEG XL decoder (%s)", type(e).__name__)


_register_optional_plugins()


def get_supported_extensions() -> set[str]:
    """Return extensions decodable by Pillow in this installation."""
    registered = {extension.lower().lstrip(".") for extension in Image.registered_extensions()}
    return BASE_EXTENSIONS | (OPTIONAL_EXTENSIONS & registered)


# Deterministic background used when flattening images with alpha.
ALPHA_BACKGROUND = (255, 255, 255)

EXIF_ORIENTATION_TAG = 0x0112

# EXIF orientations 1..8 represented as Pillow transpose operations.
# The image is expected to be upright already; applying orientation N here
# produces the N-th dihedral orientation used by rotated matching.
_ORIENTATION_TRANSPOSE = {
    1: None,
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}

# Orientations that swap width and height when applied to a stored image.
_TRANSPOSED_ORIENTATIONS = {5, 6, 7, 8}

_READ_ERRORS = (OSError, ValueError, Image.DecompressionBombError)

# Optional fast path for large pictures. Pillow's Image.draft() is a no-op
# for formats whose plugin does not implement it; when enabled we call it
# for every image:
# * JPEG: Pillow/libjpeg DCT scaling decodes at a reduced power-of-two scale.
# * HEIC/HEIF/AVIF: pillow-heif (when installed) can decode an embedded
#   thumbnail that it verifies is a scaled copy of the primary image.
# * Other formats (PNG, WebP, GIF, BMP, TIFF, JXL, ...): unaffected.
# The application enables this by default; see get_picture_analysis().
JPEG_DRAFT_SIZE = (256, 256)
OTHER_DRAFT_SIZE = (128, 128)


def _exif_orientation(im: Image.Image) -> int:
    try:
        orientation = im.getexif().get(EXIF_ORIENTATION_TAG, 1)
        orientation = int(orientation)
    except Exception:
        return 1
    if orientation not in _ORIENTATION_TRANSPOSE:
        return 1
    return orientation


def _flatten(im: Image.Image) -> Image.Image:
    """Return an RGB version of ``im``, reusing it when it is already RGB."""
    has_alpha = im.mode in {"RGBA", "LA", "PA", "RGBa", "La"} or "transparency" in im.info
    if has_alpha:
        rgba = im.convert("RGBA")
        if rgba.getchannel("A").getextrema() == (255, 255):
            return rgba.convert("RGB")
        background = Image.new("RGBA", rgba.size, ALPHA_BACKGROUND + (255,))
        background.alpha_composite(rgba)
        return background.convert("RGB")
    if im.mode == "RGB":
        return im
    return im.convert("RGB")


def _seek_first_frame(im: Image.Image) -> None:
    try:
        im.seek(0)
    except EOFError:
        pass


def _dimensions_from_open(im: Image.Image, orientation: int) -> Tuple[int, int]:
    width, height = im.size
    if orientation in _TRANSPOSED_ORIENTATIONS:
        return (height, width)
    return (width, height)


def _apply_image_draft(im: Image.Image) -> None:
    """Ask the image plugin for a reduced-resolution decode when supported."""
    target_size = JPEG_DRAFT_SIZE if im.format == "JPEG" else OTHER_DRAFT_SIZE
    try:
        im.draft("RGB", target_size)
    except Exception:
        pass


def _prepare_loaded_image(im: Image.Image, orientation: int, jpeg_downscale: bool = False) -> Image.Image:
    """Decode ``im`` in place and return its upright RGB form."""
    if jpeg_downscale:
        _apply_image_draft(im)
    im.load()
    if orientation != 1:
        ImageOps.exif_transpose(im, in_place=True)
    return _flatten(im)


def _check_orientation(orientation: int) -> int:
    if not isinstance(orientation, int) or not 1 <= orientation <= 8:
        raise ValueError("Invalid orientation: %r (expected an integer from 1 to 8)" % (orientation,))
    return orientation


def _extract_blocks(im: Image.Image, block_count_per_side: int, orientation: int) -> List[Block]:
    _check_orientation(orientation)
    _check_block_count(block_count_per_side)
    transpose = _ORIENTATION_TRANSPOSE[orientation]
    if transpose is not None:
        im = im.transpose(transpose)
    small = im.resize((block_count_per_side, block_count_per_side), Image.Resampling.BOX)
    raw = small.tobytes()
    return [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw), 3)]


def _check_block_count(block_count_per_side: int) -> int:
    if not isinstance(block_count_per_side, int) or block_count_per_side <= 0:
        raise ValueError("Invalid block count: %r" % (block_count_per_side,))
    return block_count_per_side


def get_orientation(path: PathLike) -> int:
    """Return the validated EXIF orientation of ``path`` (1 when absent)."""
    try:
        with Image.open(path) as im:
            return _exif_orientation(im)
    except _READ_ERRORS:
        return 1


def get_dimensions(path: PathLike) -> Tuple[int, int]:
    """Return the display dimensions of ``path``, or ``(0, 0)`` if unreadable.

    Width and height are swapped for EXIF orientations 5-8 so that the result
    already describes the upright image.
    """
    try:
        with Image.open(path) as im:
            _seek_first_frame(im)
            orientation = _exif_orientation(im)
            return _dimensions_from_open(im, orientation)
    except _READ_ERRORS as e:
        logging.warning(_IMAGE_READ_ERROR, type(e).__name__, sanitize_log_text(e))
        return (0, 0)


def get_picture_analysis(
    path: PathLike,
    block_count_per_side: int,
    with_dimensions: bool = True,
    needs_blocks: bool = True,
    match_rotated: bool = False,
    jpeg_downscale: bool = False,
) -> Tuple[Tuple[int, int] | None, List[List[Block]] | None]:
    """Read dimensions and/or block grids from ``path`` with a single decode.

    Dimension-only reads do not decode the image. Block reads decode once and
    return either the upright grid plus seven empty slots, or all eight
    dihedral orientations when ``match_rotated`` is true. When
    ``jpeg_downscale`` is true, Pillow's draft mode is requested for every
    image: JPEGs decode at reduced scale and HEIF/AVIF (with pillow-heif)
    can use an embedded thumbnail; formats without draft support are
    unaffected. Callers must not mix downscaled and full-resolution blocks
    in one cache (the app uses a separate cache database for downscaled
    analysis).
    """
    _check_block_count(block_count_per_side)
    dimensions: Tuple[int, int] | None = None
    blocks: List[List[Block]] | None = None
    try:
        with Image.open(path) as im:
            _seek_first_frame(im)
            orientation = _exif_orientation(im)
            if with_dimensions:
                dimensions = _dimensions_from_open(im, orientation)
            if needs_blocks:
                prepared = _prepare_loaded_image(im, orientation, jpeg_downscale=jpeg_downscale)
                if match_rotated:
                    blocks = [_extract_blocks(prepared, block_count_per_side, o) for o in range(1, 9)]
                else:
                    blocks = [_extract_blocks(prepared, block_count_per_side, 1)] + [[] for _ in range(7)]
    except _READ_ERRORS as e:
        logging.warning(_IMAGE_READ_ERROR, type(e).__name__, sanitize_log_text(e))
        if with_dimensions:
            dimensions = (0, 0)
        if needs_blocks:
            blocks = [[] for _ in range(8)]
    return dimensions, blocks


def get_blocks(
    path: PathLike, block_count_per_side: int, orientation: int = 1, jpeg_downscale: bool = False
) -> List[Block]:
    """Extract a ``block_count_per_side`` squared RGB grid from ``path``.

    The image is decoded once, auto-oriented from EXIF metadata, flattened and
    then transformed according to ``orientation`` (1..8). An empty list is
    returned for unreadable images.
    """
    _check_orientation(orientation)
    _check_block_count(block_count_per_side)
    try:
        with Image.open(path) as im:
            _seek_first_frame(im)
            prepared = _prepare_loaded_image(im, _exif_orientation(im), jpeg_downscale=jpeg_downscale)
            return _extract_blocks(prepared, block_count_per_side, orientation)
    except _READ_ERRORS as e:
        logging.warning(_IMAGE_READ_ERROR, type(e).__name__, sanitize_log_text(e))
        return []


def get_blocks_for_orientations(
    path: PathLike, block_count_per_side: int, orientations: Iterable[int], jpeg_downscale: bool = False
) -> List[List[Block]]:
    """Extract blocks for several orientations while decoding the image once."""
    orientations = [_check_orientation(o) for o in orientations]
    _check_block_count(block_count_per_side)
    try:
        with Image.open(path) as im:
            _seek_first_frame(im)
            prepared = _prepare_loaded_image(im, _exif_orientation(im), jpeg_downscale=jpeg_downscale)
            return [_extract_blocks(prepared, block_count_per_side, orientation) for orientation in orientations]
    except _READ_ERRORS as e:
        logging.warning(_IMAGE_READ_ERROR, type(e).__name__, sanitize_log_text(e))
        return [[] for _ in orientations]
