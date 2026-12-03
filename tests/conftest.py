"""
Shared fixtures: a network guard, a fake background map, and a tiny synthetic walk built from shapes
a few hundred metres across.

Nothing in the suite touches Overpass or opens a browser for the background map. The walk fixture
stands in for `walk.load_walk`'s output — two stages, a park with a wood traced inside it, a garden
the path only passes, and an unnamed scrap far away — so the maps, the tables and the site can be
built from it in a fraction of a second.
"""

import socket
from types import SimpleNamespace

import geopandas as gpd
import matplotlib
import numpy as np
import pytest
from shapely.geometry import LineString, box

matplotlib.use("Agg")  # headless: tests must never try to open a window

from capital_ring import maps  # noqa: E402
from capital_ring.routes import ROUTE_CRS  # noqa: E402
from capital_ring.walk import features_along_route, features_by_stage, london_outline  # noqa: E402


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """
    Fail any test that tries to open a socket, rather than letting it hang on a real request.
    """

    def blocked(*args, **kwargs):
        """
        Stand-in for `socket.socket` that refuses to be constructed.
        """

        raise RuntimeError("test tried to use the network — mock the fetcher instead")

    monkeypatch.setattr(socket, "socket", blocked)


@pytest.fixture(autouse=True)
def fake_basemap(monkeypatch):
    """
    Replace the background render with a flat black 4 x 4 image, recording (bounds, width_px) per call.

    Black, so a test can tell the fade was applied: faded halfway it comes out mid-grey.
    """

    calls = []

    def fetch(bounds, width_px):
        """
        Stand-in for `basemap.render_basemap` as `maps` uses it: black, exactly covering `bounds`.
        """

        calls.append((bounds, width_px))
        image = np.zeros((4, 4, 4), dtype=np.uint8)
        image[..., 3] = 255
        xmin, ymin, xmax, ymax = bounds

        return image, (xmin, xmax, ymin, ymax)

    monkeypatch.setattr(maps, "render_basemap", fetch)

    return calls


def _stages():
    """
    Two stages in metres: 1 km east, then 1 km north.
    """

    return gpd.GeoDataFrame(
        {
            "route": ["Test Ring", "Test Ring"],
            "stage": [1, 2],
            "name": ["Test Ring 1", "Test Ring 2"],
            "osm_id": [11, 12],
            "from_place": ["West End", "Corner"],
            "to_place": ["Corner", "North End"],
            "parts": [1, 1],
        },
        geometry=[
            LineString([(530000, 180000), (531000, 180000)]),
            LineString([(531000, 180000), (531000, 181000)]),
        ],
        crs=ROUTE_CRS,
    )


def _parks_m():
    """
    Four green spaces in metres, with the columns `greens.load_parks` adds.

    Beta Wood lies inside Alpha Park, as a wood traced inside a park does in OSM: the path's 100 m
    through the wood is also 100 m through the park, and must not be counted twice.
    """

    return gpd.GeoDataFrame(
        {
            "park_id": [0, 1, 2, 3],
            "name": ["Alpha Park", "Beta Wood", "Gamma Garden", None],
            "kind": ["Park", "Wood", "Garden", "Park"],
            "leisure": ["park", None, "garden", "park"],
            "natural": [None, "wood", None, None],
        },
        geometry=[
            box(530200, 179900, 530400, 180100),
            box(530250, 179950, 530350, 180050),
            box(531010, 180400, 531100, 180500),
            box(533000, 183000, 533100, 183100),
        ],
        crs=ROUTE_CRS,
    )


@pytest.fixture
def walk(tmp_path):
    """
    A `load_walk`-shaped namespace for a two-stage walk, built from synthetic shapes.
    """

    stages = _stages()
    parks_m = _parks_m()
    ring_line = LineString([(530000, 180000), (531000, 180000), (531000, 181000)])
    ring = gpd.GeoDataFrame(
        {
            "name": ["Test Ring"],
            "osm_id": [10],
            "route_type": ["superroute"],
            "roundtrip": ["no"],
            "parts": [1],
            "gap_m": [1414.2],
            "bridged_m": [0.0],
        },
        geometry=[ring_line],
        crs=ROUTE_CRS,
    )
    boroughs = gpd.GeoDataFrame(
        {"name": ["Testham"]}, geometry=[box(529000, 179000, 534000, 184000)], crs=ROUTE_CRS
    ).to_crs("EPSG:4326")
    parks = parks_m.to_crs("EPSG:4326")

    return SimpleNamespace(
        name="Test Ring",
        buffer_m=20,
        london_dir=tmp_path / "london",
        route=ring.to_crs("EPSG:4326"),
        ring=ring,
        stages=stages,
        parks=parks,
        parks_m=parks_m,
        along=features_along_route(ring, parks, buffer_m=20),
        along_by_stage=features_by_stage(stages, parks_m, buffer_m=20),
        boroughs=boroughs,
        outline=london_outline(boroughs),
        water=gpd.GeoDataFrame(
            {"name": ["Pond"]}, geometry=[box(530600, 180200, 530700, 180300)], crs=ROUTE_CRS
        ).to_crs("EPSG:4326"),
        waterway=gpd.GeoDataFrame(
            {"name": ["Brook"]}, geometry=[LineString([(529500, 180500), (532000, 180600)])], crs=ROUTE_CRS
        ).to_crs("EPSG:4326"),
    )
