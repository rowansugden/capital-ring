"""
`import-green-spaces`: rebuild the snapshot of London's green spaces from per-borough downloads.

Reads every place folder under `--source` and writes the combined green spaces, water, waterways
and borough outlines under `data/raw/london/`, replacing the snapshot kept in git. Needs no network.
Only needed to pick up fresher data: the snapshot is already in the repo. The 33 borough folders
were downloaded by Urban_Green_Spaces, but any folder laid out the same way will do: one sub-folder
per borough, each holding its boundary, green spaces, water and waterways.

Usage:
    uv run import-green-spaces --source path/to/london_boroughs
"""

import argparse
from pathlib import Path

from capital_ring.greens import import_snapshot
from capital_ring.paths import LONDON_DIR


def main(argv=None):
    """
    Import the snapshot and report what was written.
    """

    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[1])
    parser.add_argument(
        "--source",
        type=Path,
        required=True,
        help="folder of downloaded place folders, one per borough",
    )
    parser.add_argument("--london-dir", type=Path, default=LONDON_DIR, help=f"where to write (default {LONDON_DIR})")
    args = parser.parse_args(argv)

    if not args.source.is_dir():
        parser.error(f"no such folder: {args.source}")

    try:
        layers = import_snapshot(args.source, args.london_dir)
    except FileNotFoundError as error:
        parser.error(str(error))

    for name, frame in layers.items():
        print(f"{name:>13}: {len(frame):>6,} features")
    print(f"Saved to {args.london_dir}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
