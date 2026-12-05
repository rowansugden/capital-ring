"""
Tests for the walk's tables: which parks each stage touches, and how much of it is in one.
"""

import pytest

from capital_ring.walk import km_in_parks, park_table, ring_summary, stage_tables


def test_a_wood_inside_a_park_is_not_counted_twice(walk):
    """
    The 100 m through Beta Wood is also 100 m through Alpha Park, so stage 1 has 200 m in parks, not 300.

    The regression: adding up each park's `metres_on_route` counted every stretch through a nested
    wood or meadow twice, which put stage 12 at 100% in parks and the full route at 58% (really 44%).
    """

    along = walk.along_by_stage[1]

    assert along["metres_on_route"].sum() == pytest.approx(300)
    assert km_in_parks(walk.stages.geometry.iloc[0], along) == pytest.approx(0.2)


def test_km_in_parks_is_zero_when_nothing_is_crossed(walk):
    """
    A stage that only passes parks has nothing inside one.
    """

    assert km_in_parks(walk.stages.geometry.iloc[1], walk.along_by_stage[2]) == 0.0


def test_stage_tables_report_each_stage(walk):
    """
    One summary row per stage, with the share in parks measured against the union of parks.
    """

    summary, by_stage = stage_tables(walk.stages, walk.along_by_stage)

    assert summary["stage"].tolist() == [1, 2]
    assert summary.loc[0, "km"] == pytest.approx(1.0)
    assert summary.loc[0, "percent_in_parks"] == pytest.approx(20.0)
    assert summary.loc[0, "parks_crossed"] == 2
    assert summary.loc[1, "parks_crossed"] == 0
    assert set(by_stage.loc[by_stage["stage"] == 2, "name"]) == {"Gamma Garden"}


def test_park_table_drops_unnamed_features_unless_asked(walk):
    """
    An unnamed scrap is left out of the readable list by default, and kept with `include_unnamed`.
    """

    along = walk.along_by_stage[1].assign(name=["Alpha Park", None])

    assert park_table(along)["name"].tolist() == ["Alpha Park"]
    assert len(park_table(along, include_unnamed=True)) == 2


def test_ring_summary_counts_crossed_and_passed(walk):
    """
    The headline figures for the full route: two parks entered, one passed, 200 m inside one.
    """

    summary = ring_summary(walk.route, walk.along)

    assert summary["parks_crossed"] == 2
    assert summary["parks_passed"] == 1
    assert summary["km"] == pytest.approx(2.0, abs=0.01)
    assert summary["km_in_parks"] == pytest.approx(0.2, abs=0.01)
