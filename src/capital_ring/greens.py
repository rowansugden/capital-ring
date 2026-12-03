"""
London's green spaces, water and borough boundaries: the project's own snapshot, and reading it.

The Capital Ring runs through fifteen boroughs, so the question "which parks does it pass" needs
green space for the whole of London rather than for any one place. That data was first downloaded
per borough by Urban_Green_Spaces, which fetches it from Overpass in two queries a place with a lot
of care over rate limits. Rather than repeat that machinery here, `import_snapshot` read those
downloads once and wrote four combined files under `data/raw/london/`, which are kept in git:

- `green_spaces`: every green feature of the widest tag set, duplicates across boroughs unioned,
  slimmed to the columns used here. Narrowed to `PARKS_TAGS` on *read*, not before saving — the
  lesson of Urban_Green_Spaces, where pre-filtered copies went stale every time a tag set changed.
- `water` and `waterway`: rivers, canals and other water, with stray OSM nodes taken out.
- `boroughs`: the 33 borough outlines, named.

Nothing here reads the other project: the snapshot is the project's own, and the import takes any
folder of per-place downloads laid out the same way. `source.json` records where the snapshot came
from and when.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import GeometryCollection

from capital_ring.paths import LONDON_DIR, PROJECT_DIR

# What counts as a park for this project: somewhere a walk can go through and a walker would call
# green. `natural=wood` belongs beside `landuse=forest` — OSM splits woodland between the two, and
# in London it is almost all `natural=wood` (Oxleas, Highgate, Sydenham Hill). Leaving it out made
# stage 1's map show Oxleas Meadow but not the wood it sits in. The same set as Urban_Green_Spaces'
# `PARKS_MAP_GREEN_TAGS`, which drew the original stage maps.
PARKS_TAGS = {
    "leisure": ["park", "garden", "nature_reserve"],
    "landuse": ["meadow", "forest"],
    "natural": ["heath", "wood"],
}

# Columns kept from the borough downloads, which carry hundreds of OSM tag columns, most of them
# all-null. These are the identity of a feature, its name, the tags `PARKS_TAGS` and `kind_label`
# read, and the two `remove_private` reads — enough to change the tag set without re-importing.
GREEN_COLUMNS = ("element", "id", "name", "leisure", "landuse", "natural", "access", "garden:type")
WATER_COLUMNS = ("element", "id", "name", "water", "waterway")

SNAPSHOT_LAYERS = ("green_spaces", "water", "waterway", "boroughs")

# The four files expected per place folder (as Urban_Green_Spaces writes them), and their formats.
SOURCE_LAYERS = ("boundary", "green_spaces", "water", "waterway")
SOURCE_SUFFIXES = (".parquet", ".geojson")


# ---- Cleaning ---------------------------------------------------------------------------------


def _drop_points_from_collection(geom):
    """
    A GeometryCollection with its Points taken out, or `geom` unchanged if it is anything else.
    """

    if isinstance(geom, GeometryCollection):
        kept = [part for part in geom.geoms if part.geom_type != "Point"]
        if len(kept) == 1:
            return kept[0]

        return GeometryCollection(kept)

    return geom


def remove_points(gdf):
    """
    Drop Point and MultiPoint features, and Points inside GeometryCollections.

    OSM maps some green spaces as a single node, and Overpass mixes nodes — a lock, a weir — into a
    waterway result. Drawn, both come out as stray dots sitting on the map.
    """

    if gdf.empty:
        return gdf

    geometry = gdf.geometry.apply(_drop_points_from_collection)
    is_point = geometry.geom_type.isin(["Point", "MultiPoint"]) | geometry.is_empty

    return gdf.set_geometry(geometry)[~is_point]


def remove_private(gdf):
    """
    Drop features tagged `access=private` or `garden:type=residential` — overwhelmingly back gardens.

    Some boroughs have their back gardens traced house by house, which would swamp the public green
    space. A feature carrying neither tag is kept, since a missing tag says nothing either way.
    """

    if gdf.empty:
        return gdf

    private = pd.Series(False, index=gdf.index)
    if "access" in gdf:
        private = private | gdf["access"].eq("private")
    if "garden:type" in gdf:
        private = private | gdf["garden:type"].eq("residential")

    return gdf[~private]


def filter_to_tags(gdf, tags):
    """
    Keep the rows matching a tag dict the way an Overpass query for it would: any key, any listed value.

    Keys missing from `gdf` are skipped, so this works on a frame where no feature carried a tag.
    """

    if gdf.empty:
        return gdf

    mask = None
    for key, values in tags.items():
        if key not in gdf.columns:
            continue
        matches = gdf[key].isin(values)
        mask = matches if mask is None else (mask | matches)

    if mask is None:
        return gdf.iloc[0:0]

    return gdf[mask]


def merge_duplicate_features(gdf, on=("element", "id")):
    """
    Union together rows that are the same OSM feature, so each appears once, whole.

    A feature straddling two boroughs is in both boroughs' downloads, and the copies need not agree:
    one may hold it clipped to its borough. Taking either copy left Richmond Park as a 0.5 ha sliver
    from Kingston's file; unioning them reassembles it, and is a no-op where the copies are
    identical. Non-geometry columns come from the first copy; rows seen once are left in place.
    """

    if gdf.empty or not set(on).issubset(gdf.columns):
        return gdf

    on = list(on)
    counts = gdf.groupby(on).size()
    duplicated = counts[counts > 1].index
    if duplicated.empty:
        return gdf

    is_duplicate = pd.MultiIndex.from_frame(gdf[on]).isin(duplicated)
    merged = gdf[is_duplicate].dissolve(by=on, aggfunc="first").reset_index()

    return pd.concat([gdf[~is_duplicate], merged], ignore_index=True).set_geometry("geometry")


def kind_label(row):
    """
    What sort of green space a feature is, in words: "Park", "Wood", "Nature reserve".

    Read from the first of `PARKS_TAGS`' keys the feature carries one of the listed values for, so a
    wood tagged both `natural=wood` and `landuse=forest` is a "Forest" (`landuse` comes first).
    """

    for key, values in PARKS_TAGS.items():
        value = row.get(key)
        if isinstance(value, str) and value in values:
            return value.replace("_", " ").capitalize()

    return "Green space"


# ---- Importing per-place downloads -------------------------------------------------------------


def _source_file(place_dir, name):
    """
    The file holding layer `name` in one source place folder, or None if there isn't one.
    """

    for suffix in SOURCE_SUFFIXES:
        path = Path(place_dir) / f"{name}{suffix}"
        if path.exists():
            return path

    return None


def _read(path):
    """
    Read a GeoParquet or GeoJSON file, by its extension.
    """

    return gpd.read_parquet(path) if path.suffix == ".parquet" else gpd.read_file(path)


def find_source_places(source_dir):
    """
    The place folders directly under `source_dir` that hold all four layers, sorted.
    """

    return sorted(
        place_dir
        for place_dir in Path(source_dir).iterdir()
        if place_dir.is_dir() and all(_source_file(place_dir, name) for name in SOURCE_LAYERS)
    )


def _place_name(place_dir):
    """
    A place's own name from its `place.json`, or its folder name if it has none.
    """

    meta = Path(place_dir) / "place.json"
    if meta.exists():
        return json.loads(meta.read_text()).get("place", place_dir.name)

    return place_dir.name


def _combine(frames, columns):
    """
    Concatenate per-place frames, keep only `columns` (those present), and union duplicates.
    """

    combined = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=frames[0].crs)
    kept = [column for column in columns if column in combined.columns]
    combined = combined[[*kept, "geometry"]]

    return merge_duplicate_features(remove_points(combined))


def _borough_name(place):
    """
    "Camden" from "Camden, London" — the borough, without the city every one of them is in.
    """

    return place.removesuffix(", London").removesuffix(", UK")


def build_snapshot(source_dir):
    """
    Read every place under `source_dir` and combine them into the four snapshot layers, as a dict.
    """

    places = find_source_places(source_dir)
    if not places:
        raise FileNotFoundError(
            f"No downloaded places under {source_dir} — expected one sub-folder per place, each holding "
            f"boundary, green_spaces, water and waterway files (.parquet or .geojson)."
        )

    layers = {name: [] for name in SOURCE_LAYERS}
    for place_dir in places:
        for name in SOURCE_LAYERS:
            layers[name].append(_read(_source_file(place_dir, name)))

    boroughs = gpd.GeoDataFrame(
        {"name": [_borough_name(_place_name(place_dir)) for place_dir in places]},
        geometry=[frame.geometry.union_all() for frame in layers["boundary"]],
        crs=layers["boundary"][0].crs,
    )

    return {
        "green_spaces": _combine(layers["green_spaces"], GREEN_COLUMNS),
        "water": _combine(layers["water"], WATER_COLUMNS),
        "waterway": _combine(layers["waterway"], WATER_COLUMNS),
        "boroughs": boroughs,
    }, places


def snapshot_path(name, london_dir=LONDON_DIR):
    """
    Where snapshot layer `name` is saved.
    """

    return Path(london_dir) / f"{name}.parquet"


def import_snapshot(source_dir, london_dir=LONDON_DIR):
    """
    Build the snapshot from `source_dir` and save it under `london_dir`, returning the layers.

    Writes `source.json` beside it, recording the folder it came from, the places read, the newest
    source file's time (how fresh the OSM data is) and when the import ran. The folder is recorded
    relative to the project, so the committed file doesn't carry the machine's home directory.
    """

    layers, places = build_snapshot(source_dir)
    london_dir = Path(london_dir)
    london_dir.mkdir(parents=True, exist_ok=True)
    for name, frame in layers.items():
        frame.to_parquet(snapshot_path(name, london_dir), compression="zstd")

    newest = max(
        _source_file(place_dir, name).stat().st_mtime for place_dir in places for name in SOURCE_LAYERS
    )
    source = {
        "source_dir": Path(os.path.relpath(Path(source_dir).resolve(), PROJECT_DIR)).as_posix(),
        "places": [place_dir.name for place_dir in places],
        "downloaded_up_to": datetime.fromtimestamp(newest, UTC).date().isoformat(),
        "imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "features": {name: len(frame) for name, frame in layers.items()},
    }
    (london_dir / "source.json").write_text(json.dumps(source, indent=2) + "\n")

    return layers


# ---- Reading the snapshot ----------------------------------------------------------------------


def load_layer(name, london_dir=LONDON_DIR):
    """
    One snapshot layer, raising FileNotFoundError with the command to run if it isn't there.
    """

    path = snapshot_path(name, london_dir)
    if not path.exists():
        raise FileNotFoundError(f"No {name} snapshot at {path} — run `uv run import-green-spaces` first.")

    return gpd.read_parquet(path)


def load_source(london_dir=LONDON_DIR):
    """
    The snapshot's provenance from `source.json`, or an empty dict if it has none.
    """

    path = Path(london_dir) / "source.json"

    return json.loads(path.read_text()) if path.exists() else {}


def load_parks(london_dir=LONDON_DIR, tags=None):
    """
    London's park-ish green spaces: public, areas only, narrowed to `tags` (default `PARKS_TAGS`).

    Each gets a `kind` ("Park", "Wood", ...) for the map's tooltips and a `park_id`, a stable
    integer that lets the interactive map's sidebar point at the shape a row is about.
    """

    green = load_layer("green_spaces", london_dir)
    parks = filter_to_tags(remove_private(remove_points(green)), tags or PARKS_TAGS).reset_index(drop=True)
    parks["kind"] = [kind_label(row) for row in parks.to_dict("records")]
    parks["park_id"] = range(len(parks))

    return parks


def load_water(london_dir=LONDON_DIR):
    """
    The water bodies and the waterways, as a pair of frames.
    """

    return load_layer("water", london_dir), load_layer("waterway", london_dir)


def load_boroughs(london_dir=LONDON_DIR):
    """
    The borough outlines, one named row each.
    """

    return load_layer("boroughs", london_dir)
