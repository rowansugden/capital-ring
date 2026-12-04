# The mapping toolset, and why

A plain account of the geographic tools and data structures this project is built on: what each
piece does, why it was picked, and what else could have done the job. For how the code is laid
out, see [architecture.md](architecture.md); for the detailed reasoning behind particular choices,
see [decisions-log.md](decisions-log.md).

Where an alternative was actually tried here, it says so. The other alternatives are the usual
options for that job, listed so the choice can be revisited.

## The whole thing in one picture

```mermaid
flowchart LR
    osm[("OpenStreetMap")] --> fetch["Overpass + osmnx"]
    fetch --> files[("GeoParquet<br>GeoJSON")]
    files --> analysis["GeoPandas + Shapely<br>in British National Grid"]
    analysis --> print["matplotlib"]
    tiles[("OpenFreeMap<br>vector tiles")] --> chrome["MapLibre in<br>headless Chrome"] --> print
    print --> png[("PNG maps")]
    analysis --> web[("GeoJSON<br>in lat/lon")] --> maplibre["MapLibre GL JS<br>in the browser"]
    tiles --> maplibre
```

Cylinders are data; boxes are software.

In short: everything comes from **OpenStreetMap**. It is fetched with **Overpass** and **osmnx**,
stored as **GeoParquet** and **GeoJSON**, and analysed in Python with **GeoPandas** and
**Shapely**, measured in metres on the **British National Grid**. The printable maps are drawn
with **matplotlib**, and the interactive map with **MapLibre GL JS**. Both sit on the same
**OpenFreeMap Positron** street map.

## The data structures

### Features: a shape plus a row of facts

Everything on the map is a *feature*: a geometry (where it is and what shape) and some attributes
(its name, its OSM tags, its area). The geometry is one of a few kinds:

| Geometry | Used for |
|---|---|
| `Point` | park labels, stage ends, photo positions |
| `LineString` | the route, each stage, rivers drawn as lines, London's edge |
| `Polygon` | a park, a lake, a borough |
| `MultiPolygon` / `MultiLineString` | the same, in several pieces (a park split by a road, a stage with a gap) |

These are the [Simple Features](https://en.wikipedia.org/wiki/Simple_Features) types, the
standard nearly every GIS tool shares, so the same shapes move between Python, files and the
browser without translation.

### A GeoDataFrame: a table of features

In Python a set of features is a **GeoDataFrame**: a pandas table with one geometry column and a
coordinate reference system (CRS) attached. Each park is one row. That means ordinary table
operations (filter by tag, sort by area, group by stage) and spatial ones (clip, union, measure)
work on the same object. `walk.load_walk()` returns a handful of these: the route, the stages, the
parks, water, the boroughs, and the parks along each stage.

### Coordinate systems: three, each for one job

A coordinate system says what the numbers in a geometry mean. Three are used, and data is
converted between them at the edges:

| CRS | Units | Used for | Why |
|---|---|---|---|
| **EPSG:27700**, British National Grid | metres | all analysis, and the printable maps | Lengths and areas come out right: within about 0.02% across London |
| **EPSG:4326**, WGS 84 latitude/longitude | degrees | storage, and everything sent to the browser | What OSM, GPS and GeoJSON use |
| **EPSG:3857**, Web Mercator | metres (sort of) | the basemap tiles | What every web map's tiles are cut in |

The rule is: **measure in British National Grid, store and publish in latitude/longitude.** A
degree of longitude is about 70 km in London but a degree of latitude is 111 km, so measuring
directly in degrees gives nonsense. Web Mercator is no better for measuring: at London's latitude
it stretches every distance by about 60%. `routes.ROUTE_CRS` is the one place the metric CRS is
named.

*Alternatives:* UTM zone 31N (also metres, but London straddles the line between zones 30 and 31);
or measuring on the curved earth directly with pyproj's `Geod`, which is exact but doesn't work
with GeoPandas' clip and union. British National Grid is the obvious choice for a project that
never leaves Great Britain.

### Distance along a line

Ordering parks "in walking order" and saying "a photo 3.2 km into stage 6" both use *linear
referencing*: projecting a point onto a line gives its distance from the line's start
(`geometry.project(point)`). It only works if each stage is a single line pointing the right way,
which is why `routes.py` merges each stage's OSM ways into one line and turns each stage to carry
on from the last.

### Crossed and passed

A park is **crossed** if the route goes inside it, and **passed** if the route comes within 20 m
without entering. The buffer is there because a path along a park's railing is often a metre or two
outside the mapped edge. `routes.features_along_route` does both tests and reports metres inside
each park. Totals are measured against the *union* of crossed parks, so a wood inside a park isn't
counted twice.

## The components

### OpenStreetMap: the only data source

The route, the parks, the water and the borough outlines all come from
[OpenStreetMap](https://www.openstreetmap.org/). The Capital Ring is mapped there as a route
relation with one sub-relation per stage, and parks are whatever is tagged `leisure=park`,
`natural=wood` and so on (`greens.PARKS_TAGS`).

**Why:** it is the one open source that has the route *and* the parks *and* the water, under one
licence (ODbL), with names. A single source means everything lines up.

**Alternatives:**
- *Ordnance Survey Open Greenspace*: an open, consistently classified dataset of public green space
  across Great Britain. More uniform than OSM's tagging, but it has no walking routes, and its
  categories (public park, playing field, cemetery…) don't map one-to-one onto the woods and
  commons the ring goes through.
- *GiGL* (Greenspace Information for Greater London): London's authoritative green-space data, but
  licensed rather than open.
- *Published route guides* (TfL, the Ramblers): maps for walkers, not geometry to analyse.

### Overpass and osmnx: getting the data out of OSM

The [Overpass API](https://wiki.openstreetmap.org/wiki/Overpass_API) answers queries like "the
route relation named Capital Ring and all its ways". [osmnx](https://osmnx.readthedocs.io/) is a
Python library over Overpass; here it is used only to fetch the path network near Abbey Mills and
find a route along it to bridge the closed stretch of Greenway. `overpass.py` adds endpoint
rotation and backoff, because the public Overpass servers are shared and rate-limited.

**Why:** a query by name returns just what's needed (about 400 KB for the route), with no need to
download and process all of England.

**Alternatives:**
- *A Geofabrik extract* (Greater London as one `.osm.pbf` file, roughly 100 MB), read with
  `pyosmium`, `pyrosm` or `quackosm`. No rate limits and fully reproducible, but rebuilding route
  relations from raw OSM is more work than asking Overpass for them. This is the likely way to
  refresh the green spaces without Urban_Green_Spaces' overnight batch (see TODO).
- *osmnx alone*: its feature download builds areas from relations, not routes, so it can't return
  the ring with its stages in order.

### Shapely: geometry operations

[Shapely](https://shapely.readthedocs.io/) is the geometry engine: union, intersection, buffer,
clip, merging lines (`linemerge`), simplifying, measuring length and area, projecting a point onto
a line. It wraps GEOS, the C++ library that PostGIS and QGIS also use.

**Why:** it is the standard in Python; there is no serious alternative at this level.

### GeoPandas: tables of features

[GeoPandas](https://geopandas.org/) holds features as GeoDataFrames (above), reprojects them with
pyproj, and reads and writes the files.

**Why:** the data is small enough to sit in memory (88,000 green features at most; 24,000 parks),
so a database would add setup without making anything faster. It also hands straight to
matplotlib for the printable maps.

**Alternatives:**
- *PostGIS*: a spatial database. The right tool for millions of features, many users, or a live
  server. None of those apply.
- *DuckDB with its spatial extension*: SQL over GeoParquet files with no server. Fast and
  increasingly popular. A reasonable swap if the data grew, but it would replace familiar pandas
  code for no gain at this size.
- *QGIS*: a desktop GIS. Good for exploring, but its work isn't a script someone can re-run.
- *R with `sf`*: the same model in another language.

### GeoParquet and GeoJSON: the files

**GeoParquet** holds the London snapshot (`data/raw/london/`). It is Parquet, the columnar table
format, with a geometry column and its CRS. **GeoJSON** holds the route (`data/raw/routes/`) and
everything sent to the browser (`site/data/`).

**Why GeoParquet for the snapshot:** it is compact and fast. The 88,000 green features are 18 MB as
zstd-compressed GeoParquet, against 38 MB as GeoPackage and 59 MB as GeoJSON. That matters because
the snapshot is committed to git.

**Why GeoJSON for the route and the web:** it is plain text, so the route's diffs are readable and
GitHub previews it as a map. MapLibre reads it natively.

**Alternatives:**
- *Shapefile*: the old default. Several files per layer, column names cut to 10 characters, no
  proper text encoding. Not used anywhere.
- *GeoPackage*: a SQLite database file. Widely supported (QGIS opens it), but larger here, and
  binary, so no better than Parquet in git.
- *FlatGeobuf*: a binary format that a browser can read in parts. Worth it for data much larger
  than this.

### The interactive map's data: send everything once

The browser gets about 4 MB of GeoJSON (about 1 MB gzipped): every named park in London, the
route, water and London's edge, plus `guide.json` with the figures. Choosing a stage downloads
nothing; it changes a *filter* on data already loaded. Each park carries the stages that cross it
as a string like `",3,4,"`, so "the parks on stage 4" is a match on `",4,"` (the commas stop stage
1 matching stage 11). To keep the files small, geometry is simplified to 1 m, rounded to 6 decimal
places (about 10 cm), and unnamed parks are left out.

**Alternatives:**
- *Vector tiles* (PMTiles or MBTiles, made with tippecanoe): the data cut into tiles per zoom
  level, loaded as the map moves. Essential for big data, but needs a build tool and gives up
  the simple "everything is already here" filtering. At 1 MB it isn't needed.
- *TopoJSON*: stores shared boundaries once, so smaller. MapLibre can't read it directly.
- *A server with an API*: query parks per stage on demand. Needs hosting with code running, which
  the project avoids so the site can live on GitHub Pages.

### MapLibre GL JS: the interactive map

[MapLibre GL JS](https://maplibre.org/) draws the interactive map in the browser with WebGL, from
vector data. It is loaded from a CDN, with no build step.

**Why:**
- WebGL draws thousands of park polygons smoothly while panning and zooming.
- Styling and filtering are data-driven expressions, so "shade this stage's parks" is one filter
  change rather than redrawing.
- It draws the OpenFreeMap basemap natively, from vector tiles.
- It is open source with no API key.

**Alternatives:**
- *Leaflet*: simpler, and the most common choice for small web maps. It is built around raster
  tiles, and draws GeoJSON as SVG or canvas, which slows down with this many polygons. It can't
  draw vector basemap tiles without a plugin.
- *OpenLayers*: as capable as MapLibre, with better support for unusual projections, but a larger
  and more verbose API.
- *Mapbox GL JS*: MapLibre's parent. Proprietary licence since version 2, and needs a token.
- *folium* or *plotly* from Python: quick to start, but harder to build a custom sidebar, URLs per
  stage and phone layout around.
- *deck.gl*: excellent for large data visualisation layers, more than this needs.

### OpenFreeMap Positron: the street map underneath

The faded street map under both kinds of map is [OpenFreeMap](https://openfreemap.org/)'s Positron
style: vector tiles from OSM data, styled in pale greys so that coloured data stands out on top.

**Why:** free, no API key, no usage limits for a site this size, and quiet enough that the green
and the crimson route are the loudest things on the page.

**Alternatives:**
- *CARTO's raster Positron*: the original design. **Tried and dropped**: it now needs an API key,
  and without one it serves a tile reading "API KEY REQUIRED" with a normal 200 status.
- *OSM's standard tiles*: busy and colourful, competing with the parks; and their usage policy
  discourages heavy use from apps.
- *MapTiler, Stadia (Stamen styles), Mapbox*: good styles, all need a key and have usage limits.
- *Self-hosting with Protomaps*: one PMTiles file of London on a static host. Fully independent of
  any service, but a large file to build, host and keep up to date.

### matplotlib: the printable maps

The printable maps are drawn with [matplotlib](https://matplotlib.org/) through GeoPandas' `plot`,
in British National Grid, with fonts, title, legend and label placement from `style.py`. Park
names are placed by a small greedy algorithm (`style.label_features`) that nudges them apart so
none is hidden.

**Why:** complete control over every element, output that is the same each run, one command for
all sixteen maps, and the same look as the rest of the author's maps.

**Alternatives:**
- *QGIS print layouts*: excellent cartography and automatic label placement, but laid out by hand
  in a desktop app, and slow to repeat for sixteen maps (PyQGIS can script it, at the cost of a
  QGIS install).
- *cartopy*: matplotlib with map projections built in. Its strength is world and continental maps;
  at the scale of a London stage GeoPandas alone is enough.
- *Screenshots of the web map*: would match the interactive map, but MapLibre's label placement
  drops names that don't fit, and a printable stage map needs every name.

### Playwright and contextily: the street map on the printable maps

matplotlib can't draw vector tiles. So `basemap.py` opens MapLibre with the Positron style in
headless Chrome (driven by [Playwright](https://playwright.dev/python/)), screenshots the area of
each map, and uses [contextily](https://contextily.readthedocs.io/)'s `warp_tiles` to reproject
the image from Web Mercator into British National Grid. Each screenshot is cached in
`data/basemap_cache/`.

**Why:** it gives exactly the web map's look, with no key, from the same style file.

**Alternatives:**
- *contextily fetching raster tiles*: the usual way to put a street map under a matplotlib map.
  **Tried first**; failed on CARTO's key (above), and OpenFreeMap has no raster tiles.
- *Re-implementing the Positron style in Python* to draw the vector tiles with matplotlib: a large
  job, and it would drift from the web map's look.
- *MapLibre Native*, the non-browser renderer: would avoid Chrome, but adds a native build to the
  setup for little gain.
- *No basemap*: still available with `--no-basemap`.

### Pillow: images

[Pillow](https://pillow.readthedocs.io/) shrinks the map PNGs to a 256-colour palette (halving
their size), makes the web copies of photos without their GPS metadata, and draws the site's icon.
Not a geographic tool, but it is the last step for most images in the project.
