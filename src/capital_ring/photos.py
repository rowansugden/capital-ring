"""
Photos from the walks: web-sized copies of the camera originals, and where on the ring each was taken.

`import_photos` turns a folder of originals (12-megapixel phone photos, 3-7 MB each) into what the
site can carry: a full-size copy and a thumbnail of each, about a tenth of the size, turned the right
way up, with the camera's metadata left behind. The time and place a photo was taken are read from
that metadata first and kept in `photos.json` beside the copies, which also holds anything written
by hand: a caption, and which photo is `featured` beside the story in the sidebar. Re-importing
keeps those.

`place_photos` matches each photo's location to the ring when the site is built: which stage it is
on, how far into the stage, and the named park it was taken in or beside.
"""

import json
from datetime import datetime
from pathlib import Path

import geopandas as gpd
from PIL import ExifTags, Image, ImageOps
from shapely.geometry import Point

from capital_ring.paths import PHOTO_DIR
from capital_ring.routes import ROUTE_CRS

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png"}
MANIFEST = "photos.json"

# Long edge in pixels: the full-size copy, opened on its own, and the thumbnail in a gallery or the
# sidebar. 2000 px is still sharp full-screen on a laptop; quality 80 is where a JPEG of a photo
# stops getting visibly better and only gets bigger.
FULL_PX = 2000
THUMB_PX = 800
JPEG_QUALITY = 80

# A photo further than this from the ring is shown without a stage: taken on the way there, or
# somewhere else entirely.
MAX_OFF_ROUTE_M = 300

# Where two stages meet, a photo is about as close to both: within this much of the nearest, the
# stage it is earliest into wins, so a photo at the start of stage 1 isn't the end of stage 15.
STAGE_TIE_M = 25

# A photo inside a named park, or this close to one, is captioned with the park's name. Phone GPS is
# good to about 5-10 m in the open.
NEAR_PARK_M = 30


# ---- Importing ----------------------------------------------------------------------------------


def _degrees(value, ref):
    """
    An EXIF GPS (degrees, minutes, seconds) triple as signed decimal degrees.
    """

    degrees, minutes, seconds = (float(part) for part in value)
    sign = -1 if ref in ("S", "W") else 1

    return sign * (degrees + minutes / 60 + seconds / 3600)


def photo_metadata(image):
    """
    When and where `image` was taken, from its EXIF: (ISO time or None, (lat, lon) or None).
    """

    exif = image.getexif()
    stamp = exif.get_ifd(ExifTags.IFD.Exif).get(ExifTags.Base.DateTimeOriginal) or exif.get(ExifTags.Base.DateTime)
    taken = datetime.strptime(stamp, "%Y:%m:%d %H:%M:%S").isoformat() if stamp else None

    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    lat, lat_ref = gps.get(ExifTags.GPS.GPSLatitude), gps.get(ExifTags.GPS.GPSLatitudeRef)
    lon, lon_ref = gps.get(ExifTags.GPS.GPSLongitude), gps.get(ExifTags.GPS.GPSLongitudeRef)
    location = (round(_degrees(lat, lat_ref), 5), round(_degrees(lon, lon_ref), 5)) if lat and lon else None

    return taken, location


def save_web_copy(image, path, long_edge):
    """
    Save `image` scaled down to `long_edge` pixels as a JPEG with no camera metadata, returning its size.

    Only the colour profile is carried over: phones shoot in Display P3, and without its profile a
    browser would show the copy duller than the original.
    """

    copy = image.convert("RGB")
    copy.thumbnail((long_edge, long_edge), Image.Resampling.LANCZOS)
    copy.save(
        path,
        "JPEG",
        quality=JPEG_QUALITY,
        optimize=True,
        progressive=True,
        icc_profile=image.info.get("icc_profile"),
    )

    return copy.size


def load_manifest(photo_dir=PHOTO_DIR):
    """
    The imported photos as a list of dicts, in the order they were taken; empty if there are none.
    """

    path = Path(photo_dir) / MANIFEST
    if not path.exists():
        return []

    return json.loads(path.read_text())


def find_originals(source_dir):
    """
    Every photo in `source_dir` or any folder inside it, as a dict of lower-case name to path.

    The copies all go into one flat folder named after the originals, so two originals with the same
    name in different folders (a phone's numbering wraps after IMG_9999) would overwrite each other:
    that raises a `ValueError` naming both rather than quietly losing one.
    """

    originals = {}
    for path in sorted(Path(source_dir).rglob("*")):
        if path.suffix.lower() not in PHOTO_SUFFIXES or not path.is_file():
            continue
        stem = path.stem.lower()
        if stem in originals:
            raise ValueError(f"two photos would both be saved as {stem}.jpg: {originals[stem]} and {path}")
        originals[stem] = path

    return originals


def import_photos(source_dir, photo_dir=PHOTO_DIR):
    """
    Write web copies of every photo in `source_dir` into `photo_dir`, with a `photos.json` describing them.

    Photos can be sorted into folders inside `source_dir` however is convenient: the folders aren't
    used, as each photo's stage comes from where it was taken. Captions and `featured` flags already
    in `photos.json` are kept. Copies of photos no longer in `source_dir` are removed, so taking a
    photo out and re-importing drops it; but finding no photos at all raises a `ValueError` instead
    of removing every copy, since that is more likely the wrong folder than an empty one.
    """

    source_dir, photo_dir = Path(source_dir), Path(photo_dir)
    originals = find_originals(source_dir)
    if not originals:
        raise ValueError(f"no photos found in {source_dir}")
    photo_dir.mkdir(parents=True, exist_ok=True)
    previous = {entry["file"]: entry for entry in load_manifest(photo_dir)}

    entries = []
    for stem, path in originals.items():
        with Image.open(path) as original:
            taken, location = photo_metadata(original)
            image = ImageOps.exif_transpose(original)
            image.info["icc_profile"] = original.info.get("icc_profile")
            width, height = save_web_copy(image, photo_dir / f"{stem}.jpg", FULL_PX)
            save_web_copy(image, photo_dir / f"{stem}_thumb.jpg", THUMB_PX)
        old = previous.get(f"{stem}.jpg", {})
        entries.append(
            {
                "file": f"{stem}.jpg",
                "thumb": f"{stem}_thumb.jpg",
                "width": width,
                "height": height,
                "taken": taken,
                "lat": location[0] if location else None,
                "lon": location[1] if location else None,
                "caption": old.get("caption", ""),
                "featured": old.get("featured", False),
            }
        )

    kept = {name for entry in entries for name in (entry["file"], entry["thumb"])}
    for path in photo_dir.glob("*.jpg"):
        if path.name not in kept:
            path.unlink()

    entries.sort(key=lambda entry: (entry["taken"] is None, entry["taken"] or "", entry["file"]))
    (photo_dir / MANIFEST).write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n")

    return entries


# ---- Placing them on the ring -------------------------------------------------------------------


def _park_at(point, parks_m):
    """
    The name of the named park `point` is in, or failing that the nearest within `NEAR_PARK_M`; else None.

    Inside more than one (a wood traced inside a park), the smallest: it is the more particular place.
    """

    named = parks_m[parks_m["name"].notna()]
    near = named[named.distance(point) <= NEAR_PARK_M]
    if near.empty:
        return None
    inside = near[near.contains(point)]
    if not inside.empty:
        return inside.loc[inside.area.idxmin(), "name"]

    return near.loc[near.distance(point).idxmin(), "name"]


def place_photos(entries, walk):
    """
    Each photo in `entries` with its stage, km into the stage and park added (None where not on the ring).
    """

    placed = []
    for entry in entries:
        place = {"stage": None, "stage_title": None, "km": None, "park": None}
        if entry.get("lat") is not None and entry.get("lon") is not None:
            point = gpd.GeoSeries([Point(entry["lon"], entry["lat"])], crs="EPSG:4326").to_crs(ROUTE_CRS).iloc[0]
            distances = walk.stages.distance(point)
            if distances.min() <= MAX_OFF_ROUTE_M:
                close = walk.stages[distances <= distances.min() + STAGE_TIE_M]
                stage = close.loc[close.geometry.project(point).idxmin()]
                place = {
                    "stage": int(stage["stage"]),
                    "stage_title": f"{stage['from_place']} to {stage['to_place']}",
                    "km": round(stage.geometry.project(point) / 1000, 1),
                    "park": _park_at(point, walk.parks_m),
                }
        placed.append({**entry, **place})

    return placed
