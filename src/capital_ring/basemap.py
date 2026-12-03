"""
The printable maps' background: the interactive map's own Positron, drawn by MapLibre in headless Chrome.

The web page sits on OpenFreeMap's Positron, a vector style. There is no keyless raster version of
it (CARTO's raster Positron now wants an API key and serves "API KEY REQUIRED" tiles without one),
and drawing vector tiles in Python would mean re-implementing the style. So the same MapLibre the
page uses draws the same style in a headless browser, sized to the printable map, and the
screenshot is warped from Web Mercator into the maps' British National Grid.

It is drawn at the size the web page shows a map (about `CSS_WIDTH` CSS pixels across) and scaled
up by the device pixel ratio to the printable map's resolution. So the street names and the amount
of detail are what the web page shows at that extent, only sharper.

Each render is cached under `data/basemap_cache/`, keyed by everything that changes the picture,
so re-rendering a map opens no browser and fetches nothing.
"""

import hashlib
import json
from io import BytesIO
from pathlib import Path

import contextily as ctx
import geopandas as gpd
import numpy as np
from PIL import Image
from shapely.geometry import Point, box

from capital_ring.paths import BASEMAP_CACHE_DIR
from capital_ring.routes import ROUTE_CRS

# The same style and MapLibre build as the interactive page (`web/app.js`, `web/index.html`).
POSITRON_STYLE = "https://tiles.openfreemap.org/styles/positron"
MAPLIBRE_VERSION = "5.6.1"

CREDIT = "Background map: OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors"

# How wide, in CSS pixels, the map is laid out before it is scaled up: about what the interactive
# map's pane is on a laptop, so labels come out the size the page shows them.
CSS_WIDTH = 1000

# Web Mercator's world width in metres, and MapLibre's tile size: together they turn an extent and
# a width in pixels into a zoom.
WORLD_WIDTH_M = 2 * 20_037_508.342789244
TILE_SIZE_PX = 512

# Swiftshader gives headless Chrome WebGL without a GPU.
BROWSER_ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
RENDER_TIMEOUT_MS = 120_000

PAGE = """<!doctype html>
<html><head>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/maplibre-gl@{version}/dist/maplibre-gl.css">
<script src="https://cdn.jsdelivr.net/npm/maplibre-gl@{version}/dist/maplibre-gl.js"></script>
<style>html, body {{ margin: 0; }} #map {{ width: {width}px; height: {height}px; }}</style>
</head><body><div id="map"></div><script>
const map = new maplibregl.Map({{
  container: "map", style: "{style}", center: [{lon}, {lat}], zoom: {zoom},
  attributionControl: false, interactive: false, fadeDuration: 0, maxCanvasSize: [16384, 16384],
}});
map.on("idle", () => {{
  if (!map.areTilesLoaded()) return;
  window.basemapBounds = map.getBounds().toArray();
  window.basemapReady = true;
}});
map.on("error", (event) => {{ window.basemapError = String(event.error?.message ?? event); }});
</script></body></html>
"""


def camera_for(bounds_3857, css_width=CSS_WIDTH):
    """
    The MapLibre camera that shows `bounds_3857` exactly across `css_width`: (lon, lat, zoom, css_height).

    The height follows from the extent's shape, so nothing is cropped or padded.
    """

    west, south, east, north = bounds_3857
    zoom = np.log2(css_width * WORLD_WIDTH_M / (TILE_SIZE_PX * (east - west)))
    css_height = round(css_width * (north - south) / (east - west))
    middle = gpd.GeoSeries([Point((west + east) / 2, (south + north) / 2)], crs="EPSG:3857").to_crs("EPSG:4326")

    return float(middle.x.iloc[0]), float(middle.y.iloc[0]), float(zoom), css_height


def _cache_key(bounds_3857, width_px, css_width):
    """
    A file name stem that changes whenever anything that changes the picture does.
    """

    recipe = {
        "style": POSITRON_STYLE,
        "maplibre": MAPLIBRE_VERSION,
        "bounds": [round(value) for value in bounds_3857],
        "width_px": width_px,
        "css_width": css_width,
    }

    return hashlib.sha256(json.dumps(recipe, sort_keys=True).encode()).hexdigest()[:20]


def _launch(playwright):
    """
    Headless Chrome if it is installed, else Playwright's own Chromium, else a message saying what to do.
    """

    try:
        return playwright.chromium.launch(channel="chrome", args=BROWSER_ARGS)
    except Exception:
        pass
    try:
        return playwright.chromium.launch(args=BROWSER_ARGS)
    except Exception as error:
        raise RuntimeError(
            "The basemap needs Chrome, or Playwright's Chromium (`uv run playwright install chromium`). "
            "Or pass --no-basemap to draw the maps without it."
        ) from error


def screenshot(lon, lat, zoom, css_width, css_height, pixel_ratio):
    """
    Draw Positron with MapLibre at this camera and return (PNG bytes, [[west, south], [east, north]]).

    The one function in the module that opens a browser and touches the network.
    """

    from playwright.sync_api import sync_playwright

    page_html = PAGE.format(
        version=MAPLIBRE_VERSION, style=POSITRON_STYLE, width=css_width, height=css_height, lon=lon, lat=lat, zoom=zoom
    )
    with sync_playwright() as playwright:
        browser = _launch(playwright)
        try:
            page = browser.new_page(
                viewport={"width": css_width, "height": css_height}, device_scale_factor=pixel_ratio
            )
            page.set_content(page_html)
            page.wait_for_function("window.basemapReady || window.basemapError", timeout=RENDER_TIMEOUT_MS)
            error = page.evaluate("window.basemapError")
            if error:
                raise RuntimeError(f"MapLibre could not draw the basemap: {error}")
            png = page.locator("#map").screenshot()
            bounds = page.evaluate("window.basemapBounds")
        finally:
            browser.close()

    return png, bounds


def render_basemap(bounds, width_px, css_width=CSS_WIDTH, cache_dir=BASEMAP_CACHE_DIR):
    """
    Positron covering `bounds` (`ROUTE_CRS`) at `width_px` across, warped into `ROUTE_CRS`: (image, extent).

    `image` is RGBA, and `extent` is in matplotlib's (left, right, bottom, top) order. Served from the
    cache when this exact picture has been drawn before.
    """

    bounds_3857 = tuple(gpd.GeoSeries([box(*bounds)], crs=ROUTE_CRS).to_crs("EPSG:3857").total_bounds)
    cache_dir = Path(cache_dir)
    stem = cache_dir / _cache_key(bounds_3857, width_px, css_width)
    png_path, meta_path = stem.with_suffix(".png"), stem.with_suffix(".json")

    if png_path.exists() and meta_path.exists():
        png, drawn = png_path.read_bytes(), json.loads(meta_path.read_text())
    else:
        lon, lat, zoom, css_height = camera_for(bounds_3857, css_width)
        png, drawn = screenshot(lon, lat, zoom, css_width, css_height, width_px / css_width)
        cache_dir.mkdir(parents=True, exist_ok=True)
        png_path.write_bytes(png)
        meta_path.write_text(json.dumps(drawn))

    image = np.array(Image.open(BytesIO(png)).convert("RGBA"))
    # The bounds MapLibre reports for what it actually drew, rather than the ones asked for.
    (west, south), (east, north) = drawn
    corners = gpd.GeoSeries([Point(west, south), Point(east, north)], crs="EPSG:4326").to_crs("EPSG:3857")
    extent_3857 = (corners.x.iloc[0], corners.x.iloc[1], corners.y.iloc[0], corners.y.iloc[1])

    return ctx.warp_tiles(image, extent_3857, t_crs=ROUTE_CRS)
