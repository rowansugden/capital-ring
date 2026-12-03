"""
Fetching named OSM walking routes, and finding which features they pass through.

A route is a different shape of thing from a place: it has no boundary to geocode, and the
Capital Ring crosses fifteen London boroughs. Routes are therefore fetched by name from the OSM
relation that defines them, saved under `data/raw/routes/`, and joined afterwards against green
spaces held for the whole of London (see `greens.load_parks`).

Moved here from Urban_Green_Spaces, where it was first written, with the logic unchanged. The
join itself — `features_along_route` — is the part worth reusing: "which of these features does
this line touch, and in what order" is the same question for the London LOOP or the Thames Path.
"""

import geopandas as gpd
import osmnx as ox
from shapely import reverse
from shapely.geometry import LineString, Point, box
from shapely.ops import linemerge, nearest_points

from capital_ring.overpass import fetch_network, overpass_query
from capital_ring.paths import ROUTE_DIR, slugify

# The British National Grid. Route work is all distances and lengths, which need a metric CRS;
# the downloaded data is in lat/lon degrees, useless for measuring.
ROUTE_CRS = "EPSG:27700"

# Below this, a route's two ends are the same point and the ring is closed; the slack is for
# floating-point noise in the projection, not for real gaps.
GAP_TOLERANCE_M = 1

# A long-distance path is usually split into signposted sections, each its own relation, held
# together by a parent `type=superroute` — the Capital Ring's parent has fifteen members and no
# ways of its own. A shorter route is a single flat `type=route` holding ways directly. This
# asks for both shapes at once: the parent's own member ways, unioned with the member ways of
# any child relations. `out geom` returns each way's coordinates inline, so no separate node
# recursion is needed.
_ROUTE_QUERY = """[out:json][timeout:{timeout}];
rel["name"="{name}"]["type"~"^(route|superroute)$"]->.parent;
.parent out tags;
rel(r.parent)->.sections;
(way(r.parent); way(r.sections););
out geom;
"""


# Fetching the *sections* separately, rather than reusing `_ROUTE_QUERY`: drawing a stage needs
# to know which way belongs to which section, and in what order the sections come, so the
# relations are asked for with `out body` (their member lists) rather than `out tags`. The
# parent's member order is the walk's order — nothing else in the data says which section
# follows which.
_SECTIONS_QUERY = """[out:json][timeout:{timeout}];
rel["name"="{name}"]["type"~"^(route|superroute)$"]->.parent;
.parent out body;
rel(r.parent)->.sections;
.sections out body;
way(r.sections);
out geom;
"""


def _escape_overpass_value(value):
    """
    Escape a string for use inside a double-quoted Overpass QL tag value.
    """

    return value.replace("\\", "\\\\").replace('"', '\\"')


def _route_line(elements):
    """
    Stitch the member ways of an Overpass route response into one line.

    `linemerge` joins ways that share endpoints regardless of the order they arrive in, which
    matters because relation members are not reliably ordered. A well-mapped route collapses
    to a single LineString (the Capital Ring's 1,739 ways become one 125.4 km line, matching
    its own `distance=125 km` tag); gaps in the mapping leave a MultiLineString instead.
    """

    lines = []
    seen = set()
    for element in elements:
        if element["type"] != "way" or element["id"] in seen:
            continue
        seen.add(element["id"])
        points = element.get("geometry") or []
        if len(points) > 1:
            lines.append(LineString([(point["lon"], point["lat"]) for point in points]))

    if not lines:
        raise ValueError("Route relation has no member ways with geometry")

    return linemerge(lines)


def _parent_relation(name, relations):
    """
    Pick the relation a route response is really about.

    Chosen by name rather than by position, since a response may carry a route's sections as
    well as the route itself and Overpass makes no promises about their order — matching on
    position quietly labels the whole Capital Ring "Capital Ring (Section 01)". A superroute
    wins over a plain route where both are named the same, being the one that holds the others.
    """

    named = [relation for relation in relations if relation.get("tags", {}).get("name") == name] or relations
    superroutes = [relation for relation in named if relation.get("tags", {}).get("type") == "superroute"]

    return (superroutes or named)[0]


def endpoint_gap_metres(line):
    """
    How far apart a merged route's two loose ends are, or None if it merged into pieces.

    For a `roundtrip=yes` route this is the number that matters, and `parts` alone is
    misleading: a ring broken anywhere is still *one* unbroken line — it simply starts and
    ends at the break — so `linemerge` reports a single continuous part either way. The
    Capital Ring is 1 part with a 1,235 m gap, which is a stretch of the Greenway at Abbey
    Mills that is closed to the public (`access=no`) and deliberately left out of the relation.
    """

    if hasattr(line, "geoms"):
        return None

    ends = gpd.GeoSeries([Point(line.coords[0]), Point(line.coords[-1])], crs="EPSG:4326").to_crs(ROUTE_CRS)

    return ends.iloc[0].distance(ends.iloc[1])


def route_from_elements(name, elements):
    """
    Build a one-row GeoDataFrame for a route out of an Overpass response's elements.

    Split out from `fetch_route` so the parsing can be tested without a network call.
    `parts` counts the pieces the merge left, and `gap_m` how far apart the ends of a
    single-part route are — read together with `roundtrip`, those say whether distances along
    the route are meaningful end to end. See `endpoint_gap_metres` for why both are needed.
    """

    relations = [element for element in elements if element["type"] == "relation"]
    if not relations:
        raise ValueError(f"No OSM route or superroute relation is named {name!r}")

    parent = _parent_relation(name, relations)
    tags = parent.get("tags", {})
    line = _route_line(elements)

    return gpd.GeoDataFrame(
        {
            "name": [tags.get("name", name)],
            "osm_id": [parent["id"]],
            "route_type": [tags.get("type")],
            "osm_distance": [tags.get("distance")],
            "roundtrip": [tags.get("roundtrip")],
            "parts": [len(line.geoms) if hasattr(line, "geoms") else 1],
            "gap_m": [endpoint_gap_metres(line)],
        },
        geometry=[line],
        crs="EPSG:4326",
    )


def fetch_route(name, timeout=180):
    """
    Fetch the OSM relation named `name` as a single merged line.

    One Overpass query. Raises ValueError if nothing is named that, which is the usual
    failure — OSM names are exact, and the signposted name is not always the mapped one.
    """

    query = _ROUTE_QUERY.format(name=_escape_overpass_value(name), timeout=timeout)
    response = overpass_query(query, description=f"Overpass query for route {name!r}", timeout=timeout + 60)

    return route_from_elements(name, response["elements"])


def _network_path(start, end, padding_m=500, network_type="all"):
    """
    A line along OSM's own paths from `start` to `end`, both lat/lon Points.

    The graph is fetched for the two points' bounding box grown by `padding_m`, which has to be
    generous enough to contain the detour: a gap of a few hundred metres can be bridged by a
    path that loops well outside the straight line between its ends.

    `network_type="all"` is deliberate, and is what makes bridging a *closed* path possible —
    osmnx's "walk" filter drops `access=no` ways, which is precisely what a route relation
    leaves out and a map of the route wants back.
    """

    around = gpd.GeoSeries([box(*gpd.GeoSeries([start, end], crs="EPSG:4326").total_bounds)], crs="EPSG:4326")
    bbox = tuple(around.to_crs(ROUTE_CRS).buffer(padding_m).to_crs("EPSG:4326").total_bounds)

    graph = fetch_network(bbox, network_type=network_type)
    path = ox.routing.shortest_path(
        graph,
        ox.distance.nearest_nodes(graph, start.x, start.y),
        ox.distance.nearest_nodes(graph, end.x, end.y),
        weight="length",
    )
    if path is None:
        raise ValueError(f"No route through OSM's {network_type!r} network between {start.wkt} and {end.wkt}")

    return LineString([(graph.nodes[node]["x"], graph.nodes[node]["y"]) for node in path])


def bridge_route_gap(route, padding_m=500, network_type="all"):
    """
    Close a broken route by routing along OSM's own paths between its two loose ends.

    A route relation may deliberately leave out a stretch that is shut: the Capital Ring skips
    1,235 m of the Greenway at Abbey Mills, a permissive Thames Water path tagged `access=no`
    while sewer works are on. That is correct as a description of where you may currently walk,
    and wrong as a picture of the ring, which is what a map of it wants.

    So the gap is filled from the network graph rather than with a straight line: the result
    follows the real path. For the Capital Ring it adds 1,279 m, every metre of it along ways
    named "Greenway". `network_type="all"` is what makes this possible — osmnx's "walk" filter
    would drop the closed section, which is precisely the part needed.

    The added length is recorded in `bridged_m`, so a bridged route never passes itself off as
    what the relation says. Returns the route unchanged if it has no gap. Raises ValueError for
    a route in several pieces, which has no single pair of ends to join — see
    `bridge_route_parts` for that case.
    """

    if route["parts"].iloc[0] > 1:
        raise ValueError("Route merged into several pieces; there is no single gap to bridge")

    line = route.geometry.iloc[0]
    gap = endpoint_gap_metres(line)
    if gap is None or gap <= GAP_TOLERANCE_M:
        return route

    bridge = _network_path(Point(line.coords[0]), Point(line.coords[-1]), padding_m, network_type)
    bridged = route.copy()
    bridged["geometry"] = [linemerge([line, bridge])]
    bridged["bridged_m"] = [gpd.GeoSeries([bridge], crs="EPSG:4326").to_crs(ROUTE_CRS).length.iloc[0]]
    bridged["gap_m"] = [endpoint_gap_metres(bridged.geometry.iloc[0])]

    return bridged


def bridge_line_parts(line, padding_m=500, network_type="all"):
    """
    Join the pieces of a broken line by routing along OSM's paths between them.

    Where `bridge_route_gap` closes the two loose ends of a ring, this closes the breaks
    *within* a line — which is the shape a single section of a long-distance path takes when
    part of it is left out of the relation. The Capital Ring's section 14 is the case: it
    merges into two pieces either side of the closed stretch of Greenway at Abbey Mills, and
    its two loose ends are the start and end of the walk, which must not be joined to each
    other.

    Pieces are joined nearest pair first, so the 1,200 m break is bridged rather than the 6 km
    from one end of the section to the other. Returns `(line, bridged_metres)`, unchanged and
    0 if there was nothing to join.
    """

    if not hasattr(line, "geoms"):
        return line, 0.0

    parts = list(line.geoms)
    bridged_m = 0.0
    while len(parts) > 1:
        first, second, start, end = _closest_ends(parts)
        bridge = _network_path(start, end, padding_m, network_type)
        bridged_m += gpd.GeoSeries([bridge], crs="EPSG:4326").to_crs(ROUTE_CRS).length.iloc[0]
        merged = linemerge([parts[first], parts[second], bridge])
        rest = [part for index, part in enumerate(parts) if index not in (first, second)]
        joined = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
        if len(joined) > 1:
            # The bridge did not actually meet the pieces it was routed between, so looping
            # again would bridge the same pair forever. In practice this does not happen —
            # osmnx's nearest node to a route's endpoint is that endpoint, since the route's
            # own ways are in the graph — but a silent infinite loop is not worth the risk.
            raise ValueError("Bridging left the line in pieces; its ends are not on OSM's network")
        parts = joined + rest

    return parts[0], bridged_m


def _closest_ends(parts):
    """
    The two pieces of a broken line whose ends come nearest, as `(index, index, Point, Point)`.
    """

    ends = [(Point(part.coords[0]), Point(part.coords[-1])) for part in parts]
    best = None
    for first in range(len(parts)):
        for second in range(first + 1, len(parts)):
            for start in ends[first]:
                for end in ends[second]:
                    distance = start.distance(end)
                    if best is None or distance < best[0]:
                        best = (distance, first, second, start, end)

    _, first, second, start, end = best

    return first, second, start, end


def _orient_sections(lines):
    """
    Turn each section to point the way it is walked, so they run end to end.

    A relation's members carry no direction the merge preserves, so `linemerge` returns each
    section pointing whichever way its first way happened to run — half of them backwards.
    That matters for more than tidiness: a section's `from`/`to` tags name its two ends, and
    distance along an unoriented section is measured from the wrong one.

    The order is taken as given (the parent relation's member order); only the direction is
    decided here, by joining each section to the previous one's tail. The first section is
    turned so that the end it shares with the second comes last.

    A section that merged into pieces has no single pair of ends, so it is left as it is and
    the sections after it are oriented against whatever the previous *whole* section ended on.
    Bridge the gaps first (`bridge_line_parts`) and that case does not arise.
    """

    oriented = list(lines)
    if len(oriented) > 1 and not hasattr(oriented[0], "geoms") and not hasattr(oriented[1], "geoms"):
        head, following = oriented[0], oriented[1]
        joins = (Point(following.coords[0]), Point(following.coords[-1]))
        nearest = [min(Point(end).distance(join) for join in joins) for end in (head.coords[0], head.coords[-1])]
        if nearest[0] < nearest[1]:
            oriented[0] = reverse(head)

    tail = None
    for index, line in enumerate(oriented):
        if hasattr(line, "geoms"):
            continue
        if tail is not None and tail.distance(Point(line.coords[-1])) < tail.distance(Point(line.coords[0])):
            line = reverse(line)
            oriented[index] = line
        tail = Point(line.coords[-1])

    return oriented


def route_sections_from_elements(name, elements):
    """
    Build a GeoDataFrame of a superroute's sections out of an Overpass response's elements.

    One row per section, in the order the parent relation lists them — which is the order the
    route is walked, and the only thing in the data that says so. `stage` numbers them from 1.
    `from_place`/`to_place` come from the sections' own `from`/`to` tags (OSM's `from` is
    renamed because it is a Python keyword, and so unusable in `itertuples`).

    Non-way members are ignored: a section may hold a node for the station it starts at, and
    the Capital Ring's section 14 holds a nested relation for the signed diversion around the
    closed Greenway — neither belongs in the line of the walk itself.

    Split out from `fetch_route_sections` so the parsing can be tested without a network call.
    Raises ValueError for a route with no section relations, which has no stages to draw.
    """

    relations = [element for element in elements if element["type"] == "relation"]
    if not relations:
        raise ValueError(f"No OSM route or superroute relation is named {name!r}")

    parent = _parent_relation(name, relations)
    by_id = {relation["id"]: relation for relation in relations}
    ways = {element["id"]: element for element in elements if element["type"] == "way"}

    sections = [
        by_id[member["ref"]]
        for member in parent.get("members", [])
        if member["type"] == "relation" and member["ref"] in by_id
    ]
    if not sections:
        raise ValueError(f"Route {name!r} has no section relations, so it has no stages")

    lines = _orient_sections([_section_line(section, ways) for section in sections])
    tags = [section.get("tags", {}) for section in sections]

    return gpd.GeoDataFrame(
        {
            "route": [parent.get("tags", {}).get("name", name)] * len(sections),
            "stage": list(range(1, len(sections) + 1)),
            "name": [tag.get("name") for tag in tags],
            "osm_id": [section["id"] for section in sections],
            "from_place": [tag.get("from") for tag in tags],
            "to_place": [tag.get("to") for tag in tags],
            "parts": [len(line.geoms) if hasattr(line, "geoms") else 1 for line in lines],
        },
        geometry=lines,
        crs="EPSG:4326",
    )


def _section_line(section, ways):
    """
    Merge one section relation's member ways into a line, given the response's ways by id.
    """

    members = [
        ways[member["ref"]]
        for member in section["members"]
        if member["type"] == "way" and member["ref"] in ways
    ]
    if not members:
        raise ValueError(f"Section {section['id']} has no member ways with geometry")

    return _route_line(members)


def fetch_route_sections(name, timeout=180):
    """
    Fetch the signposted sections of the route named `name`, one row per section.

    One Overpass query, separate from `fetch_route`'s: that one asks only for the ways, which
    is all a single merged line needs, while this also needs each relation's member list to
    know which way belongs to which section and in what order the sections come.
    """

    query = _SECTIONS_QUERY.format(name=_escape_overpass_value(name), timeout=timeout)
    response = overpass_query(query, description=f"Overpass query for sections of {name!r}", timeout=timeout + 60)

    return route_sections_from_elements(name, response["elements"])


def bridge_section_gaps(sections, padding_m=500, network_type="all"):
    """
    Close any break inside each section, and re-orient them once they are whole.

    Adds `bridged_m` (0 for a section that needed nothing), and updates `parts`. Orientation is
    redone because `_orient_sections` has to skip a section in pieces, and a skipped one leaves
    the sections after it pointing the wrong way.
    """

    lines, bridged = [], []
    for line in sections.geometry:
        whole, added = bridge_line_parts(line, padding_m=padding_m, network_type=network_type)
        lines.append(whole)
        bridged.append(added)

    joined = sections.copy()
    joined["geometry"] = _orient_sections(lines)
    joined["parts"] = [len(line.geoms) if hasattr(line, "geoms") else 1 for line in joined.geometry]
    joined["bridged_m"] = bridged

    return joined


def route_sections_path(name, raw_dir=ROUTE_DIR):
    """
    Where the GeoJSON for the sections of the route named `name` lives.
    """

    return raw_dir / f"{slugify(name)}_sections.geojson"


def are_route_sections_downloaded(name, raw_dir=ROUTE_DIR):
    """
    Whether this route's sections have already been fetched and saved.
    """

    return route_sections_path(name, raw_dir).exists()


def download_route_sections(name, raw_dir=ROUTE_DIR, refresh=False, bridge_gaps=False):
    """
    Fetch the sections of the route named `name` and save them, returning them either way.

    The same shape as `download_route`, including re-fetching a saved copy that still has a gap
    when `bridge_gaps` is asked for — otherwise turning the option on would appear to do
    nothing until the file happened to be deleted.
    """

    path = route_sections_path(name, raw_dir)
    if not refresh and path.exists():
        existing = gpd.read_file(path)
        if not (bridge_gaps and (existing["parts"] > 1).any()):
            return existing

    sections = fetch_route_sections(name)
    if bridge_gaps:
        sections = bridge_section_gaps(sections)
    path.parent.mkdir(parents=True, exist_ok=True)
    sections.to_file(path, driver="GeoJSON")

    return sections


def load_route_sections(name, raw_dir=ROUTE_DIR):
    """
    Load route sections previously saved by `download_route_sections`.
    """

    path = route_sections_path(name, raw_dir)
    if not path.exists():
        raise FileNotFoundError(
            f"No saved sections for route {name!r} at {path} — run download_route_sections({name!r}) first."
        )

    return gpd.read_file(path)


def route_path(name, raw_dir=ROUTE_DIR):
    """
    Where the GeoJSON for the route named `name` lives.
    """

    return raw_dir / f"{slugify(name)}.geojson"


def is_route_downloaded(name, raw_dir=ROUTE_DIR):
    """
    Whether this route has already been fetched and saved.
    """

    return route_path(name, raw_dir).exists()


def _has_gap(route):
    """
    Whether a route frame describes a line with a real break in it.
    """

    gap = route["gap_m"].iloc[0] if "gap_m" in route else None

    return gap is not None and gap > GAP_TOLERANCE_M


def download_route(name, raw_dir=ROUTE_DIR, refresh=False, bridge_gaps=False):
    """
    Fetch the route named `name` and save it, returning the GeoDataFrame either way.

    A route changes far more slowly than it costs to fetch, so a saved copy is used unless
    `refresh` is set — which is what makes calling this from a script that runs repeatedly free.
    `bridge_gaps` fills any break in the route from OSM's path network before saving — see
    `bridge_route_gap`.

    A saved route that still has a gap is re-fetched when `bridge_gaps` is asked for, rather
    than returned as-is: otherwise turning the option on would appear to do nothing until the
    file happened to be deleted.
    """

    path = route_path(name, raw_dir)
    if not refresh and path.exists():
        existing = gpd.read_file(path)
        if not (bridge_gaps and _has_gap(existing)):
            return existing

    route = fetch_route(name)
    if bridge_gaps:
        route = bridge_route_gap(route)
    path.parent.mkdir(parents=True, exist_ok=True)
    route.to_file(path, driver="GeoJSON")

    return route


def load_route(name, raw_dir=ROUTE_DIR):
    """
    Load a route previously saved by `download_route`.
    """

    path = route_path(name, raw_dir)
    if not path.exists():
        raise FileNotFoundError(f"No saved route {name!r} at {path} — run download_route({name!r}) first.")

    return gpd.read_file(path)


def _line_coords(geom):
    """
    Every coordinate in `geom`, flattened out of whatever container it arrived in.
    """

    if geom.is_empty:
        return []
    if hasattr(geom, "geoms"):
        return [coord for part in geom.geoms for coord in _line_coords(part)]
    if geom.geom_type == "Polygon":
        return list(geom.exterior.coords)

    return list(geom.coords)


def _distance_along(route, geom):
    """
    How far along `route` a walker first meets `geom`.

    For something the route runs through, that is the start of the stretch inside it; for
    something it only passes, the closest approach. Taking the minimum over the meeting's
    coordinates rather than, say, the feature's centroid is what makes a long thin park report
    where you reach it instead of where its middle happens to be.
    """

    meeting = route.intersection(geom)
    if meeting.is_empty:
        meeting = nearest_points(route, geom)[0]

    coords = _line_coords(meeting)
    if not coords:
        return route.project(geom.centroid)

    return min(route.project(Point(coord)) for coord in coords)


def features_along_route(route, features, buffer_m=20):
    """
    Which of `features` a route touches, ordered as a walker would meet them.

    `route` is a one-row GeoDataFrame (from `fetch_route`/`load_route`) and `features`
    any GeoDataFrame; both are reprojected to `ROUTE_CRS` so everything is in metres. Returns
    the matching rows in that CRS with four columns added:

    - `crosses`: whether the route actually enters the feature, rather than running past it.
    - `entry_m`: how far along the route it is first met.
    - `metres_on_route`: how much of the route lies inside it (0 for one only passed).
    - `area_sqm`: recomputed here, since a feature reassembled from pieces has a
      different geometry from any one of them.

    `buffer_m` is what separates "passes" from "misses": a path along a park's railing is
    outside it by a metre or two of GPS and tracing error, so an exact intersection test
    alone would drop it. Keeping both categories, rather than picking a threshold and hiding
    the choice, is deliberate — `crosses` is the strict answer and the buffer only widens the
    net around it.
    """

    route_line = route.to_crs(ROUTE_CRS).geometry.iloc[0]
    features = features.to_crs(ROUTE_CRS)

    near = features[features.intersects(route_line.buffer(buffer_m))].copy()
    if near.empty:
        return near.assign(crosses=[], entry_m=[], metres_on_route=[], area_sqm=[])

    near["crosses"] = near.intersects(route_line)
    near["metres_on_route"] = near.geometry.intersection(route_line).length
    near["entry_m"] = [_distance_along(route_line, geom) for geom in near.geometry]
    near["area_sqm"] = near.geometry.area

    return near.sort_values("entry_m").reset_index(drop=True)
