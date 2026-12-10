# Capital Ring

The Capital Ring is a 126 km signposted walk round London in fifteen stages. This project maps it
against London's parks, in two forms:

- **An interactive map** of the full route and each stage. It uses the faded Positron street map
  as a background, draws the route in crimson, and shades the parks the path goes through in a
  deep green. A sidebar shows each stage's figures and its parks in walking order.
- **Printable maps**: one overview of the ring, and one zoomed-in page per stage with every park
  on it named. There are CSVs of the same figures alongside.

It grew out of a separate project Urban_Green_Spaces, where the route code and the printable
maps were first written.

For walking the ring, the Inner London Ramblers'
[Capital Ring guides](https://innerlondonramblers.org.uk/ideasforwalks/capital-ring-guides.html)
are probably the most useful resource: they have the most detailed maps and descriptions of each
stage.

## Getting started

```sh
uv sync
uv run render-maps           # outputs/: the printable maps and CSVs
uv run import-photos         # data/raw/photos/: web copies of the photos in photos/ (only after adding some)
uv run build-site            # site/: the interactive map and its photos page
uv run serve-site            # opens it at http://127.0.0.1:8765/
```

The data is already in the repo under `data/raw/`, so nothing needs downloading to get started.

The printable maps sit on the same faded Positron street map as the interactive one. It is drawn
by MapLibre in headless Chrome, so `render-maps` needs Google Chrome installed (or run
`uv run playwright install chromium`) and a network connection the first time. Each background
is cached in `data/basemap_cache/`, so re-rendering is offline. Pass `--no-basemap` to draw the
maps without it.
See [Where the data comes from](#where-the-data-comes-from) to refresh or rebuild it.

## The interactive map

- Choose the full route or a stage from the sidebar, with ‹ and ›, or by clicking a stage on the
  map. The ← and → keys step round the ring, and Esc zooms back out.
- Each stage has its own URL (`#stage-6`), so you can link to one and the back button works.
- The parks a stage goes through are shaded dark green once that stage is selected. On the whole
  ring every park is the same pale green.
- Only named parks are drawn. Unnamed green still counts towards the "in parks" figures.
- "About this map", under the introduction, tells how the project started, with one photo and a
  link to `photos.html`: the photos from the walks, one section per walk, each opening full size.

### Adding photos

Put the camera originals in `photos/` (kept out of git; sort them into folders inside it if you
like) and run `uv run import-photos`, then `uv run build-site`. Two photos with the same file name
in different folders are refused, since their copies would overwrite each other. Each photo gets
a 2000 px copy and an 800 px thumbnail in `data/raw/photos/`, with none of the camera's metadata
(GPS included). Its time and position are read first and kept in `photos.json`, and the site uses them to caption it with its stage, how far in, and the park.
To add a caption of your own, or choose the photo shown in the sidebar, edit `caption` or set
`featured` to `true` in `data/raw/photos/photos.json`. A re-import keeps both.
- Hover over a park on the map to see its name, size, and how far the path runs through it. Hover
  over one in the sidebar list to outline it on the map, and click to zoom to it.
- A faint dashed line marks the edge of Greater London, where the park data stops.

On a phone the map fills the screen. The panel becomes a sheet at the bottom: down, it shows the
stage picker; pull it up, or tap its grip, for the figures, the parks and the rest. Tap a stage on
the map to go to it, and tap a park, on the map or in the list, to outline it and see its details.
- Each stage links to its printable map, if `render-maps` has been run.

The built `site/` folder is static files only, so any static host can serve it as it is.
`serve-site` is just a local server for it.

### Publishing

The site is published on GitHub Pages by `.github/workflows/pages.yml`. Every push to `main` runs
the tests, runs `build-site` from what is in the repo, and deploys `site/`. The workflow fetches
nothing and doesn't re-render the printable maps (that needs Chrome), so after changing them, run
`render-maps` locally and commit `outputs/`. The same goes for photos: run `import-photos` and
commit `data/raw/photos/`.

## Commands

| Command | What it does |
|---|---|
| `import-green-spaces` | Rebuild the London green-space snapshot from per-borough downloads (`--source`, required) |
| `render-maps` | Print the parks along the ring, write the CSVs, and render the overview and stage maps (`--stage N` for one, `--no-stages` for the overview only, `--no-basemap` to leave out the street map) |
| `build-site` | Build the interactive map into `site/` |
| `serve-site` | Serve `site/` on localhost and open a browser |

## Development

```sh
uv run pytest        # ~2 seconds, no network
uv run ruff check
```

See [docs/](docs/) for the reasoning behind the design, and [TODO.md](TODO.md) for what's next.
[docs/toolset.md](docs/toolset.md) is the place to start for the mapping tools and data formats:
what each one does, why it was chosen, and the alternatives.

## Where the data comes from

Everything under `data/raw/` is OpenStreetMap data (© OpenStreetMap contributors, under the
[ODbL](https://www.openstreetmap.org/copyright)), and all of it is committed. A re-fetch gives
today's OSM rather than this copy, so the area and distance figures will shift slightly. If a
refresh goes wrong, `git restore data/raw` puts the committed copy back.

### The route: `data/raw/routes/`

| File | What it holds |
|---|---|
| `capital_ring.geojson` | The full route as one line, from the OSM superroute [relation 10952](https://www.openstreetmap.org/relation/10952), "Capital Ring" |
| `capital_ring_sections.geojson` | The fifteen signposted stages, one line each, in walking order, from the section relations it contains |

Each file comes from one Overpass query by route name, made by `routes.py`. The current copies
were fetched on 25 and 26 September 2026, when this code still lived in Urban_Green_Spaces.

OSM leaves a gap at Abbey Mills, where the Greenway is closed. That gap is bridged along OSM's own
path network: about 1.3 km, recorded as `bridged_m` in the route file. Pass `--leave-gaps` to keep
the break instead.

To fetch the route again, which overwrites both files:

```sh
uv run render-maps --refresh-route      # or build-site --refresh-route
```

The Overpass endpoints are listed in `overpass.py`. Override them with `CAPITAL_RING_OVERPASS_URL`
(comma-separated), and set `CAPITAL_RING_CONTACT` to add an email or URL to the User-Agent.

### London's green spaces, water and boroughs: `data/raw/london/`

| File | What it holds |
|---|---|
| `green_spaces.parquet` | Every green feature in Greater London, from a tag set wider than the parks used here. It is narrowed to `PARKS_TAGS` (in `greens.py`) on read, so changing the tag set needs no re-import |
| `water.parquet`, `waterway.parquet` | Rivers and canals, as areas and as lines |
| `boroughs.parquet` | The 33 borough outlines (32 boroughs plus the City) |
| `source.json` | Where the snapshot came from, the boroughs it covers, how fresh the OSM data is, and when it was imported |

These files were combined from the Urban_Green_Spaces project's per-borough downloads, made with OSM
data up to 28 September 2026. For each borough, that project geocodes the boundary with osmnx. It
then makes two Overpass queries, one for its widest green tag set and one for `water`/`waterway` =
`river`/`canal`, and saves four files: `boundary`, `green_spaces`, `water` and `waterway`.
`import-green-spaces` reads the 33 borough folders and combines them. Features that appear in two
boroughs are unioned back into one, stray OSM nodes are dropped, and only the columns used here are
kept.

To rebuild it with fresh data, download the 33 boroughs again and import them. Urban_Green_Spaces
did the download as an overnight batch, because Overpass is rate-limited. Then:

```sh
uv run import-green-spaces --source path/to/london_boroughs
```

`--source` is a folder with one sub-folder per borough, each holding the four files as GeoParquet or
GeoJSON. A `place.json` with `{"place": "Camden, London"}` gives the borough its name; without one,
the folder name is used.
