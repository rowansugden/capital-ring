"""
Tests for the printable maps' background: the camera arithmetic, and that a render is cached.

The browser itself is never opened: `basemap.screenshot` is replaced by a fake that hands back a
small grey PNG, so these run offline and in milliseconds.
"""

import json
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from capital_ring import basemap
from capital_ring.basemap import TILE_SIZE_PX, WORLD_WIDTH_M, camera_for, render_basemap

# About 4 km square round Wimbledon Common, in the maps' British National Grid metres.
BOUNDS = (521_000.0, 170_000.0, 525_000.0, 174_000.0)


@pytest.fixture
def fake_screenshot(monkeypatch):
    """
    Replace the browser with a grey 20 x 20 PNG drawn over the lat/lon bounds asked for, recording calls.
    """

    calls = []

    def screenshot(lon, lat, zoom, css_width, css_height, pixel_ratio):
        """
        Stand-in for `basemap.screenshot`: a flat grey picture of a box round (lon, lat).
        """

        calls.append({"zoom": zoom, "css_width": css_width, "css_height": css_height, "pixel_ratio": pixel_ratio})
        buffer = BytesIO()
        Image.new("RGBA", (20, 20), (200, 200, 200, 255)).save(buffer, format="PNG")

        return buffer.getvalue(), [[lon - 0.03, lat - 0.02], [lon + 0.03, lat + 0.02]]

    monkeypatch.setattr(basemap, "screenshot", screenshot)

    return calls


def test_camera_fits_the_width_exactly_and_follows_the_extent_s_shape():
    """
    The zoom puts the extent's width across `css_width` pixels, and the height keeps its proportions.
    """

    west, south, east, north = -20_000.0, 6_700_000.0, 20_000.0, 6_720_000.0

    lon, lat, zoom, css_height = camera_for((west, south, east, north), css_width=1000)

    assert TILE_SIZE_PX * 2**zoom * (east - west) / WORLD_WIDTH_M == pytest.approx(1000)
    assert css_height == 500
    assert lon == pytest.approx(0, abs=1e-9)
    assert 51 < lat < 52


def test_twice_the_ground_is_one_zoom_level_out():
    """
    Doubling the span a map covers at the same width takes one zoom level off.
    """

    _, _, near, _ = camera_for((0, 0, 10_000, 10_000))
    _, _, far, _ = camera_for((0, 0, 20_000, 20_000))

    assert near - far == pytest.approx(1)


def test_render_is_scaled_to_the_width_asked_for_and_warped_into_the_grid(fake_screenshot, tmp_path):
    """
    The pixel ratio turns the CSS layout into `width_px`, and the image comes back in BNG metres.
    """

    image, (left, right, bottom, top) = render_basemap(BOUNDS, 2000, css_width=1000, cache_dir=tmp_path)

    assert fake_screenshot[0]["pixel_ratio"] == 2
    assert image.shape[2] == 4
    # The fake drew about 4 km by 4.4 km round the middle of BOUNDS, so the warped extent is there too.
    assert left < 523_000 < right and bottom < 172_000 < top
    assert 3_000 < right - left < 6_000


def test_a_second_render_of_the_same_map_comes_from_the_cache(fake_screenshot, tmp_path):
    """
    Re-rendering a map opens no browser: the PNG and the bounds it was drawn at are on disk.
    """

    first, _ = render_basemap(BOUNDS, 2000, cache_dir=tmp_path)
    second, _ = render_basemap(BOUNDS, 2000, cache_dir=tmp_path)
    render_basemap(BOUNDS, 3000, cache_dir=tmp_path)

    assert len(fake_screenshot) == 2
    assert np.array_equal(first, second)
    # One PNG and its drawn bounds per distinct picture.
    metas = sorted(tmp_path.glob("*.json"))
    assert len(metas) == 2
    assert all(meta.with_suffix(".png").exists() and json.loads(meta.read_text()) for meta in metas)
