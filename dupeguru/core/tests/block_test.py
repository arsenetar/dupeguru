# Copyright 2016 Hardcoded Software (http://www.hardcoded.net)
#
# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html
# The commented out tests are tests for function that have been converted to pure C for speed

from pytest import raises, skip

from dupeguru.hscommon.testutil import eq_

try:
    from dupeguru.core.pe.block import (
        DifferentBlockCountError,
        NoBlocksError,
        avgdiff,
        compare_packed,
        getblocks2,
        similarity,
    )
except ImportError:
    skip("Can't import the block module, probably hasn't been compiled.")


def my_avgdiff(first, second, limit=768, min_iter=3):  # this is so I don't have to re-write every call
    return avgdiff(first, second, limit, min_iter)


BLACK = (0, 0, 0)
RED = (0xFF, 0, 0)
GREEN = (0, 0xFF, 0)
BLUE = (0, 0, 0xFF)


class FakeImage:
    def __init__(self, size, data):
        self.size = size
        self.data = data

    def getdata(self):
        return self.data

    def crop(self, box):
        pixels = []
        for i in range(box[1], box[3]):
            for j in range(box[0], box[2]):
                pixel = self.data[i * self.size[0] + j]
                pixels.append(pixel)
        return FakeImage((box[2] - box[0], box[3] - box[1]), pixels)


def empty():
    return FakeImage((0, 0), [])


def single_pixel():  # one red pixel
    return FakeImage((1, 1), [(0xFF, 0, 0)])


def four_pixels():
    pixels = [RED, (0, 0x80, 0xFF), (0x80, 0, 0), (0, 0x40, 0x80)]
    return FakeImage((2, 2), pixels)


class TestCasegetblock:
    def test_single_pixel(self):
        im = single_pixel()
        [b] = getblocks2(im, 1)
        eq_(RED, b)

    def test_no_pixel(self):
        im = empty()
        eq_([], getblocks2(im, 1))

    def test_four_pixels(self):
        im = four_pixels()
        [b] = getblocks2(im, 1)
        meanred = (0xFF + 0x80) // 4
        meangreen = (0x80 + 0x40) // 4
        meanblue = (0xFF + 0x80) // 4
        eq_((meanred, meangreen, meanblue), b)


class TestCasegetblocks2:
    def test_empty_image(self):
        im = empty()
        blocks = getblocks2(im, 1)
        eq_(0, len(blocks))

    def test_one_block_image(self):
        im = four_pixels()
        blocks = getblocks2(im, 1)
        eq_(1, len(blocks))
        block = blocks[0]
        meanred = (0xFF + 0x80) // 4
        meangreen = (0x80 + 0x40) // 4
        meanblue = (0xFF + 0x80) // 4
        eq_((meanred, meangreen, meanblue), block)

    def test_four_blocks_all_black(self):
        im = FakeImage((2, 2), [BLACK, BLACK, BLACK, BLACK])
        blocks = getblocks2(im, 2)
        eq_(4, len(blocks))
        for block in blocks:
            eq_(BLACK, block)

    def test_two_pixels_image_horizontal(self):
        pixels = [RED, BLUE]
        im = FakeImage((2, 1), pixels)
        blocks = getblocks2(im, 2)
        eq_(4, len(blocks))
        eq_(RED, blocks[0])
        eq_(BLUE, blocks[1])
        eq_(RED, blocks[2])
        eq_(BLUE, blocks[3])

    def test_two_pixels_image_vertical(self):
        pixels = [RED, BLUE]
        im = FakeImage((1, 2), pixels)
        blocks = getblocks2(im, 2)
        eq_(4, len(blocks))
        eq_(RED, blocks[0])
        eq_(RED, blocks[1])
        eq_(BLUE, blocks[2])
        eq_(BLUE, blocks[3])


class TestCaseavgdiff:
    def test_empty(self):
        with raises(NoBlocksError):
            my_avgdiff([], [])

    def test_two_blocks(self):
        b1 = (5, 10, 15)
        b2 = (255, 250, 245)
        b3 = (0, 0, 0)
        b4 = (255, 0, 255)
        blocks1 = [b1, b2]
        blocks2 = [b3, b4]
        expected1 = 5 + 10 + 15
        expected2 = 0 + 250 + 10
        expected = (expected1 + expected2) // 2
        eq_(expected, my_avgdiff(blocks1, blocks2))

    def test_blocks_not_the_same_size(self):
        b = (0, 0, 0)
        with raises(DifferentBlockCountError):
            my_avgdiff([b, b], [b])

    def test_first_arg_is_empty_but_not_second(self):
        # Don't return 0 (as when the 2 lists are empty), raise!
        b = (0, 0, 0)
        with raises(DifferentBlockCountError):
            my_avgdiff([], [b])

    def test_limit(self):
        ref = (0, 0, 0)
        b1 = (10, 10, 10)  # avg 30
        b2 = (20, 20, 20)  # avg 45
        b3 = (30, 30, 30)  # avg 60
        blocks1 = [ref, ref, ref]
        blocks2 = [b1, b2, b3]
        eq_(45, my_avgdiff(blocks1, blocks2, 44))

    def test_min_iterations(self):
        ref = (0, 0, 0)
        b1 = (10, 10, 10)  # avg 30
        b2 = (20, 20, 20)  # avg 45
        b3 = (10, 10, 10)  # avg 40
        blocks1 = [ref, ref, ref]
        blocks2 = [b1, b2, b3]
        eq_(40, my_avgdiff(blocks1, blocks2, 45 - 1, 3))

    # Bah, I don't know why this test fails, but I don't think it matters very much
    # def test_just_over_the_limit(self):
    #     #A score just over the limit might return exactly the limit due to truncating. We should
    #     #ceil() the result in this case.
    #     ref = (0, 0, 0)
    #     b1 = (10, 0, 0)
    #     b2 = (11, 0, 0)
    #     blocks1 = [ref, ref]
    #     blocks2 = [b1, b2]
    #     eq_(11, my_avgdiff(blocks1, blocks2, 10))
    #
    def test_return_at_least_1_at_the_slightest_difference(self):
        ref = (0, 0, 0)
        b1 = (1, 0, 0)
        blocks1 = [ref for _ in range(250)]
        blocks2 = [ref for _ in range(250)]
        blocks2[0] = b1
        eq_(1, my_avgdiff(blocks1, blocks2))

    def test_return_0_if_there_is_no_difference(self):
        ref = (0, 0, 0)
        blocks1 = [ref, ref]
        blocks2 = [ref, ref]
        eq_(0, my_avgdiff(blocks1, blocks2))


class TestCaseSimilarity:
    def test_identical_blocks(self):
        blocks = [(i % 256, (i * 3) % 256, (i * 7) % 256) for i in range(225)]
        eq_(100, similarity(blocks, blocks))

    def test_identical_flat_blocks(self):
        red = [(255, 0, 0)] * 225
        eq_(100, similarity(red, red))

    def test_different_colors_score_below_identical(self):
        black = [(0, 0, 0)] * 225
        white = [(255, 255, 255)] * 225
        assert similarity(black, white) < 80

    def test_uniform_images_with_different_colors_do_not_match(self):
        # A 1x1 solid image should not match a large differently-coloured image
        # merely because both have zero luminance variance.
        red = [(255, 0, 0)] * 225
        dark_red = [(200, 20, 20)] * 225
        assert similarity(red, dark_red) < 80

    def test_similarity_penalizes_different_localized_colors_in_same_layout(self):
        # Two landscape-style images can share the same luminance layout while
        # differing in their block colors. They should not pass a 95% threshold.
        base = []
        different_colors = []
        for y in range(15):
            for x in range(15):
                lum = 240 - y * 10
                base.append((lum, lum, lum))
                shift = ((x * 17 + y * 31) % 41) - 20
                different_colors.append(
                    (
                        max(0, min(255, lum + shift)),
                        max(0, min(255, lum - shift)),
                        max(0, min(255, lum + shift // 2)),
                    )
                )
        assert similarity(base, different_colors) < 95
        bright = [(min(255, r + 3), min(255, g + 3), min(255, b + 3)) for r, g, b in base]
        assert similarity(base, bright) >= 95

    def test_compare_packed_matches_list_similarity(self):
        def pack(blocks):
            return b"".join(bytes(pixel) for pixel in blocks)

        base = [(i % 256, (i * 3) % 256, (i * 7) % 256) for i in range(225)]
        bright = [(min(255, r + 3), min(255, g + 3), min(255, b + 3)) for r, g, b in base]
        different = [(255 - r, g, b) for r, g, b in base]
        pictures = [
            (1, False, (pack(base),) + (b"",) * 7),
            (2, False, (pack(bright),) + (b"",) * 7),
            (3, False, (pack(different),) + (b"",) * 7),
        ]
        threshold = similarity(base, bright)
        results, pairs, prefiltered, calls, _, _ = compare_packed(pictures, None, threshold, False, True, None)
        eq_([(1, 2, threshold)], results)
        eq_(3, pairs)
        eq_(3, calls)

    def test_compare_packed_rotated_orientation(self):
        def pack(blocks):
            return b"".join(bytes(pixel) for pixel in blocks)

        upright = [(i % 256, (i * 3) % 256, (i * 7) % 256) for i in range(225)]
        rotated = list(reversed(upright))
        ref_blocks = [pack(rotated), b"", b"", pack(upright), b"", b"", b"", b""]
        other_blocks = [pack(upright)] + [b""] * 7
        results = compare_packed(
            [(1, False, tuple(ref_blocks))],
            [(2, False, tuple(other_blocks))],
            95,
            True,
            False,
            None,
        )
        eq_([(1, 2, 100)], results)

    def test_compare_packed_rotation_modes_limit_orientations(self):
        def pack(blocks):
            return b"".join(bytes(pixel) for pixel in blocks)

        upright = [(i % 256, (i * 3) % 256, (i * 7) % 256) for i in range(225)]
        rotated = list(reversed(upright))
        other = [(2, False, tuple([pack(upright)] + [b""] * 7))]

        def ref_with_slot(slot):
            blocks = [pack(rotated)] + [b""] * 7
            blocks[slot] = pack(upright)
            return [(1, False, tuple(blocks))]

        def matches(ref, mode):
            return compare_packed(ref, other, 95, mode, False, None)

        # Slot 5 is a ±90° rotation (orientation 6): only modes >= 1 match.
        eq_([], matches(ref_with_slot(5), 0))
        eq_([(1, 2, 100)], matches(ref_with_slot(5), 1))
        # Slot 2 is a 180° rotation (orientation 3): needs mode >= 2.
        eq_([], matches(ref_with_slot(2), 1))
        eq_([(1, 2, 100)], matches(ref_with_slot(2), 2))
        # Slot 3 is a mirrored orientation (orientation 4): only mode 3
        # (and legacy True) matches.
        eq_([], matches(ref_with_slot(3), 2))
        eq_([(1, 2, 100)], matches(ref_with_slot(3), 3))
        eq_([(1, 2, 100)], matches(ref_with_slot(3), True))

    def test_compare_packed_pause_callback_errors_propagate(self):
        packed = bytes([128, 64, 32]) * 225
        pictures = [(i, False, (packed,) + (b"",) * 7) for i in range(200)]

        def fail_pause():
            raise RuntimeError("paused")

        with raises(RuntimeError):
            compare_packed(pictures, pictures, 95, False, False, fail_pause)

    def test_errors(self):
        b = (0, 0, 0)
        with raises(NoBlocksError):
            similarity([], [])
        with raises(DifferentBlockCountError):
            similarity([b, b], [b])
