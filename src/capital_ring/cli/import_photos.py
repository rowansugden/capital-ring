"""
`import-photos`: make web-sized copies of the photos from the walks, for the site.

Reads the originals in `--source` (default `photos/`, kept out of git) and writes a full-size copy
and a thumbnail of each into `data/raw/photos/`, with a `photos.json` saying when and where each was
taken. The copies carry no camera metadata. Captions and the `featured` photo are set by editing
`photos.json`, and survive a re-import. Run `build-site` afterwards to put them on the site.

Usage:
    uv run import-photos
    uv run import-photos --source ~/Pictures/capital_ring
"""

import argparse
from pathlib import Path

from capital_ring.paths import PHOTO_DIR, PHOTO_SOURCE_DIR
from capital_ring.photos import import_photos


def main(argv=None):
    """
    Import the photos and report what was written.
    """

    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[1])
    parser.add_argument(
        "--source",
        type=Path,
        default=PHOTO_SOURCE_DIR,
        help=f"folder of original photos (default {PHOTO_SOURCE_DIR})",
    )
    parser.add_argument("--photo-dir", type=Path, default=PHOTO_DIR, help=f"where to write (default {PHOTO_DIR})")
    args = parser.parse_args(argv)

    if not args.source.is_dir():
        parser.error(f"no such folder: {args.source}")

    entries = import_photos(args.source, args.photo_dir)
    size = sum(path.stat().st_size for path in args.photo_dir.glob("*.jpg"))
    located = sum(entry["lat"] is not None for entry in entries)
    print(f"{len(entries)} photos ({located} with a location), {size / 1_000_000:.1f} MB, saved to {args.photo_dir}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
