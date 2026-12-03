"""
Tests for the printable maps: that they are drawn, closed, and composed the same way for every stage.

Pixels are not compared — that breaks on every matplotlib upgrade. What is asserted is the recipe.
"""

import matplotlib.pyplot as plt
import numpy as np
import pytest
from PIL import Image
from shapely.geometry import LineString

from capital_ring.maps import (
    BASEMAP_CREDIT,
    STAGE_MIN_SPAN_M,
    fade,
    plot_ring_map,
    plot_stage_map,
    reduce_colours,
    save_png,
    stage_extent,
    stage_slug,
    stage_title,
)
from capital_ring.routes import ROUTE_CRS


def test_stage_extent_is_square_around_the_stage():
    """
    A long thin stage gets a square box, widened on its short side, with the stage in the middle.
    """

    extent = stage_extent(LineString([(0, 0), (10_000, 1000)]))
    xmin, ymin, xmax, ymax = extent.bounds

    assert xmax - xmin == pytest.approx(ymax - ymin)
    assert xmax - xmin > 10_000
    assert (xmin + xmax) / 2 == pytest.approx(5000)


def test_a_short_stage_is_not_blown_up_past_the_minimum_span():
    """
    A 500 m stage is drawn in at least `STAGE_MIN_SPAN_M` of surroundings.
    """

    xmin, _, xmax, _ = stage_extent(LineString([(0, 0), (500, 0)])).bounds

    assert xmax - xmin >= STAGE_MIN_SPAN_M


def test_stage_names_sort_into_walking_order(walk):
    """
    The PNG name is zero-padded, so stage 2 sorts before stage 10.
    """

    stage = next(walk.stages.assign(route="Test Ring").itertuples())

    assert stage_slug(stage) == "stage_01_west_end_to_corner"
    assert stage_title(stage) == "Stage 1 of the Test Ring: West End to Corner (1.0 km)"


def test_plot_stage_map_draws_and_closes_its_figure(walk):
    """
    A stage map is produced, titled, keyed, and leaves no figure open behind it.
    """

    plt.close("all")
    stage = next(walk.stages.itertuples())
    fig = plot_stage_map(
        stage,
        walk.ring,
        walk.parks_m,
        walk.along_by_stage[1],
        walk.outline,
        walk.water.to_crs(ROUTE_CRS),
        walk.waterway.to_crs(ROUTE_CRS),
    )
    ax = fig.axes[0]
    texts = [text.get_text() for text in ax.texts]

    assert plt.get_fignums() == []
    assert ax.get_title().startswith("Stage 1 of the Test Ring")
    assert ax.get_legend() is not None
    # Both ends named, and both parks on the stage, each written once.
    for name in ("West End", "Corner", "Alpha Park", "Beta Wood"):
        assert texts.count(name) == 1, name


def test_plot_ring_map_draws_and_closes_its_figure(walk):
    """
    The overview is produced with its title and key, and closed.
    """

    plt.close("all")
    crossed = walk.along[walk.along["crosses"]]
    fig = plot_ring_map(walk.route, walk.parks, crossed, walk.outline, walk.water, walk.waterway)

    assert plt.get_fignums() == []
    assert fig.axes[0].get_title() == "Parks along the Capital Ring"


def test_save_png_writes_a_palette_image_at_the_drawn_dpi(walk, tmp_path):
    """
    A saved map is a palette PNG of at most 256 colours, and still records the dpi it was drawn at.
    """

    path = tmp_path / "stage.png"
    save_png(_stage_map(walk, basemap=False), path, {"dpi": 72})

    with Image.open(path) as image:
        assert image.mode == "P"
        assert len(image.getcolors(256)) <= 256
        assert round(image.info["dpi"][0]) == 72


def test_reduce_colours_flattens_transparency_onto_white():
    """
    A fully transparent pixel comes out white, not the black hidden behind it.
    """

    image = Image.new("RGBA", (2, 1), (0, 0, 0, 0))
    image.putpixel((1, 0), (200, 0, 0, 255))
    reduced = reduce_colours(image).convert("RGB")

    assert reduced.getpixel((0, 0)) == (255, 255, 255)
    assert reduced.getpixel((1, 0)) == (200, 0, 0)


def _stage_map(walk, **kwargs):
    """
    Stage 1's map, drawn from the synthetic walk.
    """

    stage = next(walk.stages.itertuples())

    return plot_stage_map(
        stage,
        walk.ring,
        walk.parks_m,
        walk.along_by_stage[1],
        walk.outline,
        walk.water.to_crs(ROUTE_CRS),
        walk.waterway.to_crs(ROUTE_CRS),
        **kwargs,
    )


def test_fade_washes_an_image_halfway_to_white_and_keeps_its_alpha():
    """
    Black faded by 0.5 is mid-grey, white stays white, and transparency is untouched.
    """

    image = np.array([[[0, 0, 0, 255], [255, 255, 255, 0]]], dtype=np.uint8)

    faded = fade(image, 0.5)

    assert faded[0, 0].tolist() == [128, 128, 128, 255]
    assert faded[0, 1].tolist() == [255, 255, 255, 0]


def test_stage_map_lays_a_faded_basemap_over_exactly_its_extent(walk, fake_basemap):
    """
    The tiles are fetched once for the stage's square, drawn faded beneath everything, and credited.
    """

    fig = _stage_map(walk)
    ax = fig.axes[0]
    stage = next(walk.stages.itertuples())

    assert len(fake_basemap) == 1
    bounds, width_px = fake_basemap[0]
    assert bounds == pytest.approx(stage_extent(stage.geometry).bounds)
    # As many pixels across as the square axes will be in the PNG saved at 150 dpi.
    fig_px = fig.get_figwidth() * 150
    assert 0.5 * fig_px < width_px < fig_px
    # The extent is put back after the image is drawn, rather than grown to the tiles'.
    assert (ax.get_xlim()[0], ax.get_ylim()[0], ax.get_xlim()[1], ax.get_ylim()[1]) == pytest.approx(bounds)
    [image] = ax.images
    assert image.get_zorder() < min(collection.get_zorder() for collection in ax.collections)
    assert image.get_array()[..., :3].min() == 128
    assert BASEMAP_CREDIT in [text.get_text() for text in ax.texts]


def test_no_basemap_means_no_tiles_and_no_credit(walk, fake_basemap):
    """
    `basemap=False` draws the map without fetching anything, for working offline.
    """

    ax = _stage_map(walk, basemap=False).axes[0]

    assert fake_basemap == []
    assert len(ax.images) == 0
    assert BASEMAP_CREDIT not in [text.get_text() for text in ax.texts]


def test_ring_map_has_the_basemap_and_the_edge_of_the_data_in_its_key(walk, fake_basemap):
    """
    The overview gets the street map too, and its key explains the dashed line round London.
    """

    crossed = walk.along[walk.along["crosses"]]
    ax = plot_ring_map(walk.route, walk.parks, crossed, walk.outline, walk.water, walk.waterway).axes[0]

    assert len(fake_basemap) == 1
    labels = [text.get_text() for text in ax.get_legend().get_texts()]
    assert "Edge of the park data" in labels
