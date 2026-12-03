"""
`build-site`: build the interactive map into `site/`, ready to open with `serve-site`.

Writes the page, its script and stylesheet, and the data they draw — London's parks, water and
boroughs, the ring and its stages, and a `guide.json` of figures and park lists for the sidebar.
Any printable maps already rendered by `render-maps` are copied in and linked from each stage.

Usage:
    uv run build-site
    uv run build-site --site-dir /tmp/capital_ring_site
"""

import argparse
from pathlib import Path

from capital_ring.paths import OUTPUT_DIR, PHOTO_DIR, SITE_DIR
from capital_ring.site import build_site
from capital_ring.walk import DEFAULT_BUFFER_M, load_walk


def main(argv=None):
    """
    Load the walk and write the site, reporting the size of each data file.
    """

    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[1])
    parser.add_argument(
        "--buffer-m",
        type=float,
        default=DEFAULT_BUFFER_M,
        help=f"how close counts as passing a park (default {DEFAULT_BUFFER_M})",
    )
    parser.add_argument("--refresh-route", action="store_true", help="re-fetch the route instead of reusing it")
    parser.add_argument(
        "--leave-gaps",
        action="store_true",
        help="draw the route exactly as the OSM relation has it, gaps and all (default: bridge them)",
    )
    parser.add_argument("--site-dir", type=Path, default=SITE_DIR, help=f"where to write (default {SITE_DIR})")
    parser.add_argument(
        "--maps-dir",
        type=Path,
        default=OUTPUT_DIR,
        help=f"where render-maps wrote the printable maps to link to (default {OUTPUT_DIR})",
    )
    parser.add_argument(
        "--photo-dir",
        type=Path,
        default=PHOTO_DIR,
        help=f"where import-photos wrote the photos to show (default {PHOTO_DIR})",
    )
    args = parser.parse_args(argv)

    walk = load_walk(buffer_m=args.buffer_m, refresh_route=args.refresh_route, bridge_gaps=not args.leave_gaps)
    sizes = build_site(walk, site_dir=args.site_dir, maps_dir=args.maps_dir, photo_dir=args.photo_dir)

    for name, size in sizes.items():
        print(f"{name:>17}: {size / 1_000_000:6.2f} MB")
    print(f"Built {args.site_dir} — `uv run serve-site` to open it")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
