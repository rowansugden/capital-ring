"""
Tests for building the interactive map's data: the stage properties, the sidebar lists, and the files.
"""

import json
import re

import geopandas as gpd
from shapely.geometry import box

from capital_ring.maps import BASEMAP_FADE, GREEN_BACKDROP, GREEN_ON_ROUTE
from capital_ring.site import DATA_FILES, build_site, park_entries, stage_lists, write_geojson


def test_stage_lists_are_comma_fenced_so_stage_1_never_matches_stage_11():
    """
    ",1," is a substring of ",1,4," but not of ",11," — the browser's filter relies on it.
    """

    along_by_stage = {
        1: gpd.GeoDataFrame({"park_id": [5], "crosses": [True]}),
        4: gpd.GeoDataFrame({"park_id": [5], "crosses": [True]}),
        11: gpd.GeoDataFrame({"park_id": [6, 7], "crosses": [True, False]}),
    }

    crossed, passed = stage_lists(along_by_stage)

    assert crossed == {5: ",1,4,", 6: ",11,"}
    assert passed == {7: ",11,"}
    assert ",1," not in crossed[6]


def test_park_entries_fold_a_shape_mapped_twice_under_one_name(walk):
    """
    Two overlapping features with the same name are one row, remembering both ids (Wimbledon Common).
    """

    along = walk.along_by_stage[1].copy()
    along["name"] = "Alpha Park"

    entries = park_entries(along, walk.parks_m)

    assert len(entries) == 1
    assert sorted(entries[0]["park_ids"]) == [0, 1]
    assert entries[0]["metres_in"] == 200


def test_park_entries_keep_separate_places_that_share_a_name(walk):
    """
    Two features with the same name that don't overlap are two rows (the Greenway is two stretches).
    """

    parks_m = walk.parks_m.copy()
    parks_m.loc[1, "geometry"] = box(530700, 179950, 530800, 180050)
    along = walk.along_by_stage[1].copy()
    along["name"] = "Greenway"
    along.loc[along["park_id"] == 1, "geometry"] = box(530700, 179950, 530800, 180050)

    entries = park_entries(along, parks_m)

    assert len(entries) == 2


def test_park_entries_are_in_walking_order_with_ring_distances(walk):
    """
    Rows come in the order the path meets them, with the stage's offset added for the ring distance.
    """

    entries = park_entries(walk.along_by_stage[1], walk.parks_m, km_offset=10.0)

    assert [entry["name"] for entry in entries] == ["Alpha Park", "Beta Wood"]
    assert entries[0]["km"] == 0.2
    assert entries[0]["ring_km"] == 10.2
    assert len(entries[0]["bounds"]) == 4


def test_write_geojson_is_compact_and_drops_nulls(tmp_path):
    """
    No spaces, no null properties, coordinates as written.
    """

    frame = gpd.GeoDataFrame({"name": [None], "kind": ["Park"]}, geometry=[box(0, 0, 1, 1)], crs="EPSG:4326")
    path = tmp_path / "out.geojson"

    write_geojson(frame, path)
    text = path.read_text()

    assert ": " not in text and ", " not in text
    assert json.loads(text)["features"][0]["properties"] == {"kind": "Park"}


def test_build_site_writes_every_file_the_page_loads(walk, tmp_path):
    """
    The page, its script and stylesheet, and every data file `app.js` fetches.
    """

    site = tmp_path / "site"
    build_site(walk, site_dir=site, maps_dir=tmp_path / "no_maps", photo_dir=tmp_path / "no_photos")

    for name in ("index.html", "app.js", "app.css", "data/guide.json"):
        assert (site / name).exists(), name
    for name in DATA_FILES:
        assert (site / "data" / f"{name}.geojson").exists(), name
        # The page's script and the build agree on the list of files.
        assert f'"{name}"' in (site / "app.js").read_text()


def test_every_icon_the_pages_and_manifest_name_is_built(walk, tmp_path):
    """
    The pages' icon links and the home-screen manifest's icons all point at files the build writes.
    """

    site = tmp_path / "site"
    build_site(walk, site_dir=site, maps_dir=tmp_path / "no_maps", photo_dir=tmp_path / "no_photos")

    manifest = json.loads((site / "manifest.webmanifest").read_text())
    named = {icon["src"] for icon in manifest["icons"]}
    for page in ("index.html", "photos.html"):
        head = (site / page).read_text().split("</head>")[0]
        assert 'rel="manifest" href="manifest.webmanifest"' in head, page
        named |= set(re.findall(r'<link rel="(?:icon|apple-touch-icon)"[^>]*href="([^"]+)"', head))
    assert "apple-touch-icon.png" in named
    for name in named:
        assert (site / name).exists(), name


def test_the_guide_carries_the_printable_maps_colours_and_figures(walk, tmp_path):
    """
    The browser draws in the matplotlib constants' colours, and the ring adds up from its stages.
    """

    site = tmp_path / "site"
    build_site(walk, site_dir=site, maps_dir=tmp_path / "no_maps", photo_dir=tmp_path / "no_photos")
    guide = json.loads((site / "data" / "guide.json").read_text())

    assert guide["colors"]["backdrop"] == GREEN_BACKDROP
    assert guide["colors"]["on_route"] == GREEN_ON_ROUTE
    assert guide["colors"]["basemap_fade"] == BASEMAP_FADE
    assert [stage["stage"] for stage in guide["stages"]] == [1, 2]
    assert guide["stages"][1]["start_km"] == 1.0
    assert guide["route"]["km_in_parks"] == 0.2
    assert guide["route"]["parks_crossed"] == 2
    assert guide["route"]["map"] is None
    assert [entry["name"] for entry in guide["parks"]["2"]] == ["Gamma Garden"]


def test_parks_carry_the_stages_that_cross_and_pass_them(walk, tmp_path):
    """
    Alpha Park is crossed on stage 1, Gamma Garden only passed on stage 2, and the unnamed far scrap
    isn't sent at all: it would only slow the map, and it still counts in the figures.
    """

    site = tmp_path / "site"
    build_site(walk, site_dir=site, maps_dir=tmp_path / "no_maps", photo_dir=tmp_path / "no_photos")
    parks = json.loads((site / "data" / "parks.geojson").read_text())["features"]
    by_id = {feature["properties"]["park_id"]: feature["properties"] for feature in parks}

    assert by_id[0]["crossed"] == ",1,"
    assert by_id[2]["crossed"] == "" and by_id[2]["passed"] == ",2,"
    assert 3 not in by_id
    assert all(properties.get("name") for properties in by_id.values())


def test_printable_maps_are_copied_and_linked(walk, tmp_path):
    """
    A rendered stage PNG is copied into the site and linked from that stage; the others get no link.
    """

    maps_dir = tmp_path / "outputs"
    (maps_dir / "stages").mkdir(parents=True)
    (maps_dir / "stages" / "stage_01_west_end_to_corner.png").write_bytes(b"png")

    site = tmp_path / "site"
    build_site(walk, site_dir=site, maps_dir=maps_dir, photo_dir=tmp_path / "no_photos")
    guide = json.loads((site / "data" / "guide.json").read_text())

    assert guide["stages"][0]["map"] == "maps/stages/stage_01_west_end_to_corner.png"
    assert (site / guide["stages"][0]["map"]).read_bytes() == b"png"
    assert guide["stages"][1]["map"] is None


def test_labels_are_one_point_per_named_park_on_the_walk(walk, tmp_path):
    """
    Named parks crossed or passed get a label; the unnamed scrap off the route doesn't.
    """

    site = tmp_path / "site"
    build_site(walk, site_dir=site, maps_dir=tmp_path / "no_maps", photo_dir=tmp_path / "no_photos")
    labels = json.loads((site / "data" / "labels.geojson").read_text())["features"]

    assert sorted(feature["properties"]["name"] for feature in labels) == ["Alpha Park", "Beta Wood", "Gamma Garden"]
    assert {feature["geometry"]["type"] for feature in labels} == {"Point"}


def test_outline_is_one_line_round_the_area_with_park_data(walk, tmp_path):
    """
    London's outline goes to the page as its boundary line, not a filled polygon over the parks.
    """

    site = tmp_path / "site"
    build_site(walk, site_dir=site, maps_dir=tmp_path / "no_maps", photo_dir=tmp_path / "no_photos")
    features = json.loads((site / "data" / "outline.geojson").read_text())["features"]

    assert len(features) == 1
    assert features[0]["geometry"]["type"] in ("LineString", "MultiLineString")
