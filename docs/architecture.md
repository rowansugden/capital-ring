# Architecture

## The flow

```mermaid
flowchart TD
    boroughs["Per-borough downloads<br>(--source, rarely)"] --> import(["import-green-spaces"])
    import --> london[("data/raw/london/*.parquet<br>in git")]
    osm["OSM relation 'Capital Ring'<br>via Overpass"] -->|first use| routes[("data/raw/routes/*.geojson<br>in git")]
    london & routes --> walk["walk.load_walk()<br>route, stages, parks,<br>parks along each stage"]
    walk --> render(["render-maps"]) & build(["build-site"])
    tiles["OpenFreeMap Positron<br>via headless Chrome"] --> cache[("data/basemap_cache/")] --> render
    render --> outputs[("outputs/<br>PNGs, CSVs")]
    outputs -.->|rendered PNGs| build
    web["src/capital_ring/web/<br>page, CSS, JS"] --> build
    originals["photos/<br>camera originals"] --> importp(["import-photos"])
    importp --> photos[("data/raw/photos/<br>web copies, in git")] --> build
    build --> site[("site/<br>page + data/*.geojson")]
    site --> serve(["serve-site"])
    site -->|on push to main| pages(["pages.yml<br>GitHub Pages"])
```

Rounded boxes are commands; cylinders are files on disk.

## Modules (`src/capital_ring/`)

- `paths.py` — where everything lives. `data/raw/` is precious (not regenerable byte for byte), so
  it is tracked in git. `outputs/` and `site/` are rebuilt by a command; `outputs/` is tracked
  anyway so the maps show on GitHub, and `site/` is ignored.
- `overpass.py` — the Overpass client: endpoint list, rotation on failure, exponential backoff,
  identifying User-Agent and Referer, osmnx's rate-limit polling switched off. Cut down from
  Urban_Green_Spaces' `fetch.py` to the two calls routes need (`overpass_query`, `fetch_network`).
  Override endpoints with `CAPITAL_RING_OVERPASS_URL`; add a contact with `CAPITAL_RING_CONTACT`.
- `routes.py` — moved unchanged from Urban_Green_Spaces: fetching a route relation and its section
  relations, orienting the sections end to end, bridging the closed Greenway at Abbey Mills along
  OSM's own paths, and `features_along_route`, the join that says which features a line crosses or
  passes and where.
- `greens.py` — the London snapshot. `import_snapshot` reads per-borough downloads (four files
  each, GeoParquet or GeoJSON), unions features duplicated across boroughs, drops stray nodes, keeps
  a handful of columns, and writes four combined files plus `source.json`. `load_parks` narrows to
  `PARKS_TAGS` *on read*.
- `walk.py` — `load_walk` loads everything once and runs the slow join per stage; the rest turns it
  into tables (`stage_tables`, `park_table`, `ring_summary`, `km_in_parks`).
- `basemap.py` — the printable maps' street map: OpenFreeMap's Positron, drawn by MapLibre in headless
  Chrome (Playwright) at the map's extent and pixel size, warped from Web Mercator into British
  National Grid, and cached in `data/basemap_cache/`. `screenshot` is the only part that opens a
  browser.
- `style.py` — the printable maps' look: fonts, greys, title and legend helpers, save settings,
  `plot_route`, and `label_features` (park names nudged apart so none is hidden). Copied in from a
  shared styling package so the project has no dependency outside itself.
- `maps.py` — the printable maps, styled through `style.py`, over the faded
  basemap. Water, London's outline and the fade match the web map. Also the single source
  of the colours, which `site.py` passes to the browser.
- `photos.py` — the photos from the walks. `import_photos` makes a full-size copy and a thumbnail
  of each original (found in `photos/` or any folder inside it, written flat), upright and with no EXIF, after reading its time and GPS into `photos.json`
  (which also holds hand-written captions and the `featured` flag, kept across re-imports).
  `place_photos` matches a photo's position to the nearest stage within 300 m, how far into it,
  and the named park it is in or beside.
- `site.py` — the interactive map's data. Writes `site/data/*.geojson`, `guide.json` and
  `photos.json` (placed, without coordinates), copies in the pages (`web/`), any rendered PNGs and
  the photos.
- `icon.py` — the home-screen icon and favicon: a ring-topped fingerpost with two arms (a walker and
  a tree). Drawn with Pillow at build time in each size the pages and `web/manifest.webmanifest`
  name, so no image files are kept for it. Two colourways, picked by `ICON_STYLE`.
- `web/` — `index.html`, `app.css`, `app.js`: MapLibre GL from a CDN, no build step. The photos
  page is separate: `photos.html`, `photos.css` (on top of `app.css`) and `photos.js`. At 760 px wide
  or less the page switches to a phone layout: a full-screen map with the panel as a bottom sheet.
  All of that CSS is in the one media query at the end of `app.css`. Touch is told from mouse per
  event (`isTouch()`, from the last `pointerdown`), and with a finger a tap does what hover does
  with a mouse.
- `cli/` — one module per command.

## The interactive map's data

Everything is sent once and never refetched; choosing a stage is a filter change in the browser.

| File | What | Notes |
|---|---|---|
| `parks.geojson` | every *named* park in London, clipped to its outline (unnamed ones are left off the map but still count in the figures) | 1 m simplified, 6 dp; `crossed`/`passed` are `",3,4,"` strings of stage numbers |
| `labels.geojson` | one point per named park on the walk | placed in Python, so a park in pieces is named once |
| `ring.geojson`, `stages.geojson`, `ends.geojson` | the route | ends are two per stage, since `from`/`to` names don't always agree |
| `water.geojson`, `waterway.geojson` | context, always shown | no borough lines on either kind of map |
| `outline.geojson` | Greater London's edge, where the park data stops | one line, 10 m simplified |
| `guide.json` | figures, park lists, colours, provenance | the sidebar is drawn entirely from this |

About 4 MB raw, about 1 MB gzipped (`serve-site` gzips; static hosts generally do).

## Testing

`uv run pytest` — about 100 tests in ~4 s, no network (a socket guard fails any test that tries).
`tests/conftest.py` builds a two-stage synthetic walk in metres, with a wood inside a park, a garden
only passed, and an unnamed scrap — enough for the tables, the maps and the whole site build. An
autouse fixture swaps `maps.render_basemap` for a flat black image and records each call, so no test
opens a browser. Black, so the fade shows up as mid-grey. `test_basemap.py` replaces
`basemap.screenshot` instead, to test the camera maths and the cache.

Deliberately untested: the browser half (`web/app.js`), which was checked by driving it headless in
Chrome by hand; and pixel output of the maps (asserting the recipe — title, key, each name written
once, no figure left open — instead).
