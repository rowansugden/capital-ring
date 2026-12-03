"""
Tests for the commands: argument handling, exit codes, and what each one writes.

`load_walk` is replaced with the synthetic walk, so no snapshot or route file is needed.
"""

import pytest

from capital_ring.cli import build_site, import_green_spaces, render_maps, serve_site


@pytest.fixture
def fake_walk(monkeypatch, walk):
    """
    Make both map-building commands load the synthetic walk instead of the real one.
    """

    def load(**kwargs):
        """
        Stand-in for `walk.load_walk`.
        """

        return walk

    monkeypatch.setattr(render_maps, "load_walk", load)
    monkeypatch.setattr(build_site, "load_walk", load)

    return walk


def _exit_code(main, argv):
    """
    The status `main(argv)` exits with, whether it returns or raises SystemExit.
    """

    try:
        return main(argv)
    except SystemExit as exit:
        return exit.code


def test_render_maps_writes_the_csvs_and_the_chosen_stage(fake_walk, tmp_path):
    """
    `--stage 2` writes the three CSVs and that one stage map, and skips the overview.
    """

    assert render_maps.main(["--stage", "2", "--output-dir", str(tmp_path)]) == 0

    assert sorted(path.name for path in tmp_path.glob("*.csv")) == [
        "capital_ring_parks.csv",
        "capital_ring_stage_parks.csv",
        "capital_ring_stages.csv",
    ]
    assert [path.name for path in (tmp_path / "stages").glob("*.png")] == ["stage_02_corner_to_north_end.png"]
    assert not (tmp_path / "capital_ring.png").exists()


def test_render_maps_rejects_a_stage_that_does_not_exist(fake_walk, tmp_path):
    """
    Asking for stage 99 of a two-stage walk is a usage error, not an empty run.
    """

    assert _exit_code(render_maps.main, ["--stage", "99", "--output-dir", str(tmp_path)]) == 2


def test_render_maps_rejects_stages_and_no_stages_together(tmp_path):
    """
    `--stage` and `--no-stages` contradict each other.
    """

    assert _exit_code(render_maps.main, ["--stage", "1", "--no-stages", "--output-dir", str(tmp_path)]) == 2


def test_build_site_writes_the_site(fake_walk, tmp_path, capsys):
    """
    The site folder gets its page and data, and the sizes are reported.
    """

    site = tmp_path / "site"

    argv = ["--site-dir", str(site), "--maps-dir", str(tmp_path / "maps"), "--photo-dir", str(tmp_path / "no_photos")]
    assert build_site.main(argv) == 0
    assert (site / "index.html").exists()
    assert "parks.geojson" in capsys.readouterr().out


def test_serve_site_refuses_a_folder_with_nothing_built(tmp_path):
    """
    Serving before building is a usage error that says what to run.
    """

    assert _exit_code(serve_site.main, ["--site-dir", str(tmp_path), "--no-open"]) == 2


def test_import_green_spaces_refuses_a_missing_source(tmp_path):
    """
    A source folder that doesn't exist is a usage error.
    """

    assert _exit_code(import_green_spaces.main, ["--source", str(tmp_path / "nope")]) == 2


def test_import_green_spaces_needs_a_source(tmp_path):
    """
    There is no default source folder (it used to be the sibling Urban_Green_Spaces checkout), so
    leaving `--source` out is a usage error.
    """

    assert _exit_code(import_green_spaces.main, ["--london-dir", str(tmp_path)]) == 2


def test_render_maps_no_basemap_fetches_no_tiles(fake_walk, fake_basemap, tmp_path):
    """
    `--no-basemap` reaches both kinds of map: nothing is fetched for the overview or the stage.
    """

    assert render_maps.main(["--stage", "1", "--no-basemap", "--output-dir", str(tmp_path)]) == 0
    assert render_maps.main(["--no-stages", "--no-basemap", "--output-dir", str(tmp_path)]) == 0
    assert fake_basemap == []
