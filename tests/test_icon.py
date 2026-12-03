"""
Tests for the site icon: its size, a full-bleed background, the post and ring drawn, every size written.
"""

import pytest
from PIL import Image

from capital_ring.icon import ICON_FILES, POST_X, RING_RADIUS, RING_THICKNESS, RING_Y, STYLES, draw_icon, write_icons


def _close(pixel, colour, tolerance=10):
    """
    Whether an RGB pixel is within `tolerance` of `colour` on every channel.
    """

    return all(abs(a - b) <= tolerance for a, b in zip(pixel, colour, strict=True))


def _background_at(style, y):
    """
    The colourway's background colour at height `y` (0 to 1): its one colour, or along its gradient.
    """

    background = STYLES[style]["background"]
    if isinstance(background[0], int):
        return background
    top, bottom = background

    return tuple(round(a + (b - a) * y) for a, b in zip(top, bottom, strict=True))


def test_draw_icon_is_a_square_of_the_requested_size():
    """
    The icon comes back RGB (no transparency, which iOS would show as black) at the size asked for.
    """

    image = draw_icon(180)

    assert image.size == (180, 180)
    assert image.mode == "RGB"


@pytest.mark.parametrize("style", sorted(STYLES))
def test_icon_has_full_bleed_background_and_a_post_with_a_ring(style):
    """
    The background reaches every corner (the OS rounds them), the ring shows the background through
    its middle, and the post runs off the bottom edge.
    """

    size = 512
    image = draw_icon(size, style)
    post = STYLES[style]["post"]

    for x, y in [(0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1)]:
        assert _close(image.getpixel((x, y)), _background_at(style, y / size)), (x, y)
    middle_of_band = RING_Y - RING_RADIUS + RING_THICKNESS / 2
    assert _close(image.getpixel((round(POST_X * size), round(middle_of_band * size))), post)
    assert _close(image.getpixel((round(POST_X * size), round(RING_Y * size))), _background_at(style, RING_Y))
    assert _close(image.getpixel((round(POST_X * size), size - 1)), post)


def test_write_icons_writes_every_size(tmp_path):
    """
    Each file in `ICON_FILES` is written as an RGB PNG of its own size.
    """

    write_icons(tmp_path)

    for name, size in ICON_FILES.items():
        with Image.open(tmp_path / name) as image:
            assert image.format == "PNG"
            assert image.mode == "RGB"
            assert image.size == (size, size), name
