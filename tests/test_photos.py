"""
Tests for the photos: the web copies made from camera originals, and placing each photo on the ring.

The originals are tiny synthetic JPEGs carrying the EXIF a phone writes — orientation, time, GPS — so
what matters can be asserted: the copies are upright and carry none of it, and the time and place
are read from it first.
"""

import json

import geopandas as gpd
import pytest
from PIL import ExifTags, Image
from shapely.geometry import Point

from capital_ring.cli import import_photos as import_photos_cli
from capital_ring.photos import import_photos, load_manifest, place_photos
from capital_ring.routes import ROUTE_CRS
from capital_ring.site import build_site


def _dms(value):
    """
    Decimal degrees as the (degrees, minutes, seconds) triple EXIF stores.
    """

    degrees = int(value)
    minutes = int((value - degrees) * 60)
    seconds = round((value - degrees - minutes / 60) * 3600, 4)

    return (float(degrees), float(minutes), seconds)


def _write_photo(path, size=(400, 300), orientation=1, taken="2026:09:26 14:20:50", location=None):
    """
    Save a plain JPEG with a phone's EXIF: camera model, orientation, time taken and, if given, GPS.
    """

    exif = Image.Exif()
    exif[ExifTags.Base.Model] = "TestPhone"
    exif[ExifTags.Base.Orientation] = orientation
    exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] = taken
    if location:
        lat, lon = location
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
        gps[ExifTags.GPS.GPSLatitudeRef] = "N" if lat >= 0 else "S"
        gps[ExifTags.GPS.GPSLatitude] = _dms(abs(lat))
        gps[ExifTags.GPS.GPSLongitudeRef] = "E" if lon >= 0 else "W"
        gps[ExifTags.GPS.GPSLongitude] = _dms(abs(lon))
    Image.new("RGB", size, (40, 120, 60)).save(path, exif=exif)


def _lat_lon(x, y):
    """
    A point given in the test walk's metres, as (lat, lon).
    """

    point = gpd.GeoSeries([Point(x, y)], crs=ROUTE_CRS).to_crs("EPSG:4326").iloc[0]

    return point.y, point.x


@pytest.fixture
def originals(tmp_path):
    """
    A folder of two originals: a portrait taken on its side with GPS, and a landscape without.
    """

    folder = tmp_path / "originals"
    folder.mkdir()
    _write_photo(folder / "IMG_0002.JPEG", taken="2026:09:26 15:00:00")
    _write_photo(
        folder / "IMG_0001.jpeg", size=(4000, 3000), orientation=6, location=(51.49436, -0.0629)
    )
    (folder / "notes.txt").write_text("not a photo")

    return folder


def test_import_writes_upright_scaled_copies_with_no_camera_metadata(originals, tmp_path):
    """
    A sideways 4000 x 3000 original becomes a 1500 x 2000 copy and an 800 px thumbnail, with no EXIF.
    """

    out = tmp_path / "photos"
    import_photos(originals, out)

    with Image.open(out / "img_0001.jpg") as full, Image.open(out / "img_0001_thumb.jpg") as thumb:
        assert full.size == (1500, 2000)
        assert thumb.size == (600, 800)
        assert len(full.getexif()) == 0
        assert len(thumb.getexif()) == 0
    assert b"TestPhone" not in (out / "img_0001.jpg").read_bytes()
    assert sorted(path.name for path in out.iterdir()) == [
        "img_0001.jpg",
        "img_0001_thumb.jpg",
        "img_0002.jpg",
        "img_0002_thumb.jpg",
        "photos.json",
    ]


def test_import_records_when_and_where_in_the_order_taken(originals, tmp_path):
    """
    The time and GPS read before the metadata is dropped are in `photos.json`, earliest first.
    """

    entries = import_photos(originals, tmp_path / "photos")

    assert [entry["file"] for entry in entries] == ["img_0001.jpg", "img_0002.jpg"]
    assert entries[0]["taken"] == "2026-09-26T14:20:50"
    assert entries[0]["lat"] == pytest.approx(51.49436, abs=1e-5)
    assert entries[0]["lon"] == pytest.approx(-0.0629, abs=1e-5)
    assert entries[1]["lat"] is None
    assert load_manifest(tmp_path / "photos") == entries


def test_reimport_keeps_captions_and_drops_photos_taken_out(originals, tmp_path):
    """
    A caption written into `photos.json` survives a re-import; a deleted original's copies go.
    """

    out = tmp_path / "photos"
    entries = import_photos(originals, out)
    entries[0]["caption"] = "The signpost at the start"
    entries[0]["featured"] = True
    (out / "photos.json").write_text(json.dumps(entries))
    (originals / "IMG_0002.JPEG").unlink()

    entries = import_photos(originals, out)

    assert [entry["file"] for entry in entries] == ["img_0001.jpg"]
    assert entries[0]["caption"] == "The signpost at the start"
    assert entries[0]["featured"] is True
    assert not (out / "img_0002.jpg").exists()


def test_import_finds_photos_in_folders_and_writes_them_flat(originals, tmp_path):
    """
    Originals sorted into folders inside the source are imported, and their copies all go in one folder.
    """

    (originals / "stage 3").mkdir()
    _write_photo(originals / "stage 3" / "IMG_0003.jpeg")
    out = tmp_path / "photos"

    entries = import_photos(originals, out)

    assert sorted(entry["file"] for entry in entries) == ["img_0001.jpg", "img_0002.jpg", "img_0003.jpg"]
    assert (out / "img_0003.jpg").exists()
    assert (out / "img_0003_thumb.jpg").exists()


def test_import_refuses_two_photos_with_the_same_name(originals, tmp_path):
    """
    The same file name in two folders is an error, and nothing already imported is touched.
    """

    out = tmp_path / "photos"
    import_photos(originals, out)
    before = (out / "photos.json").read_text()
    (originals / "stage 3").mkdir()
    _write_photo(originals / "stage 3" / "IMG_0001.JPG")

    with pytest.raises(ValueError, match="img_0001.jpg"):
        import_photos(originals, out)

    assert (out / "photos.json").read_text() == before


def test_import_from_a_folder_with_no_photos_keeps_the_copies(originals, tmp_path):
    """
    Pointing the import at a folder with no photos raises, rather than removing every existing copy.
    """

    out = tmp_path / "photos"
    import_photos(originals, out)
    empty = tmp_path / "empty"
    empty.mkdir()

    with pytest.raises(ValueError, match="no photos"):
        import_photos(empty, out)

    assert len(load_manifest(out)) == 2
    assert (out / "img_0001.jpg").exists()


def test_place_photos_gives_the_stage_distance_and_smallest_park(walk):
    """
    A photo 300 m into stage 1, inside both Alpha Park and the Beta Wood within it, is at Beta Wood.
    """

    lat, lon = _lat_lon(530300, 180010)
    (placed,) = place_photos([{"file": "a.jpg", "lat": lat, "lon": lon}], walk)

    assert placed["stage"] == 1
    assert placed["stage_title"] == "West End to Corner"
    assert placed["km"] == 0.3
    assert placed["park"] == "Beta Wood"


def test_place_photos_leaves_a_photo_off_the_ring_unplaced(walk):
    """
    A photo kilometres from the ring, or with no location, gets no stage.
    """

    lat, lon = _lat_lon(533050, 183050)
    entries = [{"file": "a.jpg", "lat": lat, "lon": lon}, {"file": "b.jpg", "lat": None, "lon": None}]
    placed = place_photos(entries, walk)

    assert [photo["stage"] for photo in placed] == [None, None]


def test_place_photos_puts_a_photo_where_stages_meet_at_the_start_of_the_next(walk):
    """
    At the corner where stage 1 ends and stage 2 begins, it is the start of stage 2, not 1 km into stage 1.

    Found on the real ring: the signpost at Woolwich, where stage 15 ends and stage 1 starts, came out
    as the end of stage 15.
    """

    lat, lon = _lat_lon(530998, 180001)  # a metre nearer stage 1 than stage 2
    (placed,) = place_photos([{"file": "a.jpg", "lat": lat, "lon": lon}], walk)

    assert placed["stage"] == 2
    assert placed["km"] == 0.0


def test_import_photos_command_rejects_a_missing_folder(tmp_path):
    """
    A `--source` that doesn't exist is a usage error, exit status 2.
    """

    with pytest.raises(SystemExit) as exit:
        import_photos_cli.main(["--source", str(tmp_path / "nowhere"), "--photo-dir", str(tmp_path / "out")])

    assert exit.value.code == 2


def test_import_photos_command_writes_the_copies(originals, tmp_path, capsys):
    """
    The command writes the copies and reports how many photos had a location.
    """

    out = tmp_path / "out"

    assert import_photos_cli.main(["--source", str(originals), "--photo-dir", str(out)]) == 0
    assert (out / "photos.json").exists()
    assert "2 photos (1 with a location)" in capsys.readouterr().out


def test_import_photos_command_reports_a_name_clash(originals, tmp_path, capsys):
    """
    Two photos with the same name exit with status 1 and say which files clash.
    """

    (originals / "sub").mkdir()
    _write_photo(originals / "sub" / "IMG_0002.jpeg")

    assert import_photos_cli.main(["--source", str(originals), "--photo-dir", str(tmp_path / "out")]) == 1
    assert "nothing was changed" in capsys.readouterr().err


def test_build_site_publishes_the_photos_placed_but_without_coordinates(walk, tmp_path):
    """
    The site gets the copies and a `photos.json` with each photo's stage, and no latitude or longitude.
    """

    originals = tmp_path / "originals"
    originals.mkdir()
    lat, lon = _lat_lon(530300, 180010)
    _write_photo(originals / "IMG_0001.jpeg", location=(lat, lon))
    import_photos(originals, tmp_path / "photos")

    site = tmp_path / "site"
    build_site(walk, site_dir=site, maps_dir=tmp_path / "no_maps", photo_dir=tmp_path / "photos")
    (photo,) = json.loads((site / "data" / "photos.json").read_text())

    assert (site / "photos" / "img_0001.jpg").exists()
    assert (site / "photos" / "img_0001_thumb.jpg").exists()
    assert (site / "photos.html").exists()
    assert photo["stage"] == 1
    assert "lat" not in photo and "lon" not in photo


def test_build_site_with_no_photos_writes_an_empty_list(walk, tmp_path):
    """
    With nothing imported, `photos.json` is an empty list and there is no photos folder.
    """

    site = tmp_path / "site"
    build_site(walk, site_dir=site, maps_dir=tmp_path / "no_maps", photo_dir=tmp_path / "no_photos")

    assert json.loads((site / "data" / "photos.json").read_text()) == []
    assert not (site / "photos").exists()
