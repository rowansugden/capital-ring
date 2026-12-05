"""
The Capital Ring against London's parks: which ones each stage goes through, and the figures.

This is the analysis half of what was Urban_Green_Spaces' `scripts/capital_ring.py`, lifted out so
that the printable maps (`maps`) and the interactive one (`site`) are drawn from the same answer.
`load_walk` does the slow part once — the route, its fifteen stages, and the parks along each —
and everything else here turns that into tables.

A park is *crossed* when the route enters it and *passed* when it only comes within `buffer_m`;
see `routes.features_along_route` for why both are kept.
"""

from types import SimpleNamespace

import geopandas as gpd
import pandas as pd

from capital_ring.greens import load_boroughs, load_parks, load_water
from capital_ring.paths import LONDON_DIR, ROUTE_DIR
from capital_ring.routes import ROUTE_CRS, download_route, download_route_sections, features_along_route

ROUTE_NAME = "Capital Ring"

# How close a park has to come to the path to count as passed. A path along a park's railing is
# outside it by a metre or two of tracing error, which an exact intersection test would miss.
DEFAULT_BUFFER_M = 20


def london_outline(boroughs):
    """
    The borough boundaries dissolved into one Greater London outline.
    """

    return gpd.GeoSeries([boroughs.geometry.union_all()], crs=boroughs.crs)


def features_by_stage(stages, parks, buffer_m=DEFAULT_BUFFER_M):
    """
    The parks along each stage, keyed by stage number.

    Run per stage rather than sliced out of the whole-ring result, so each park's distance is
    measured from the start of *that* stage — the number a walker with the stage's map in hand
    wants. The slowest step of a build, so `load_walk` does it once for everything downstream.
    """

    return {
        stage.stage: features_along_route(stages.loc[[stage.Index]], parks, buffer_m=buffer_m)
        for stage in stages.itertuples()
    }


def load_walk(
    buffer_m=DEFAULT_BUFFER_M,
    refresh_route=False,
    bridge_gaps=True,
    route_name=ROUTE_NAME,
    london_dir=LONDON_DIR,
    route_dir=ROUTE_DIR,
):
    """
    Everything the maps are drawn from, as one namespace.

    - `route`: the full route as one line, lat/lon; `ring` is the same in metres (`ROUTE_CRS`).
    - `stages`: one row per signposted stage, in walking order, in metres.
    - `parks`: London's parks, lat/lon and whole; `parks_m` in metres, clipped to London's outline
      so green space stops where the data does rather than trailing raggedly past its edge.
    - `along`: the parks along the full route; `along_by_stage`: the same per stage.
    - `boroughs`, `outline`, `water`, `waterway`: the context drawn underneath, lat/lon.

    The route is fetched only if it isn't saved yet (or `refresh_route`); nothing else touches the
    network. `bridge_gaps` draws the closed stretch of Greenway at Abbey Mills along its own path,
    rather than leaving a break in the ring — see `routes.bridge_route_gap`.
    """

    route = download_route(route_name, raw_dir=route_dir, refresh=refresh_route, bridge_gaps=bridge_gaps)
    stages = download_route_sections(route_name, raw_dir=route_dir, refresh=refresh_route, bridge_gaps=bridge_gaps)
    parks = load_parks(london_dir)
    boroughs = load_boroughs(london_dir)
    outline = london_outline(boroughs)
    water, waterway = load_water(london_dir)

    # Reprojected once here rather than per stage: every clip and measurement wants metres, and
    # converting tens of thousands of features fifteen times over is the slow part.
    stages = stages.to_crs(ROUTE_CRS)
    parks_m = gpd.clip(parks.to_crs(ROUTE_CRS), outline.to_crs(ROUTE_CRS))

    return SimpleNamespace(
        name=route_name,
        buffer_m=buffer_m,
        london_dir=london_dir,
        route=route,
        ring=route.to_crs(ROUTE_CRS),
        stages=stages,
        parks=parks,
        parks_m=parks_m,
        along=features_along_route(route, parks, buffer_m=buffer_m),
        along_by_stage=features_by_stage(stages, parks_m, buffer_m),
        boroughs=boroughs,
        outline=outline,
        water=water,
        waterway=waterway,
    )


def km_in_parks(line, along):
    """
    How much of `line` (metres CRS) lies inside any of the parks it crosses, in km.

    Measured against the *union* of the crossed parks, not by adding up each park's
    `metres_on_route`: OSM maps a wood or a meadow inside a park as a green space of its own, so a
    stretch through Sidmouth Wood is also a stretch through Richmond Park, and adding the two counted
    it twice. Summed, stage 12 came out at 100% in parks and the full route at 58%; measured
    against the union they are 60% and 44%.
    """

    crossed = along[along["crosses"]]
    if crossed.empty:
        return 0.0

    return line.intersection(crossed.geometry.union_all()).length / 1000


def park_table(along, include_unnamed=False):
    """
    The reportable columns of `features_along_route`'s output, one row per park.

    Unnamed features are dropped by default: a third of what the route touches is an untagged scrap
    of grass or a garden nobody named, which is noise in a list meant to be read.
    """

    table = along if include_unnamed else along[along["name"].notna()]
    table = table.assign(km=table["entry_m"] / 1000, area_ha=table["area_sqm"] / 10_000)

    return table[["km", "name", "crosses", "metres_on_route", "area_ha"]].reset_index(drop=True)


def ring_summary(route, along):
    """
    The full route's headline figures, as a dict: length, parks crossed, and how much is in one.
    """

    line = route.to_crs(ROUTE_CRS).geometry.iloc[0]
    length_km = line.length / 1000
    inside_km = km_in_parks(line, along.to_crs(ROUTE_CRS))
    bridged_m = route["bridged_m"].iloc[0] if "bridged_m" in route else None

    return {
        "name": route["name"].iloc[0],
        "osm_id": int(route["osm_id"].iloc[0]),
        "km": length_km,
        "parks_crossed": int(along["crosses"].sum()),
        "parks_passed": int((~along["crosses"]).sum()),
        "km_in_parks": inside_km,
        "percent_in_parks": 100 * inside_km / length_km,
        "bridged_m": float(bridged_m) if bridged_m is not None and pd.notna(bridged_m) else 0.0,
        "gap_m": route["gap_m"].iloc[0],
        "roundtrip": route["roundtrip"].iloc[0],
        "parts": int(route["parts"].iloc[0]),
    }


def stage_tables(stages, along_by_stage):
    """
    Two frames: one row per stage, and one row per named park on a stage.
    """

    rows, tables = [], []
    for stage in stages.itertuples():
        along = along_by_stage[stage.stage]
        crossed = along[along["crosses"]]
        length_km = stage.geometry.length / 1000
        inside_km = km_in_parks(stage.geometry, along)
        rows.append(
            {
                "stage": stage.stage,
                "from_place": stage.from_place,
                "to_place": stage.to_place,
                "km": length_km,
                "parks_crossed": len(crossed[crossed["name"].notna()]),
                "km_in_parks": inside_km,
                "percent_in_parks": 100 * inside_km / length_km,
            }
        )
        tables.append(park_table(along).assign(stage=stage.stage))

    by_stage = pd.concat(tables, ignore_index=True)
    columns = ["stage", *(column for column in by_stage.columns if column != "stage")]

    return pd.DataFrame(rows), by_stage[columns]


def print_report(summary, table, buffer_m):
    """
    Print the full route's summary and its ordered park list.
    """

    print(f"\n{summary['name']} — {summary['km']:.1f} km, {summary['parts']} continuous part(s)")
    gap_m = summary["gap_m"]
    if summary["bridged_m"]:
        print(f"a gap in the OSM relation was bridged with {summary['bridged_m']:,.0f} m routed along OSM's paths")
    elif summary["roundtrip"] == "yes" and gap_m is not None and gap_m > 1:
        print(f"the loop does not close: {gap_m:,.0f} m of it is missing from the OSM relation")
    print(f"{summary['parks_crossed']} green spaces crossed, {summary['parks_passed']} more within {buffer_m} m")
    print(f"{summary['km_in_parks']:.1f} km of the walk ({summary['percent_in_parks']:.0f}%) is inside one\n")
    print(f"{'km':>6}  {'':<3} {'in park':>8}  {'area':>9}  name")
    for row in table.itertuples():
        marker = "**" if row.crosses else " ·"
        metres = f"{row.metres_on_route:.0f} m" if row.crosses else "—"
        print(f"{row.km:6.1f}  {marker:<3} {metres:>8}  {row.area_ha:6.1f} ha  {row.name}")
    print("\n** crossed    · passed within the buffer")


def print_stage_summary(summary):
    """
    Print the per-stage table: length, parks crossed, and the share of the stage inside one.
    """

    print(f"\n{'':>3}  {'km':>5}  {'parks':>5}  {'in parks':>10}  from -> to")
    for row in summary.itertuples(index=False):
        share = f"{row.km_in_parks:.1f} km {row.percent_in_parks:.0f}%"
        print(f"{row.stage:3d}  {row.km:5.1f}  {row.parks_crossed:5d}  {share:>10}  {row.from_place} to {row.to_place}")
