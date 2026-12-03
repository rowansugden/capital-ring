"""
Building the interactive map: a static site of one page, its script, and the data it draws.

The page needs no server-side code. Everything a visitor can do — step between stages, zoom out to
the whole ring, hover a park, click a row of the sidebar — is answered from files written here
once, so the built `site/` folder can be opened from any static host as well as from `serve-site`.

The data is split by what changes with the selected stage and what doesn't. Geometry is sent once
and never refetched: London's named parks, its water and outline, the ring, its stages and their ends. What
a stage *selects* is carried as properties on that geometry — each park lists the stages it is
crossed on and the stages it is only passed on — so moving between stages is a filter change in
the browser, not a download. The figures and lists for the sidebar go in `guide.json`, along with
the colours, which come from `maps` so the two kinds of map cannot drift apart.
"""

import json
import shutil
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from matplotlib.colors import to_hex
from shapely.geometry import Point

from capital_ring.greens import load_source
from capital_ring.icon import write_icons
from capital_ring.maps import (
    BASEMAP_FADE,
    GREEN_BACKDROP,
    GREEN_ON_ROUTE,
    OUTLINE_COLOR,
    STAGE_RING_ALPHA,
    WATER_COLOR,
    stage_slug,
)
from capital_ring.paths import OUTPUT_DIR, PHOTO_DIR, SITE_DIR
from capital_ring.photos import load_manifest, place_photos
from capital_ring.routes import ROUTE_CRS
from capital_ring.style import ROUTE_COLOR
from capital_ring.walk import ring_summary, stage_tables

# Simplification tolerances, in metres, applied before sending. A metre is below anything visible
# at the closest zoom the map allows, and takes the parks from 25 MB to 19 MB before rounding;
# London's outline is context and can be coarser.
PARK_SIMPLIFY_M = 1
WATER_SIMPLIFY_M = 1
OUTLINE_SIMPLIFY_M = 10

# Six decimal places of a degree is about 10 cm on the ground. GeoJSON written at full float
# precision spends seventeen digits on each coordinate, which is most of the file.
COORD_DECIMALS = 6

DATA_FILES = ("ring", "stages", "ends", "parks", "labels", "water", "waterway", "outline")


# ---- Geometry out --------------------------------------------------------------------------------


def _round_coords(geometries, decimals=COORD_DECIMALS):
    """
    The geometries with every coordinate rounded to `decimals` places.
    """

    return shapely.transform(np.asarray(geometries), lambda coords: np.round(coords, decimals))


def to_web(gdf, simplify_m=0):
    """
    `gdf` (any CRS) simplified by `simplify_m` metres, in lat/lon, with coordinates rounded.
    """

    if gdf.empty:
        return gdf.to_crs("EPSG:4326")

    out = gdf.to_crs(ROUTE_CRS)
    if simplify_m:
        out = out.set_geometry(out.simplify(simplify_m, preserve_topology=True))
    out = out[~out.geometry.is_empty].to_crs("EPSG:4326")

    return out.set_geometry(_round_coords(out.geometry.values), crs="EPSG:4326")


def write_geojson(gdf, path):
    """
    Write `gdf` as compact GeoJSON: no ids, no null properties, no spaces. Returns the bytes written.
    """

    collection = gdf.to_geo_dict(drop_id=True, na="drop")
    text = json.dumps(collection, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    path.write_text(text, encoding="utf-8")

    return len(text.encode("utf-8"))


def _bounds(geometry):
    """
    A geometry's [west, south, east, north] in lat/lon, rounded, from a `ROUTE_CRS` geometry.
    """

    west, south, east, north = gpd.GeoSeries([geometry], crs=ROUTE_CRS).to_crs("EPSG:4326").total_bounds

    return [round(float(value), 5) for value in (west, south, east, north)]


# ---- Which parks each stage touches --------------------------------------------------------------


def stage_lists(along_by_stage):
    """
    Each park's stages as two ",N,M," strings: the stages that cross it, and those that only pass it.

    Strings rather than arrays, because a substring test (`["in", ",3,", ["get", "crossed"]]`) is a
    filter MapLibre evaluates on any GeoJSON source, where support for array-valued properties has
    varied between versions. The leading and trailing commas stop ",1," matching stage 11.
    """

    crossed, passed = {}, {}
    for stage, along in along_by_stage.items():
        for park_id, crosses in zip(along["park_id"], along["crosses"], strict=True):
            (crossed if crosses else passed).setdefault(int(park_id), []).append(stage)

    def joined(stages):
        """
        ",1,4," from [1, 4] — or "" for no stages.
        """

        return "," + ",".join(str(stage) for stage in sorted(set(stages))) + "," if stages else ""

    return (
        {park_id: joined(stages) for park_id, stages in crossed.items()},
        {park_id: joined(stages) for park_id, stages in passed.items()},
    )


def park_entries(along, parks_m, km_offset=0.0):
    """
    The named parks on one stretch of the walk, as sidebar rows, in walking order.

    A name is listed once per *shape*, the rule the printable maps label by: a second feature with
    the same name that overlaps one already listed is folded into it (Wimbledon Common is mapped
    twice, as two near-identical relations), while two separate places sharing a name both stay
    (the Greenway is two stretches). A folded row keeps the earlier meeting, the bigger area and
    the longer stretch inside, and remembers every `park_id`, so hovering it lights up both shapes.

    `km_offset` is added to give a distance along the whole ring as well as along the stage.
    """

    shapes = parks_m.set_index("park_id").geometry
    entries = []
    for row in along[along["name"].notna()].sort_values("entry_m").itertuples():
        geometry = shapes.get(row.park_id, row.geometry)
        match = next(
            (entry for entry in entries if entry["name"] == row.name and entry["_shape"].intersects(geometry)),
            None,
        )
        if match is not None:
            match["park_ids"].append(int(row.park_id))
            match["crosses"] = match["crosses"] or bool(row.crosses)
            match["metres_in"] = max(match["metres_in"], round(float(row.metres_on_route)))
            match["area_sqm"] = max(match["area_sqm"], round(float(row.area_sqm)))
            match["_shape"] = match["_shape"].union(geometry)
            continue
        entries.append(
            {
                "name": row.name,
                "kind": row.kind,
                "km": round(float(row.entry_m) / 1000, 2),
                "ring_km": round(km_offset + float(row.entry_m) / 1000, 2),
                "crosses": bool(row.crosses),
                "metres_in": round(float(row.metres_on_route)),
                "area_sqm": round(float(row.area_sqm)),
                "park_ids": [int(row.park_id)],
                "_shape": geometry,
            }
        )

    for entry in entries:
        entry["bounds"] = _bounds(entry.pop("_shape"))

    return entries


def ring_entries(stage_entries):
    """
    The whole ring's park list: every stage's, in order, with a park met on two stages listed once.
    """

    seen, entries = set(), []
    for stage, rows in stage_entries.items():
        for row in rows:
            key = (row["name"], tuple(sorted(row["park_ids"])))
            if key in seen:
                continue
            seen.add(key)
            entries.append({**row, "stage": stage})

    return entries


# ---- The layers ----------------------------------------------------------------------------------


def parks_layer(walk, crossed, passed):
    """
    London's named parks, clipped to its outline, with the properties the map styles and filters on.

    Unnamed ones are left off: 86% of the parks, mostly scraps of grass, and five-sixths of the
    file, which made the map sluggish to pan and hover. They still count in the figures, which
    come from the full set in `walk`.
    """

    named = walk.parks_m["name"].notna() & walk.parks_m["name"].ne("")
    parks = walk.parks_m.loc[named, ["park_id", "name", "kind", "geometry"]].copy()
    parks["area_sqm"] = parks.geometry.area.round(0)
    parks["crossed"] = parks["park_id"].map(crossed).fillna("")
    parks["passed"] = parks["park_id"].map(passed).fillna("")

    return to_web(parks, PARK_SIMPLIFY_M)


def labels_layer(walk, stage_entries, crossed, passed):
    """
    One point per named park on the walk, where its name goes.

    Placed here rather than left to MapLibre, which labels each part of a multipolygon separately
    and so writes a park mapped in pieces several times over. The point is the representative point
    of the park's largest piece: inside it, and on the bit a walker would recognise.
    """

    shapes = walk.parks_m.set_index("park_id").geometry
    rows, seen = [], set()
    for entries in stage_entries.values():
        for entry in entries:
            key = tuple(sorted(entry["park_ids"]))
            if key in seen:
                continue
            seen.add(key)
            pieces = [shapes[park_id] for park_id in key if park_id in shapes.index]
            if not pieces:
                continue
            biggest = max(
                (part for piece in pieces for part in getattr(piece, "geoms", [piece])),
                key=lambda part: part.area,
            )
            rows.append(
                {
                    "name": entry["name"],
                    "park_id": key[0],
                    "area_sqm": round(sum(piece.area for piece in pieces)),
                    "crossed": "".join(sorted({crossed.get(park_id, "") for park_id in key})),
                    "passed": "".join(sorted({passed.get(park_id, "") for park_id in key})),
                    "geometry": biggest.representative_point(),
                }
            )

    return to_web(gpd.GeoDataFrame(rows, geometry="geometry", crs=ROUTE_CRS))


def ends_layer(stages):
    """
    Every stage's start and finish as named points, two per stage.

    Two per stage rather than one per meeting point, because the names don't always agree where
    stages meet — a section's `to` and the next one's `from` are separately tagged.
    """

    rows = []
    for stage in stages.itertuples():
        coords = stage.geometry.coords
        rows.append({"stage": stage.stage, "role": "start", "name": stage.from_place, "geometry": Point(coords[0])})
        rows.append({"stage": stage.stage, "role": "end", "name": stage.to_place, "geometry": Point(coords[-1])})

    return to_web(gpd.GeoDataFrame(rows, geometry="geometry", crs=ROUTE_CRS))


def stages_layer(stages, summary):
    """
    The stages as lines, carrying the figures shown when one is hovered.
    """

    layer = stages[["stage", "from_place", "to_place", "geometry"]].merge(
        summary[["stage", "km", "percent_in_parks"]].round(2), on="stage"
    )

    return to_web(gpd.GeoDataFrame(layer, geometry="geometry", crs=stages.crs))


def outline_layer(walk):
    """
    Greater London's outline as a line: the edge of the area the park data covers.
    """

    outline = walk.outline.to_crs(ROUTE_CRS)

    return to_web(gpd.GeoDataFrame(geometry=outline.boundary, crs=ROUTE_CRS), OUTLINE_SIMPLIFY_M)


def clipped_water(walk):
    """
    Water and waterways cut to London's outline, so a river stops where the parks do.
    """

    outline = walk.outline.to_crs(ROUTE_CRS)
    water = gpd.clip(walk.water.to_crs(ROUTE_CRS), outline)
    waterway = gpd.clip(walk.waterway.to_crs(ROUTE_CRS), outline)
    waterway = waterway[waterway.geom_type.isin(["LineString", "MultiLineString"])]

    return (
        to_web(water[["name", "geometry"]], WATER_SIMPLIFY_M),
        to_web(waterway[["name", "geometry"]], WATER_SIMPLIFY_M),
    )


# ---- The guide -----------------------------------------------------------------------------------


def _png_link(path, maps_dir):
    """
    The site-relative link to a printable map, or None if it hasn't been rendered.
    """

    if not path.exists():
        return None

    return f"maps/{path.relative_to(maps_dir).as_posix()}"


def build_guide(walk, summary, stage_entries, maps_dir):
    """
    Everything the sidebar shows that isn't geometry: the figures, the park lists, and the colours.

    The ring's share in parks is summed from the stages rather than measured on the whole ring in
    one go, so the headline and the fifteen stage figures beneath it always add up.
    """

    ring = ring_summary(walk.route, walk.along)
    figures = summary.set_index("stage")
    offsets = figures["km"].cumsum().shift(fill_value=0)
    stages = []
    for stage in walk.stages.itertuples():
        row = figures.loc[stage.stage]
        stages.append(
            {
                "stage": int(stage.stage),
                "from_place": stage.from_place,
                "to_place": stage.to_place,
                "km": round(float(row["km"]), 2),
                "km_in_parks": round(float(row["km_in_parks"]), 2),
                "percent_in_parks": round(float(row["percent_in_parks"]), 1),
                "parks_crossed": int(row["parks_crossed"]),
                "start_km": round(float(offsets.loc[stage.stage]), 2),
                "bounds": _bounds(stage.geometry),
                "map": _png_link(maps_dir / "stages" / f"{stage_slug(stage)}.png", maps_dir),
            }
        )

    all_parks = ring_entries(stage_entries)
    km_in_parks = sum(stage["km_in_parks"] for stage in stages)
    source = load_source(walk.london_dir)

    return {
        "route": {
            "name": ring["name"],
            "osm_id": ring["osm_id"],
            "km": round(ring["km"], 2),
            "stage_count": len(stages),
            "km_in_parks": round(km_in_parks, 2),
            "percent_in_parks": round(100 * km_in_parks / sum(stage["km"] for stage in stages), 1),
            "parks_crossed": sum(1 for entry in all_parks if entry["crosses"]),
            "parks_passed": sum(1 for entry in all_parks if not entry["crosses"]),
            "bridged_m": round(ring["bridged_m"]),
            "buffer_m": walk.buffer_m,
            "bounds": _bounds(walk.ring.geometry.iloc[0]),
            "map": _png_link(maps_dir / "capital_ring.png", maps_dir),
        },
        "stages": stages,
        "parks": {str(stage): entries for stage, entries in stage_entries.items()},
        "ring_parks": all_parks,
        "colors": {
            "route": to_hex(ROUTE_COLOR),
            "ring_alpha": STAGE_RING_ALPHA,
            "backdrop": GREEN_BACKDROP,
            "on_route": GREEN_ON_ROUTE,
            "water": WATER_COLOR,
            "outline": OUTLINE_COLOR,
            "basemap_fade": BASEMAP_FADE,
        },
        "data": {
            "downloaded_up_to": source.get("downloaded_up_to"),
            "imported_at": source.get("imported_at"),
            "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        },
    }


# ---- Putting it together -------------------------------------------------------------------------


def copy_static(site_dir):
    """
    Copy the pages, their stylesheets and scripts, and the home-screen manifest into `site_dir`.
    """

    web = resources.files("capital_ring") / "web"
    pages = ("index.html", "app.css", "app.js", "photos.html", "photos.css", "photos.js", "manifest.webmanifest")
    for name in pages:
        (site_dir / name).write_bytes((web / name).read_bytes())


def copy_printable_maps(maps_dir, site_dir):
    """
    Copy the rendered PNGs into `site_dir/maps/`, so each stage can link to its printable page.
    """

    target = site_dir / "maps"
    if target.exists():
        shutil.rmtree(target)
    copied = 0
    for path in [maps_dir / "capital_ring.png", *sorted((maps_dir / "stages").glob("stage_*.png"))]:
        if path.exists():
            destination = target / path.relative_to(maps_dir)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            copied += 1

    return copied


def copy_photos(walk, photo_dir, site_dir):
    """
    Copy the imported photos into `site_dir/photos/`, returning them placed on the ring for `photos.json`.

    The latitude and longitude stay behind: the page needs the stage, the distance and the park.
    """

    target = site_dir / "photos"
    if target.exists():
        shutil.rmtree(target)
    entries = load_manifest(photo_dir)
    if entries:
        target.mkdir(parents=True)
    for entry in entries:
        for name in (entry["file"], entry["thumb"]):
            shutil.copy2(Path(photo_dir) / name, target / name)

    return [
        {key: value for key, value in entry.items() if key not in ("lat", "lon")}
        for entry in place_photos(entries, walk)
    ]


def build_site(walk, site_dir=SITE_DIR, maps_dir=OUTPUT_DIR, photo_dir=PHOTO_DIR):
    """
    Write the whole site into `site_dir`, returning {file name: bytes} for the data files.

    `maps_dir` is where `render-maps` writes; whatever PNGs are there are copied in and linked from
    the sidebar, and a stage without one simply gets no link. `photo_dir` is where `import-photos`
    writes; with no photos there, the photos page says so and the sidebar shows none.
    """

    site_dir = Path(site_dir)
    data_dir = site_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    summary, _ = stage_tables(walk.stages, walk.along_by_stage)
    offsets = dict(zip(summary["stage"], summary["km"].cumsum().shift(fill_value=0), strict=True))
    stage_entries = {
        stage: park_entries(along, walk.parks_m, km_offset=offsets[stage])
        for stage, along in walk.along_by_stage.items()
    }
    crossed, passed = stage_lists(walk.along_by_stage)
    water, waterway = clipped_water(walk)

    layers = {
        "ring": to_web(walk.ring[["name", "geometry"]]),
        "stages": stages_layer(walk.stages, summary),
        "ends": ends_layer(walk.stages),
        "parks": parks_layer(walk, crossed, passed),
        "labels": labels_layer(walk, stage_entries, crossed, passed),
        "water": water,
        "waterway": waterway,
        "outline": outline_layer(walk),
    }
    sizes = {f"{name}.geojson": write_geojson(layer, data_dir / f"{name}.geojson") for name, layer in layers.items()}

    copy_static(site_dir)
    write_icons(site_dir)
    copy_printable_maps(Path(maps_dir), site_dir)
    guide = build_guide(walk, summary, stage_entries, Path(maps_dir))
    text = json.dumps(guide, separators=(",", ":"), ensure_ascii=False)
    (data_dir / "guide.json").write_text(text, encoding="utf-8")
    sizes["guide.json"] = len(text.encode("utf-8"))

    photos = copy_photos(walk, Path(photo_dir), site_dir)
    text = json.dumps(photos, separators=(",", ":"), ensure_ascii=False)
    (data_dir / "photos.json").write_text(text, encoding="utf-8")
    sizes["photos.json"] = len(text.encode("utf-8"))

    return sizes

