"""
Tests for fetching routes, saving them, and joining them against downloaded features.

The Overpass response shapes here are the two real ones: a flat `type=route` holding ways
directly, and a `type=superroute` whose ways hang off child relations — the latter both as the
whole-route query returns it (ways only) and as the sections query does (relations with their
member lists).
"""

import geopandas as gpd
import networkx as nx
import pytest
from shapely.geometry import LineString, MultiLineString, box

import capital_ring.routes as routes_module
from capital_ring.routes import (
    are_route_sections_downloaded,
    bridge_line_parts,
    bridge_route_gap,
    bridge_section_gaps,
    download_route,
    download_route_sections,
    endpoint_gap_metres,
    features_along_route,
    fetch_route,
    fetch_route_sections,
    is_route_downloaded,
    load_route,
    load_route_sections,
    route_from_elements,
    route_path,
    route_sections_from_elements,
    route_sections_path,
)

CRS = "EPSG:4326"


def way(way_id, points):
    """
    An Overpass `out geom` way element from a list of (lon, lat) pairs.
    """

    return {"type": "way", "id": way_id, "geometry": [{"lon": lon, "lat": lat} for lon, lat in points]}


@pytest.fixture
def flat_route_elements():
    """
    A flat `type=route` relation whose two member ways join end to end.
    """

    return [
        {"type": "relation", "id": 1, "tags": {"name": "Test Way", "type": "route", "distance": "2 km"}},
        way(10, [(-0.02, 51.5), (-0.01, 51.5)]),
        way(11, [(-0.01, 51.5), (0.0, 51.5)]),
    ]


@pytest.fixture
def superroute_elements():
    """
    A `type=superroute` alongside one of its sections, which is what the real query returns.

    The section is listed first on purpose: Overpass promises no order, so a parser that takes
    whichever relation comes first must fail this.
    """

    return [
        {"type": "relation", "id": 1, "tags": {"name": "Test Ring (Section 01)", "type": "route"}},
        {"type": "relation", "id": 99, "tags": {"name": "Test Ring", "type": "superroute", "distance": "2 km"}},
        way(10, [(-0.02, 51.5), (-0.01, 51.5)]),
        way(11, [(-0.01, 51.5), (0.0, 51.5)]),
    ]


@pytest.fixture
def route(flat_route_elements):
    """
    The parsed one-row route GeoDataFrame for `flat_route_elements`.
    """

    return route_from_elements("Test Way", flat_route_elements)


@pytest.fixture
def parks():
    """
    Four features around a route running west to east along latitude 51.5.

    One the route crosses, one it passes just to the north, one far away, and one unnamed
    that it crosses.

    Deliberately not in the order the route meets them — the walker reaches Crossed Park
    first — so that a result which merely preserves the input order fails the ordering test.
    """

    return gpd.GeoDataFrame(
        {
            "name": ["Passed Park", "Distant Park", "Crossed Park", None],
            "leisure": ["park", "park", "park", "park"],
        },
        geometry=[
            box(-0.012, 51.5001, -0.011, 51.5011),
            box(0.2, 51.6, 0.21, 51.61),
            box(-0.018, 51.499, -0.016, 51.501),
            box(-0.005, 51.499, -0.004, 51.501),
        ],
        crs=CRS,
    )


def test_route_from_elements_merges_ways_into_one_line(route):
    """
    Two ways meeting end to end become a single continuous LineString.
    """

    assert len(route) == 1
    assert route.geometry.iloc[0].geom_type == "LineString"
    assert route["parts"].iloc[0] == 1


def test_route_from_elements_reads_the_relation_tags(route):
    """
    Name, id, type and distance come off the route relation.
    """

    assert route["name"].iloc[0] == "Test Way"
    assert route["osm_id"].iloc[0] == 1
    assert route["route_type"].iloc[0] == "route"
    assert route["osm_distance"].iloc[0] == "2 km"


def test_route_from_elements_prefers_the_superroute_over_a_section(superroute_elements):
    """
    A response carrying both the parent and a section is named for the parent.

    Picking by position instead would label the full route "Test Ring (Section 01)", which is
    what the first version of this did.
    """

    route = route_from_elements("Test Ring", superroute_elements)

    assert route["name"].iloc[0] == "Test Ring"
    assert route["osm_id"].iloc[0] == 99
    assert route["route_type"].iloc[0] == "superroute"


def test_route_from_elements_counts_the_parts_of_a_broken_route(flat_route_elements):
    """
    Ways that don't join leave a MultiLineString, and `parts` says how many pieces.
    """

    elements = [*flat_route_elements, way(12, [(0.5, 51.5), (0.6, 51.5)])]
    route = route_from_elements("Test Way", elements)

    assert route.geometry.iloc[0].geom_type == "MultiLineString"
    assert route["parts"].iloc[0] == 2


def test_route_from_elements_rejects_a_response_with_no_relation():
    """
    A name nothing matches gives a clear error rather than an empty frame.
    """

    with pytest.raises(ValueError, match="No OSM route"):
        route_from_elements("Nowhere Path", [way(10, [(0.0, 51.5), (0.1, 51.5)])])


def test_route_from_elements_rejects_a_relation_with_no_ways():
    """
    A relation whose members came back without geometry can't be merged into a line.
    """

    elements = [{"type": "relation", "id": 1, "tags": {"name": "Test Way", "type": "route"}}]

    with pytest.raises(ValueError, match="no member ways"):
        route_from_elements("Test Way", elements)


def test_fetch_route_sends_the_name_and_parses_the_response(monkeypatch, flat_route_elements):
    """
    `fetch_route` puts the route's name into the query and returns the parsed route.
    """

    sent = []

    def fake_overpass_query(query, description="", timeout=180):
        """
        Stand-in for `overpass_query` that records the query it was given.
        """

        sent.append(query)

        return {"elements": flat_route_elements}

    monkeypatch.setattr(routes_module, "overpass_query", fake_overpass_query)
    route = fetch_route("Test Way")

    assert '"name"="Test Way"' in sent[0]
    assert route["name"].iloc[0] == "Test Way"


def test_fetch_route_escapes_quotes_in_a_name(monkeypatch, flat_route_elements):
    """
    A quote in a route name is escaped rather than closing the Overpass string early.
    """

    sent = []
    monkeypatch.setattr(
        routes_module,
        "overpass_query",
        lambda query, description="", timeout=180: (sent.append(query), {"elements": flat_route_elements})[1],
    )
    fetch_route('The "Long" Way')

    assert r'\"Long\"' in sent[0]


def test_download_route_round_trips(monkeypatch, tmp_path, flat_route_elements):
    """
    A fetched route is saved, found by `is_route_downloaded`, and loads back with its geometry.
    """

    monkeypatch.setattr(
        routes_module, "overpass_query", lambda query, description="", timeout=180: {"elements": flat_route_elements}
    )

    assert not is_route_downloaded("Test Way", raw_dir=tmp_path)
    download_route("Test Way", raw_dir=tmp_path)

    assert is_route_downloaded("Test Way", raw_dir=tmp_path)
    assert route_path("Test Way", raw_dir=tmp_path).name == "test_way.geojson"
    loaded = load_route("Test Way", raw_dir=tmp_path)
    assert loaded.geometry.iloc[0].geom_type == "LineString"
    assert loaded["osm_id"].iloc[0] == 1


def test_download_route_reuses_the_saved_copy(monkeypatch, tmp_path, flat_route_elements):
    """
    A route already on disk is loaded instead of re-fetched, unless `refresh` is set.
    """

    calls = []

    def counting_query(query, description="", timeout=180):
        """
        Stand-in for `overpass_query` that counts how many times it ran.
        """

        calls.append(query)

        return {"elements": flat_route_elements}

    monkeypatch.setattr(routes_module, "overpass_query", counting_query)
    download_route("Test Way", raw_dir=tmp_path)
    download_route("Test Way", raw_dir=tmp_path)

    assert len(calls) == 1


def test_load_route_missing_says_what_to_run(tmp_path):
    """
    Loading a route that was never downloaded names the call that would fix it.
    """

    with pytest.raises(FileNotFoundError, match="download_route"):
        load_route("Test Way", raw_dir=tmp_path)


def test_features_along_route_finds_crossed_and_passed(route, parks):
    """
    A feature the route enters is `crosses`; one just outside it is kept but is not.
    """

    along = features_along_route(route, parks, buffer_m=20)
    by_name = dict(zip(along["name"], along["crosses"], strict=True))

    assert by_name["Crossed Park"]
    assert not by_name["Passed Park"]
    assert "Distant Park" not in along["name"].values


def test_features_along_route_orders_by_distance_along_the_route(route, parks):
    """
    Results come back in the order a walker meets them, not the order of the input frame.
    """

    along = features_along_route(route, parks, buffer_m=20)
    named = along[along["name"].notna()]

    assert list(named["name"]) == ["Crossed Park", "Passed Park"]
    assert named["entry_m"].is_monotonic_increasing


def test_features_along_route_measures_the_stretch_inside(route, parks):
    """
    `metres_on_route` is the length of route inside a crossed feature, and 0 for a passed one.

    The crossed park spans 0.002 degrees of longitude at 51.5N, about 140 m.
    """

    along = features_along_route(route, parks, buffer_m=20)
    crossed = along[along["name"].eq("Crossed Park")].iloc[0]
    passed = along[along["name"].eq("Passed Park")].iloc[0]

    assert 120 < crossed["metres_on_route"] < 160
    assert passed["metres_on_route"] == 0


def test_features_along_route_buffer_controls_what_counts_as_passed(route, parks):
    """
    Shrinking the buffer drops a feature the route only comes near.
    """

    near = features_along_route(route, parks, buffer_m=20)
    tight = features_along_route(route, parks, buffer_m=1)

    assert "Passed Park" in near["name"].values
    assert "Passed Park" not in tight["name"].values


def test_features_along_route_returns_metres(route, parks):
    """
    Output is in the metric route CRS, so lengths and areas are in metres.
    """

    along = features_along_route(route, parks, buffer_m=20)

    assert along.crs.to_string() == routes_module.ROUTE_CRS
    assert along["area_sqm"].min() > 1000


def test_features_along_route_with_no_matches_keeps_its_columns(route):
    """
    An empty result still carries the added columns, so callers can filter it unconditionally.
    """

    far_away = gpd.GeoDataFrame({"name": ["Elsewhere"]}, geometry=[box(1.0, 52.0, 1.01, 52.01)], crs=CRS)
    along = features_along_route(route, far_away, buffer_m=20)

    assert along.empty
    assert {"crosses", "entry_m", "metres_on_route", "area_sqm"} <= set(along.columns)


def test_features_along_route_entry_is_where_the_route_reaches_a_long_feature(route):
    """
    A long park is reported at the point the route reaches it, not at its middle.

    The route starts at lon -0.02; this park spans -0.015 to -0.005, so a walker meets it
    about 350 m in, while its centroid sits about 700 m in.
    """

    long_park = gpd.GeoDataFrame(
        {"name": ["Long Park"]}, geometry=[box(-0.015, 51.499, -0.005, 51.501)], crs=CRS
    )
    entry = features_along_route(route, long_park, buffer_m=20)["entry_m"].iloc[0]

    assert 300 < entry < 400


def test_line_coords_flattens_a_multipart_geometry():
    """
    Coordinates are pulled out of a MultiLineString, which has none of its own.

    A bare `.coords` raises on a multi-part geometry, which is how the first version broke.
    """

    multi = LineString([(0, 0), (1, 1)]).union(LineString([(5, 5), (6, 6)]))

    assert multi.geom_type == "MultiLineString"
    assert len(routes_module._line_coords(multi)) == 4


def test_endpoint_gap_is_zero_for_a_closed_ring():
    """
    A route whose ways close into a loop reports no gap.
    """

    ring = LineString([(-0.02, 51.5), (-0.01, 51.51), (0.0, 51.5), (-0.02, 51.5)])

    assert endpoint_gap_metres(ring) < 1


def test_endpoint_gap_measures_a_broken_ring_that_merged_into_one_part(flat_route_elements):
    """
    A ring broken anywhere is still one continuous line, so `parts` alone can't detect it.

    This is the Capital Ring case: `linemerge` reports 1 part, and only the distance between
    the two loose ends reveals the 1,235 m of closed footpath left out of the relation.
    """

    route = route_from_elements("Test Way", flat_route_elements)

    assert route["parts"].iloc[0] == 1
    assert route["gap_m"].iloc[0] > 1000


def test_endpoint_gap_is_none_for_a_route_in_pieces(flat_route_elements):
    """
    With more than one piece there is no single pair of ends to measure, so `parts` is the answer.
    """

    elements = [*flat_route_elements, way(12, [(0.5, 51.5), (0.6, 51.5)])]
    route = route_from_elements("Test Way", elements)

    assert route["parts"].iloc[0] == 2
    assert route["gap_m"].iloc[0] is None


def test_roundtrip_tag_is_carried_through(superroute_elements):
    """
    `roundtrip` comes off the relation, so a caller can tell whether a gap matters.
    """

    elements = [dict(e) for e in superroute_elements]
    elements[1]["tags"] = {**elements[1]["tags"], "roundtrip": "yes"}

    assert route_from_elements("Test Ring", elements)["roundtrip"].iloc[0] == "yes"


@pytest.fixture
def gap_network():
    """
    A tiny network graph that joins the two loose ends of `flat_route_elements` via a detour.

    Stands in for `fetch_network`'s Overpass call. The detour runs south of the route, so a
    bridge built from it is distinguishable from a straight line between the ends.
    """

    graph = nx.MultiDiGraph(crs="EPSG:4326")
    nodes = {1: (-0.02, 51.5), 2: (-0.01, 51.49), 3: (0.0, 51.5)}
    for node, (x, y) in nodes.items():
        graph.add_node(node, x=x, y=y)
    for a, b in [(1, 2), (2, 3)]:
        graph.add_edge(a, b, length=1000.0)
        graph.add_edge(b, a, length=1000.0)

    return graph


def test_bridge_route_gap_closes_the_ring(monkeypatch, route, gap_network):
    """
    Bridging a broken route joins its ends, leaving no gap.
    """

    monkeypatch.setattr(routes_module, "fetch_network", lambda bbox, network_type="all": gap_network)

    assert route["gap_m"].iloc[0] > 1000
    bridged = bridge_route_gap(route)

    assert bridged["gap_m"].iloc[0] < 1
    assert bridged.geometry.iloc[0].is_closed


def test_bridge_route_gap_follows_the_network_not_a_straight_line(monkeypatch, route, gap_network):
    """
    The bridge runs along the graph's paths, so it can be longer than the straight-line gap.

    This is the point of routing rather than joining the ends: the Capital Ring's 1,235 m gap
    is filled by 1,279 m of the actual Greenway, not a line across the rooftops.
    """

    monkeypatch.setattr(routes_module, "fetch_network", lambda bbox, network_type="all": gap_network)
    bridged = bridge_route_gap(route)

    assert bridged["bridged_m"].iloc[0] > route["gap_m"].iloc[0]
    # The detour node sits south of the route, so the bridged line must reach down to it.
    assert bridged.geometry.iloc[0].bounds[1] < 51.5


def test_bridge_route_gap_leaves_a_closed_route_alone(monkeypatch, flat_route_elements, gap_network):
    """
    A route with no gap is returned untouched, without a network call.
    """

    calls = []
    monkeypatch.setattr(
        routes_module, "fetch_network", lambda bbox, network_type="all": calls.append(bbox) or gap_network
    )
    ring = [*flat_route_elements, way(12, [(0.0, 51.5), (-0.01, 51.49), (-0.02, 51.5)])]
    closed = route_from_elements("Test Way", ring)

    assert bridge_route_gap(closed).geometry.iloc[0].equals(closed.geometry.iloc[0])
    assert calls == []


def test_bridge_route_gap_refuses_a_route_in_pieces(flat_route_elements):
    """
    Several disconnected pieces have no single pair of ends, so this is an error not a guess.
    """

    elements = [*flat_route_elements, way(12, [(0.5, 51.5), (0.6, 51.5)])]

    with pytest.raises(ValueError, match="several pieces"):
        bridge_route_gap(route_from_elements("Test Way", elements))


def test_download_route_refetches_a_gapped_route_when_bridging_is_asked_for(
    monkeypatch, tmp_path, flat_route_elements, gap_network
):
    """
    Turning on `bridge_gaps` re-fetches a route saved with its gap still in it.

    Otherwise the datad copy would be handed back unbridged and the option would look
    broken until the data happened to be cleared.
    """

    monkeypatch.setattr(
        routes_module, "overpass_query", lambda query, description="", timeout=180: {"elements": flat_route_elements}
    )
    monkeypatch.setattr(routes_module, "fetch_network", lambda bbox, network_type="all": gap_network)

    download_route("Test Way", raw_dir=tmp_path)
    assert load_route("Test Way", raw_dir=tmp_path)["gap_m"].iloc[0] > 1000

    bridged = download_route("Test Way", raw_dir=tmp_path, bridge_gaps=True)
    assert bridged["gap_m"].iloc[0] < 1
    assert load_route("Test Way", raw_dir=tmp_path)["gap_m"].iloc[0] < 1


@pytest.fixture
def sectioned_elements():
    """
    A superroute of two sections, in the shape `_SECTIONS_QUERY` returns: relations carrying
    their member lists, then every member way with its geometry.

    The two sections meet at lon 0.0. Section 02's ways are listed from its far end inwards,
    so a parser that trusts the merge's direction leaves it pointing backwards.
    """

    return [
        {
            "type": "relation",
            "id": 99,
            "tags": {"name": "Test Ring", "type": "superroute", "roundtrip": "no"},
            "members": [{"type": "relation", "ref": 1}, {"type": "relation", "ref": 2}],
        },
        {
            "type": "relation",
            "id": 1,
            "tags": {"name": "Test Ring (Section 01)", "type": "route", "from": "West End", "to": "Middle"},
            "members": [{"type": "way", "ref": 10}, {"type": "way", "ref": 11}],
        },
        {
            "type": "relation",
            "id": 2,
            "tags": {"name": "Test Ring (Section 02)", "type": "route", "from": "Middle", "to": "East End"},
            "members": [{"type": "way", "ref": 12}, {"type": "way", "ref": 13}],
        },
        way(10, [(-0.02, 51.5), (-0.01, 51.5)]),
        way(11, [(-0.01, 51.5), (0.0, 51.5)]),
        way(12, [(0.0, 51.5), (0.01, 51.5)]),
        way(13, [(0.01, 51.5), (0.02, 51.5)]),
    ]


@pytest.fixture
def sections(sectioned_elements):
    """
    The parsed two-row sections frame for `sectioned_elements`.
    """

    return route_sections_from_elements("Test Ring", sectioned_elements)


def test_route_sections_are_numbered_in_the_parent_relation_order(sections):
    """
    The parent's member order is the walking order, and `stage` counts from 1.
    """

    assert list(sections["stage"]) == [1, 2]
    assert list(sections["osm_id"]) == [1, 2]
    assert list(sections["name"]) == ["Test Ring (Section 01)", "Test Ring (Section 02)"]


def test_route_sections_read_the_from_and_to_tags(sections):
    """
    OSM's `from`/`to` are carried through under names Python can use as attributes.
    """

    assert list(sections["from_place"]) == ["West End", "Middle"]
    assert list(sections["to_place"]) == ["Middle", "East End"]
    assert list(sections["route"]) == ["Test Ring", "Test Ring"]


def test_route_sections_merge_each_section_separately(sections):
    """
    Each section is its own line, rather than the whole route arriving as one.
    """

    assert len(sections) == 2
    assert all(geometry.geom_type == "LineString" for geometry in sections.geometry)
    assert list(sections["parts"]) == [1, 1]


def test_route_sections_run_end_to_end(sections):
    """
    Each section starts where the one before it finished, so `from_place` really is its start.

    Without orienting them, a section whose ways were merged the other way round would report
    its finish as its start — and every distance along it would be measured from the wrong end.
    """

    first, second = sections.geometry

    assert first.coords[0] == (-0.02, 51.5)
    assert first.coords[-1] == second.coords[0] == (0.0, 51.5)
    assert second.coords[-1] == (0.02, 51.5)


def test_route_sections_ignore_members_that_are_not_ways(sectioned_elements):
    """
    A station node or a nested diversion relation is not part of the line of the walk.

    The Capital Ring has both: sections that start at a node for their station, and section 14
    holding a relation for the signed diversion round the closed Greenway. The member's type
    has to be checked and not just its id, because OSM numbers nodes, ways and relations
    separately — so the diversion here is given the id of a way in the *next* section, which a
    check on the id alone would splice onto the end of this one.
    """

    elements = [dict(element) for element in sectioned_elements]
    elements[1]["members"] = [
        {"type": "node", "ref": 500},
        *elements[1]["members"],
        {"type": "relation", "ref": 12, "role": "diversion"},
    ]
    first = route_sections_from_elements("Test Ring", elements).geometry.iloc[0]

    assert (first.coords[0], first.coords[-1]) == ((-0.02, 51.5), (0.0, 51.5))


def test_route_sections_reject_a_route_with_no_sections(flat_route_elements):
    """
    A flat route has no stages to draw, and says so rather than returning an empty frame.
    """

    with pytest.raises(ValueError, match="no section relations"):
        route_sections_from_elements("Test Way", flat_route_elements)


def test_fetch_route_sections_asks_for_the_relation_members(monkeypatch, sectioned_elements):
    """
    The sections query asks for `out body`, without which no way can be tied to a section.
    """

    sent = []
    monkeypatch.setattr(
        routes_module,
        "overpass_query",
        lambda query, description="", timeout=180: (sent.append(query), {"elements": sectioned_elements})[1],
    )
    fetch_route_sections("Test Ring")

    assert '"name"="Test Ring"' in sent[0]
    assert "out body" in sent[0]


def test_download_route_sections_round_trips(monkeypatch, tmp_path, sectioned_elements):
    """
    Fetched sections are saved, found, and load back with their stage numbers and geometry.
    """

    monkeypatch.setattr(
        routes_module, "overpass_query", lambda query, description="", timeout=180: {"elements": sectioned_elements}
    )

    assert not are_route_sections_downloaded("Test Ring", raw_dir=tmp_path)
    download_route_sections("Test Ring", raw_dir=tmp_path)

    assert are_route_sections_downloaded("Test Ring", raw_dir=tmp_path)
    assert route_sections_path("Test Ring", raw_dir=tmp_path).name == "test_ring_sections.geojson"
    loaded = load_route_sections("Test Ring", raw_dir=tmp_path)
    assert list(loaded["stage"]) == [1, 2]
    assert loaded.geometry.iloc[0].coords[0] == (-0.02, 51.5)


def test_download_route_sections_reuse_the_saved_copy(monkeypatch, tmp_path, sectioned_elements):
    """
    Sections already on disk are loaded instead of re-fetched, unless `refresh` is set.
    """

    calls = []
    monkeypatch.setattr(
        routes_module,
        "overpass_query",
        lambda query, description="", timeout=180: (calls.append(query), {"elements": sectioned_elements})[1],
    )
    download_route_sections("Test Ring", raw_dir=tmp_path)
    download_route_sections("Test Ring", raw_dir=tmp_path)

    assert len(calls) == 1


def test_load_route_sections_missing_says_what_to_run(tmp_path):
    """
    Loading sections that were never downloaded names the call that would fix it.
    """

    with pytest.raises(FileNotFoundError, match="download_route_sections"):
        load_route_sections("Test Ring", raw_dir=tmp_path)


def test_orient_sections_turns_a_backwards_section_round():
    """
    A section arriving pointing the wrong way is reversed to carry on from the one before it.
    """

    first = LineString([(0, 0), (1, 0)])
    backwards = LineString([(2, 0), (1, 0)])
    oriented = routes_module._orient_sections([first, backwards])

    assert oriented[1].coords[0] == (1.0, 0.0)
    assert oriented[1].coords[-1] == (2.0, 0.0)


def test_orient_sections_turns_the_first_section_to_meet_the_second():
    """
    The first section has nothing before it, so it is turned to end where the second begins.
    """

    first = LineString([(1, 0), (0, 0)])
    second = LineString([(1, 0), (2, 0)])
    oriented = routes_module._orient_sections([first, second])

    assert oriented[0].coords[0] == (0.0, 0.0)
    assert oriented[0].coords[-1] == (1.0, 0.0)


def test_closest_ends_picks_the_nearest_pair_not_the_first():
    """
    A line in three pieces is joined where the break is smallest.

    Joining the pieces in the order they arrive would bridge a 9-unit gap in place of a 0.1
    one — on the Capital Ring, the whole length of section 14 rather than the closed Greenway.
    """

    parts = [
        LineString([(0, 0), (1, 0)]),
        LineString([(10, 0), (11, 0)]),
        LineString([(1.1, 0), (2, 0)]),
    ]
    first, second, start, end = routes_module._closest_ends(parts)

    assert (first, second) == (0, 2)
    assert (start.x, end.x) == (1.0, 1.1)


@pytest.fixture
def broken_line():
    """
    A line in two pieces, with a gap between lon -0.01 and lon 0.0 that `gap_network` spans.
    """

    return MultiLineString([[(-0.02, 51.5), (-0.01, 51.5)], [(0.0, 51.5), (0.01, 51.5)]])


def test_bridge_line_parts_joins_the_pieces(monkeypatch, broken_line, gap_network):
    """
    The two pieces come back as one line, with the routed distance reported.
    """

    monkeypatch.setattr(routes_module, "fetch_network", lambda bbox, network_type="all": gap_network)
    joined, bridged_m = bridge_line_parts(broken_line)

    assert joined.geom_type == "LineString"
    assert bridged_m > 1000
    # The graph's detour node sits south of the line, so a routed bridge must dip down to it.
    assert joined.bounds[1] < 51.5


def test_bridge_line_parts_leaves_a_whole_line_alone(monkeypatch, gap_network):
    """
    A line already in one piece is returned untouched, without a network call.
    """

    calls = []
    monkeypatch.setattr(
        routes_module, "fetch_network", lambda bbox, network_type="all": calls.append(bbox) or gap_network
    )
    whole = LineString([(-0.02, 51.5), (0.0, 51.5)])
    joined, bridged_m = bridge_line_parts(whole)

    assert joined.equals(whole)
    assert bridged_m == 0
    assert calls == []


def test_bridge_section_gaps_records_what_it_added(monkeypatch, sections, broken_line, gap_network):
    """
    Bridging a section updates `parts` and records the added metres, leaving whole ones at 0.
    """

    monkeypatch.setattr(routes_module, "fetch_network", lambda bbox, network_type="all": gap_network)
    gapped = sections.copy()
    gapped.loc[gapped.index[1], "geometry"] = broken_line
    gapped["parts"] = [1, 2]

    bridged = bridge_section_gaps(gapped)

    assert list(bridged["parts"]) == [1, 1]
    assert bridged["bridged_m"].iloc[0] == 0
    assert bridged["bridged_m"].iloc[1] > 1000
