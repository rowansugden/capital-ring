"""
Tests for the green-space snapshot: importing it from per-borough downloads, and reading it back.
"""

import json

import geopandas as gpd
import pytest
from shapely.geometry import LineString, MultiPoint, Point, box

from capital_ring.greens import (
    PARKS_TAGS,
    filter_to_tags,
    import_snapshot,
    kind_label,
    load_boroughs,
    load_parks,
    load_source,
    load_water,
    remove_points,
)
from capital_ring.paths import PROJECT_DIR

CRS = "EPSG:4326"


def _write_place(place_dir, place, boundary, green, water, waterway):
    """
    Lay out one place the way Urban_Green_Spaces' `download_place` does: four GeoParquet files.
    """

    place_dir.mkdir(parents=True)
    (place_dir / "place.json").write_text(json.dumps({"place": place}))
    gpd.GeoDataFrame(geometry=[boundary], crs=CRS).to_parquet(place_dir / "boundary.parquet")
    green.to_parquet(place_dir / "green_spaces.parquet")
    water.to_parquet(place_dir / "water.parquet")
    waterway.to_parquet(place_dir / "waterway.parquet")


@pytest.fixture
def source(tmp_path):
    """
    Two boroughs whose downloads share a park straddling the border, each holding only its half.

    The Richmond Park case: a feature in two places' files, clipped differently in each, which must
    be reassembled rather than represented by whichever copy is read first.
    """

    root = tmp_path / "london_boroughs"
    west, east = box(-0.02, 51.49, 0.0, 51.51), box(0.0, 51.49, 0.02, 51.51)
    for slug, place, boundary, half in (
        ("west_london", "West, London", west, box(-0.005, 51.495, 0.0, 51.505)),
        ("east_london", "East, London", east, box(0.0, 51.495, 0.005, 51.505)),
    ):
        green = gpd.GeoDataFrame(
            {
                "element": ["way", "way", "way", "node", "way"],
                "id": [1, 10 if "west" in slug else 20, 30 if "west" in slug else 40, 50, 60 if "west" in slug else 70],
                "name": ["Border Park", f"{place} Wood", "Back garden", "Tree", "Verge"],
                "leisure": ["park", None, "garden", None, None],
                "natural": [None, "wood", None, None, None],
                "landuse": [None, None, None, None, "grass"],
                "garden:type": [None, None, "residential", None, None],
                "unwanted_tag": ["x"] * 5,
            },
            geometry=[
                half,
                box(boundary.bounds[0] + 0.001, 51.492, boundary.bounds[0] + 0.002, 51.493),
                box(boundary.bounds[0] + 0.003, 51.492, boundary.bounds[0] + 0.004, 51.493),
                Point(boundary.centroid.x, 51.5),
                box(boundary.bounds[0] + 0.005, 51.492, boundary.bounds[0] + 0.006, 51.493),
            ],
            crs=CRS,
        )
        water = gpd.GeoDataFrame({"name": ["Pond"], "water": ["pond"]}, geometry=[box(*half.bounds)], crs=CRS)
        waterway = gpd.GeoDataFrame(
            {"name": ["Brook", "Weir"], "waterway": ["stream", "weir"]},
            geometry=[LineString([(-0.02, 51.5), (0.02, 51.5)]), MultiPoint([(0.0, 51.5), (0.001, 51.5)])],
            crs=CRS,
        )
        _write_place(root / slug, place, boundary, green, water, waterway)

    return root


def test_import_reassembles_a_park_split_between_two_boroughs(source, tmp_path):
    """
    Each borough holds half of Border Park; the snapshot holds the whole of it, once.
    """

    layers = import_snapshot(source, tmp_path / "london")
    border = layers["green_spaces"][layers["green_spaces"]["name"] == "Border Park"]

    assert len(border) == 1
    assert border.geometry.iloc[0].bounds == pytest.approx((-0.005, 51.495, 0.005, 51.505))


def test_import_keeps_only_the_columns_used(source, tmp_path):
    """
    The hundreds of OSM tag columns a download carries are left behind.
    """

    green = import_snapshot(source, tmp_path / "london")["green_spaces"]

    assert "unwanted_tag" not in green.columns
    assert {"element", "id", "name", "leisure", "natural", "garden:type"} <= set(green.columns)


def test_import_drops_stray_nodes_from_water_and_green(source, tmp_path):
    """
    A tree mapped as a node and a weir's points would draw as dots; neither survives the import.
    """

    layers = import_snapshot(source, tmp_path / "london")

    assert "Tree" not in set(layers["green_spaces"]["name"])
    assert "Weir" not in set(layers["waterway"]["name"])


def test_import_writes_the_layers_and_where_they_came_from(source, tmp_path):
    """
    Four files and a `source.json` naming the folder and places read.
    """

    london = tmp_path / "london"
    import_snapshot(source, london)
    meta = load_source(london)

    assert sorted(path.stem for path in london.glob("*.parquet")) == ["boroughs", "green_spaces", "water", "waterway"]
    assert meta["places"] == ["east_london", "west_london"]
    assert meta["features"]["boroughs"] == 2
    assert sorted(load_boroughs(london)["name"]) == ["East", "West"]


def test_import_records_the_source_folder_relative_to_the_project(source, tmp_path):
    """
    `source_dir` in `source.json` is relative, so it doesn't publish the machine's home directory.
    """

    london = tmp_path / "london"
    import_snapshot(source, london)
    source_dir = load_source(london)["source_dir"]

    assert not source_dir.startswith("/")
    assert (PROJECT_DIR / source_dir).resolve() == source.resolve()


def test_import_refuses_a_folder_with_no_places(tmp_path):
    """
    Pointing the import at the wrong folder says what is missing rather than writing empty files.
    """

    (tmp_path / "empty").mkdir()

    with pytest.raises(FileNotFoundError, match="one sub-folder per place"):
        import_snapshot(tmp_path / "empty", tmp_path / "london")


def test_load_parks_filters_on_read(source, tmp_path):
    """
    Parks and woods come back; a back garden, grass verge and the node don't, and each gets a kind and id.

    Woodland is in the set because leaving `natural=wood` out made stage 1's map show Oxleas Meadow
    but not Oxleas Wood.
    """

    london = tmp_path / "london"
    import_snapshot(source, london)
    parks = load_parks(london)

    assert sorted(parks["name"]) == ["Border Park", "East, London Wood", "West, London Wood"]
    assert set(parks["kind"]) == {"Park", "Wood"}
    assert parks["park_id"].tolist() == list(range(len(parks)))
    assert "wood" in PARKS_TAGS["natural"]


def test_load_parks_takes_a_narrower_tag_set_without_reimporting(source, tmp_path):
    """
    The snapshot holds every green feature, so a different tag set needs no new import.
    """

    london = tmp_path / "london"
    import_snapshot(source, london)

    assert sorted(load_parks(london, tags={"leisure": ["park"]})["name"]) == ["Border Park"]


def test_reading_before_importing_names_the_command_to_run(tmp_path):
    """
    A missing snapshot raises with the fix in the message.
    """

    with pytest.raises(FileNotFoundError, match="import-green-spaces"):
        load_water(tmp_path / "nothing")


def test_kind_label_reads_the_first_matching_key():
    """
    A wood tagged both ways is named by `landuse`, which comes first in the tag set.
    """

    assert kind_label({"leisure": "nature_reserve"}) == "Nature reserve"
    assert kind_label({"landuse": "forest", "natural": "wood"}) == "Forest"
    assert kind_label({"leisure": "pitch"}) == "Green space"


def test_remove_points_handles_multipoints_and_collections():
    """
    MultiPoints go entirely; Points inside a GeometryCollection are stripped from it.
    """

    frame = gpd.GeoDataFrame(
        geometry=[MultiPoint([(0, 0), (1, 1)]), Point(0, 0), box(0, 0, 1, 1)], crs=CRS
    )

    assert remove_points(frame).geom_type.tolist() == ["Polygon"]


def test_filter_to_tags_with_no_matching_columns_is_empty():
    """
    A frame carrying none of the tag keys matches nothing, rather than everything.
    """

    frame = gpd.GeoDataFrame({"name": ["x"]}, geometry=[box(0, 0, 1, 1)], crs=CRS)

    assert filter_to_tags(frame, PARKS_TAGS).empty
