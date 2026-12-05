"""
`render-maps`: the printable maps and CSVs — the full route, and one zoomed-in page per stage.

Prints the parks the route passes through in walking order, writes the same list to CSV with the
per-stage tables beside it, and renders the overview map and the fifteen stage maps under
`outputs/`. The route is fetched from Overpass the first time and reused after that; everything
else reads the snapshot `import-green-spaces` wrote, so re-running costs no network.

Usage:
    uv run render-maps
    uv run render-maps --stage 1 --stage 2      # just those two stage maps, for tinkering
    uv run render-maps --no-stages              # the overview map only
    uv run render-maps --no-basemap             # without the street map, e.g. offline

The street map under each map is CARTO's Positron, fetched once and cached in `data/tile_cache/`.
"""

import argparse
from pathlib import Path

from capital_ring.maps import SAVEFIG_KWARGS_HIGH_RES, plot_ring_map, render_stage_maps, save_png
from capital_ring.paths import OUTPUT_DIR
from capital_ring.walk import (
    DEFAULT_BUFFER_M,
    load_walk,
    park_table,
    print_report,
    print_stage_summary,
    ring_summary,
    stage_tables,
)


def build_parser():
    """
    The argument parser, shared by `main` and the tests.
    """

    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[1])
    parser.add_argument(
        "--buffer-m",
        type=float,
        default=DEFAULT_BUFFER_M,
        help=f"how close counts as passing a park (default {DEFAULT_BUFFER_M})",
    )
    parser.add_argument("--include-unnamed", action="store_true", help="keep features with no name in the CSV")
    parser.add_argument("--refresh-route", action="store_true", help="re-fetch the route instead of reusing it")
    parser.add_argument(
        "--leave-gaps",
        action="store_true",
        help="draw the route exactly as the OSM relation has it, gaps and all (default: bridge them)",
    )
    stages = parser.add_mutually_exclusive_group()
    stages.add_argument("--no-stages", action="store_true", help="render only the whole-ring overview map")
    stages.add_argument(
        "--stage",
        type=int,
        action="append",
        metavar="N",
        help="render only this stage's map (repeatable), skipping the overview",
    )
    parser.add_argument(
        "--no-basemap",
        action="store_true",
        help="leave out the faded street map underneath (no tiles fetched)",
    )
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR, help=f"where to write (default {OUTPUT_DIR})")

    return parser


def main(argv=None):
    """
    Load the walk, report the parks it passes, and render the overview and stage maps.
    """

    parser = build_parser()
    args = parser.parse_args(argv)

    walk = load_walk(buffer_m=args.buffer_m, refresh_route=args.refresh_route, bridge_gaps=not args.leave_gaps)
    if args.stage and not walk.stages["stage"].isin(args.stage).any():
        parser.error(f"no such stage: {args.stage} (this route has {len(walk.stages)})")

    print(f"Loaded {len(walk.parks):,} park-ish features")
    table = park_table(walk.along, include_unnamed=args.include_unnamed)
    print_report(ring_summary(walk.route, walk.along), table, args.buffer_m)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "capital_ring_parks.csv"
    table.to_csv(csv_path, index=False, float_format="%.1f")
    print(f"\nSaved {csv_path}")

    summary, by_stage = stage_tables(walk.stages, walk.along_by_stage)
    print_stage_summary(summary)
    for name, frame in (("capital_ring_stages.csv", summary), ("capital_ring_stage_parks.csv", by_stage)):
        frame.to_csv(args.output_dir / name, index=False, float_format="%.1f")
        print(f"Saved {args.output_dir / name}")

    if not args.stage:
        crossed = walk.along[walk.along["crosses"]]
        fig = plot_ring_map(
            walk.route, walk.parks, crossed, walk.outline, walk.water, walk.waterway, basemap=not args.no_basemap
        )
        png_path = args.output_dir / "capital_ring.png"
        save_png(fig, png_path, SAVEFIG_KWARGS_HIGH_RES)
        print(f"Saved {png_path}")

    if args.no_stages:
        return 0

    wanted = walk.stages if not args.stage else walk.stages[walk.stages["stage"].isin(args.stage)]
    render_stage_maps(walk, args.output_dir / "stages", stages=wanted, basemap=not args.no_basemap)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
