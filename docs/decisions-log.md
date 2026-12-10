# Decisions log

## 2026-12-10 — Photos can sit in folders; an import that finds none changes nothing

The originals in `photos/` were sorted into one folder per walk (`stage1&2/`, `stage 3/`).
`import_photos` only looked at files directly inside `photos/`, so it found no photos. It then
treated every existing web copy as one whose original had been taken out: it deleted them all and
wrote an empty `photos.json`. That lost the one hand-set `featured` flag. The manifest was restored
from git.

Now the import searches folders inside `photos/` as well, and writes every copy into the one flat
`data/raw/photos/` as before. The folder names aren't used, because a photo's stage comes from its
GPS. Two guards came with the change:

- **A name used twice is an error.** Copies are named after the original, and a phone's numbering
  wraps after IMG_9999 (`stage 3/` already has IMG_0005 next to IMG_99xx). So two originals in
  different folders could share a name, and one copy would quietly overwrite the other. The import
  stops and names both files instead.
- **Finding no photos is an error, not "remove them all".** An empty result is much more likely
  to mean the wrong folder than that every photo was meant to go. Taking out some photos still
  removes their copies as before.

## 2026-12-03 — A home-screen icon, simplified and drawn in code; the site opens as an app

So the site can be saved to an iPhone's home screen with a proper icon, the pages link an
`apple-touch-icon.png` (180 px, which is what iOS uses), a favicon, and a web manifest naming 192
and 512 px icons for Android.

The design is a fingerpost with a ring on top, which nods to the Capital Ring. It started as a fuller
illustration (`app_icon.png`, five arms with a symbol each, drawn in 3D). Shrunk to 60 px, as it
appears on a home screen, the arms and symbols blurred together. The site uses a flat redrawing
of it instead, with two large arms (a walker and a tree) and a big ring, which still reads at 16 px.
A first try at a Big Ben in a ring of arrows, after the route's own waymarks, was dropped for it.

`icon.py` draws it with Pillow on a unit square at 2048 px, then shrinks it to each size, so no
image files sit in git and a tweak is a change to a few numbers. It has two colourways:
`"sky"` (in use: a blue gradient, dark green post, cream edging) and `"waymark"` (the whole sign in
white on green). `ICON_STYLE` picks between them. The icons have no transparency, which iOS would
fill with black, and the background runs to the edges because the OS rounds the corners itself.
The arms reach close to the sides, so the manifest doesn't mark the icons as `maskable`: Android's
circular crop would clip the arrow points.

The manifest sets `"display": "standalone"`, so the saved site opens full-screen without Safari's
toolbars. That is safe because the phone layout already pads for the safe-area insets and the
photos page has its own link back to the map. Printable maps open in a new tab, which iOS shows as
a sheet over the app. To keep Safari's toolbars, change `display` to `"browser"`.

## 2026-12-03 — The photos page couldn't scroll on a phone

The photos page loads `app.css` for the fonts and colours. On phones that stylesheet also sets
`html, body { overflow: hidden; overscroll-behavior: none; }`, which pins the map page so the map
fills the screen and the panel slides over it. The photos page inherited the lock: on an iPhone it
was 3,660 px tall in a 659 px screen and wouldn't move. `photos.css`, loaded only by `photos.html`,
now sets both back, so the map page keeps its lock. The viewer is also `100dvh` rather than `100vh`,
which on iPhone runs under Safari's toolbar.

Checked by swiping in an emulated iPhone 15 in Chrome (0 px before, 435 px after). Any new phone rule
in `app.css` that isn't scoped to the map's elements will reach the photos page in the same way.

## 2026-12-03 — Published on GitHub Pages, built by a workflow rather than committed

The site is static, so any static host would do. GitHub Pages is free for a public repo and sits
beside the code. `site/` stays out of git: a workflow builds it on every push to `main` and deploys
the result, so the published site can't drift from the code that made it.

The build uses only what is committed (`data/raw/`, `outputs/`, `data/raw/photos/`), which is what
making the project self-contained was for. It was checked by building from a fresh clone. The
printable maps are *not* rendered in the workflow: that needs Chrome and the basemap tiles, and
takes minutes, while `build-site` only copies the committed PNGs. The tests run before the build,
so a red suite stops a deploy.

The pages use relative paths only, so they work under the project's `/capital-ring/` path as
well as at a domain's root.

## 2026-12-03 — Self-contained: the map style copied in, not installed from ../House_Style

`house_style` was an editable path dependency on `../House_Style`, a folder beside this one on one
machine. A fresh clone of the repo could not be installed, so nothing could build the site from
GitHub (a Pages workflow included).

**Copied, not vendored whole.** `style.py` holds only what the maps use: the font list, the title
and legend greys and sizes, `style_title`, `style_legend`, `center_title_on_content`, the save
settings, the route colour and `plot_route`, the waterway width, and `label_features` with its
placement helpers. About half the package; `plot_water`, `plot_boundary` and their constants
weren't used (`maps.py` has its own water). The code is unchanged, so the look is too: re-rendering
the overview and stage 1 gave pixel-identical PNGs and byte-identical CSVs.

The cost is that a change to the shared style no longer reaches these maps on its own. That is the
point — they look the same until this project decides otherwise.

## 2026-12-03 — Photos from the walks: web copies in git, placed on the ring from their GPS

The photos from stage 1 were nine 12-megapixel iPhone originals, 38 MB in all, each carrying the
phone's EXIF: model, time and GPS position.

**Originals stay out of git; web copies go in.** `import-photos` writes a 2000 px copy (for the
full-screen viewer) and an 800 px thumbnail of each at JPEG quality 80, 6.7 MB for the nine. The
copies are written without EXIF, so nothing about the phone or its position travels with the
image. Only the colour profile is kept: iPhones shoot in Display P3, and a copy without its profile
looks noticeably duller in a browser. The orientation tag is applied to the pixels first, since
without EXIF a portrait photo would otherwise come out on its side.

**Positions are used, then left behind.** Time and GPS are read into `data/raw/photos/photos.json`
before the metadata is dropped, so `build-site` can place each photo: its stage (nearest within
300 m), its distance into the stage, and the named park it is in (the smallest, when a wood sits
inside a park) or within 30 m of. The site's `photos.json` carries those, not the coordinates. The
positions in the committed manifest are all on the public route.

**Where stages meet, the next one wins.** A photo at the signpost at Woolwich came out as "6.1 km
into stage 15" rather than "the start of stage 1": the two stages touch there, and stage 15 was a
metre nearer. Among stages within 25 m of the nearest, the one the photo is earliest into is
chosen. Regression test: `test_place_photos_puts_a_photo_where_stages_meet_at_the_start_of_the_next`.

**Both a photo with the story and a page of them.** The sidebar's "About this map" shows the
`featured` photo (the selfie at the signpost at the start, left off the photos page so it is not
shown twice) and links to `photos.html`, a grid with one section per walk (its date and the stages
it covered) and a full-screen viewer. Grouping by date and stage, rather than a hand-written page,
means photos from later walks slot in by re-running two commands.

## 2026-12-03 — The map PNGs are saved with 256 colours

With `outputs/` going into git, the 16 PNGs (41 MB, full RGBA) were worth shrinking before the
first commit, because every version of a binary stays in the history. Compared on a stage map and
the overview:

| | Stage 12 | Overview |
|---|---|---|
| matplotlib's RGBA | 2.9 MB | 9.8 MB |
| RGB, optimised (lossless) | 2.5 MB | 8.7 MB |
| 256-colour palette | 1.5 MB | 4.4 MB |
| JPEG, quality 90 | 0.6 MB | 2.5 MB |

**256 colours, no dithering.** The maps are flat fills, lines and text, so a palette loses nothing
visible: crops of the overview's faded street map and its green ramp showed no banding. Dithering
would speckle the flat fills and make the files bigger. JPEG is smaller still, but it fringes
text and thin lines, which is most of what a map is. The alpha channel was always fully opaque;
`reduce_colours` flattens onto white anyway, so a transparent pixel can't come out black.

`save_png` in `maps.py` does it for both the stage maps and the overview, keeping the dpi in the
file. The existing PNGs were converted in place with the same function rather than re-rendered,
so nothing else in them changed. Total: 41 MB to 21 MB.

## 2026-12-03 — What goes to GitHub: outputs/ yes, site/ no, and no home directory in source.json

Before the first push, the repo was checked for anything private. Nothing secret was found; two
choices came out of it.

**`outputs/` is tracked, `site/` is not.** The printable maps are the project's most useful result,
and tracking them lets anyone see them on GitHub without installing anything. `site/` is a build
product: everything in it comes from the code, `data/raw/` and `outputs/` (its `maps/` folder is a
straight copy of `outputs/`), so tracking it would store the same ~40 MB of PNGs twice. Deploying
the site means running `build-site` wherever it is published.

**`source.json` records `source_dir` relative to the project.** It was the resolved absolute path,
which put the machine's username into a committed file. The relative form
(`../Urban_Green_Spaces/data/raw/london_boroughs`) still says where the snapshot came from.

## 2026-12-03 — A phone layout that leaves the desktop site exactly as it was

On an iPhone the desktop layout was squeezed: the map got the top 55% and the panel the bottom
45%, a four-line title covered a third of the map, and everything shown on hover (a park's
details, its outline) was out of reach of a finger. It needed rearranging for phones, without
touching the desktop site.

**Kept apart from the desktop.** Every layout rule for phones is in one `@media (max-width: 760px)`
block at the end of `app.css`. JavaScript that differs asks `phone.matches`. Touch behaviour keys
off what the last press was made with (`pointerdown`'s `pointerType`), not the screen size, so a
touchscreen laptop or an iPad with a trackpad behaves right press by press. It also catches the
mouse events browsers make up after a tap, which had left a stale tooltip behind. The desktop was
checked by screenshotting five states (full route, a stage, a park row hovered, a map tooltip, the
full page) before and after, and diffing them pixel by pixel.

**What the phone gets.**
- The map fills the screen. The panel is a bottom sheet resting on its grip and the stage picker.
  The resting height, `--peek`, is measured rather than fixed, so it follows the phone's text size.
  The sheet pulls up by its grip, and drops when a stage or park is chosen or the map is tapped.
- The title wraps to at most two lines.
- MapLibre's + and − buttons go (pinch zooms), its attribution folds into an ⓘ, and the scale
  rides above the sheet.
- Fitting the map to a stage or park allows for the title and the sheet. The whole-ring view
  skips the desktop's extra zoom-out, since the ring is small enough on a phone already.
- A tap on a park outlines it and shows its details in a card above the sheet, until the next tap.
  A tap within 12 px of a stage or park counts, because a fingertip is less exact than a cursor.
- 16 px text in the stage picker, since iOS zooms the page into anything smaller when it's tapped.

**Two gotchas, for next time.**
- `attributionControl: true` is not the same as leaving the option out. MapLibre sets the control
  up differently, and that moved where a park label landed on the desktop map. The desktop now
  passes nothing.
- MapLibre's label placement varies slightly between page loads. One run in four put "Spankers
  Hill Wood" differently with no code change. A pixel diff of the map needs a repeat run before a
  difference is believed.

## 2026-12-03 — Printable maps on the web map's faded Positron, drawn by MapLibre in headless Chrome

The printable maps now sit on the same street map as the interactive one, faded halfway to white.
This departs from the house style's plain white page, and stays in this project for now (see
TODO).

**Why a browser, not tiles.** The first attempt used contextily with CARTO's raster Positron, the
design OpenFreeMap's vector Positron is based on. CARTO now needs an API key. Without one it
answers every tile, at every zoom, with a normal 200 PNG reading "API KEY REQUIRED", so a status
check passes and only looking at the render shows it. xyzservices' provider entry already lists a
key. OpenFreeMap, which the web page uses, has no raster tiles, and drawing its vector tiles in
Python would mean re-implementing the style. So `basemap.py` loads the same MapLibre build and
style the page uses in headless Chrome (Playwright, swiftshader for WebGL), screenshots it, and
warps it into British National Grid (`contextily.warp_tiles`). The result is the web map's exact
look, with no key. The cost is that `render-maps` needs Chrome or Playwright's Chromium, and a full
render takes about two minutes the first time. Renders are cached, keyed on style, MapLibre
version, extent and size.

**Sizing.** The map is laid out at `CSS_WIDTH` (1000) CSS pixels across, the web page's map pane
on a laptop, and scaled to the printable map's pixel width by the device pixel ratio. So it shows
the same amount of detail and the same label sizes as the page does at that extent, only sharper.
The overview, saved at 300 dpi, comes out at a ratio of about 4.6, which needs MapLibre's
`maxCanvasSize` raised past its 4096 default.

**What changed with it.** Water uses the web map's softer `#3f6fb5`, part-transparent, instead of
the house style's pure blue: on a street map pure blue is the loudest thing on the page. London's
edge is the web map's faint dashed line, keyed as "Edge of the park data", where it used to be a
pale grey line that would now read as a road. The stage maps lose their borough lines, because
the street map now says where you are. The fade, the water colour and the outline colour live in
`maps.py`, and the page gets them through `guide.json`, so the two kinds of map can't drift apart.
`--no-basemap` draws without the street map, for working offline.

## 2026-12-03 — Web map: named parks only, dark green for the selected stage, London's edge drawn

These settled over a few rounds of trying things in the browser. What was tried matters as much
as what stayed.

**Named parks only.** 86% of the 24,197 parks in the snapshot have no name: verges, corners and
scraps of grass. `site.parks_layer` sends only the named ones. That cuts `parks.geojson` from
11.9 MB to 2.3 MB and the whole site from about 14 MB to about 4 MB (1 MB gzipped). Sending them
all, with no tooltip for the unnamed ones, was tried and made panning and hovering noticeably
laggy. Only the site changes: the figures, the CSVs and the printable maps still use every park,
so "km in parks" counts unnamed green the path crosses.

**Dark green only for the selected stage.** On the whole-ring view every park the ring crossed was
dark green, a band round London that said little about any one stage. Now no park is dark until a
stage is chosen. Shading a stage's parks while the mouse was over it was tried and dropped: it
re-filtered the park layer on every hover change, which lagged. The empty filter has to be
`["boolean", false]`. `["==", 1, 0]` reads as MapLibre's legacy filter syntax and is rejected
(string expected), and the error leaves the previous filter in place.

**Black outlines only from the sidebar.** A park is outlined while its row in the sidebar's park
list is hovered. Hovering it on the map shows its tooltip but no outline.

**London's edge, faint and dashed.** Green stops at the Greater London boundary because that is
where the data stops, which looked like an absence of parks rather than of data.
`outline.geojson`, the dissolved borough outline as one line simplified to 10 m (40 KB), marks it.
The key labels it "Edge of the park data".

**Fixed fade and fill, and the title on a label.** The "Background fade" and "Green fill"
sliders are gone. The settings that looked right are constants in `app.js`: `BASEMAP_FADE`
0.5 and `GREEN_OPACITY` 0.75, with the selected stage's parks at 0.85. The map title sat straight
on central London, the busiest part of the map, with only a white text-shadow, and was hard to
read on load. Rather than change the map, it now sits on a near-opaque paper label with a light
blur behind it. A saved PNG is the map canvas alone, so the label doesn't appear in it.

**No "Underneath" section.** Positron is the only background now. Bright, Liberty, OSM standard
and plain paper are gone, and so are the "Park names" and "Other green space" checkboxes: both are
always drawn. If OpenFreeMap can't be reached, the map falls back to plain paper rather than
failing to load. The sidebar's note on the 1,279 m bridged at Abbey Mills is gone too. The README
and `render-maps`' printed report still mention it, and `guide.json` still carries `bridged_m`.

**Areas always in hectares**, so the park list reads down one column of like numbers. Under a
hectare they get two decimal places (Waterfall Garden is 0.10 ha, not 963 m²).

**Water always on, no borough lines.** The "Rivers and canals" and "Borough boundaries" checkboxes
are gone. Water is always drawn. Borough lines are gone from the web map entirely: the street map
underneath already says where you are. The printable maps dropped theirs too once they got the
same street map (next entry up).

## 2026-12-03 — The snapshot lives in git; no default path into Urban_Green_Spaces

The import left one link to the old project: `import-green-spaces` read
`../Urban_Green_Spaces/data/raw/london_boroughs/` by default. `data/raw/` was gitignored, so a fresh
clone could only rebuild its London layers from that checkout. Nothing in the code depended on it,
but the project couldn't be set up without it.

`data/raw/` is now tracked in git: about 20 MB, nearly all of it `green_spaces.parquet`, already
zstd-compressed. It changes only when someone re-imports, so the history grows slowly. Git LFS
wasn't worth adding for one file well under GitHub's 100 MB limit. This also backs up data that a
re-fetch can't reproduce. `--source` is now required and there is no default, and the
"run `download-batch`" hint is gone from the error message. Urban_Green_Spaces is now just one
possible source of per-borough downloads.

Fetching green space directly from Overpass would cut the link for refreshes too. It was left for
later (see TODO): the overview map and the site draw all of London, which needs either the batch
machinery again or a smaller backdrop. It would also move every figure to today's OSM.

## 2026-12-03 — A project of its own, with its own snapshot of London's green spaces

The Capital Ring work moved out of Urban_Green_Spaces, where it was first written, into this
project. That repo maps green space *per place*. A walking route has no boundary, so it never fitted
there: the routes module was the only one organised by feature, and the stage maps lived in an
ad-hoc script.

**How it depends on Urban_Green_Spaces: through files, once, not through code.** It needs green
space for all of London, and that data already existed as 33 borough downloads. Those had taken an
overnight batch runner, endpoint rotation and several rate-limit fixes to fetch. Three options:

- Depend on the `green-spaces` package by path. That couples two repos' code, and their data
  layout, permanently.
- Re-fetch from Overpass here. That needs the whole batch machinery again, for data already on disk.
- Import a snapshot once. This was chosen.

`import-green-spaces` reads the borough folders with plain geopandas, and writes four combined files
plus a `source.json` saying where they came from and how fresh they are. After that nothing here
reads the other project, so it can reorganise its data freely.

The snapshot follows a lesson from that project: filter on read, not before saving. It keeps every
green feature of the widest tag set, cut down to eight columns, and `load_parks` applies
`PARKS_TAGS` when it reads. So a tag-set change needs no re-import, which is what went wrong when
pre-filtered copies went stale there. Duplicates across boroughs are unioned at import (the Richmond
Park fix, below). OSM nodes are dropped at import too, because `house_style.plot_water`, unlike the
old project's copy of it, doesn't filter them.

**Only the Overpass client the route needs came across** (`overpass.py`): raw queries and the path
network for bridging, with the endpoint list, rotation, backoff and header fixes intact. The
User-Agent is `capital-ring/0.1`, with a contact appended only if `CAPITAL_RING_CONTACT` is set.

**Styling comes from `house_style`**, an editable path dependency on `../House_Style`, which
already held every helper the stage maps used (`label_features`, `plot_route`, `plot_water`).
(Since copied into `style.py`: see "Self-contained: the map style copied in" above.)

**The port was checked against the original.** On the same borough data, `render-maps` writes CSVs
byte-identical to `scripts/capital_ring.py`'s. Stage maps differ in under 0.4% of pixels, all
anti-aliasing on river edges and label halos, from rivers now being unioned rather than drawn once
per borough. Every label sits in the same place.

The CSVs and PNGs carried over in `outputs/` are kept as they were. They were rendered on 27
September, the day before the boroughs were re-downloaded, so re-running `render-maps` gives
slightly different areas (Sidmouth Wood 26.2 ha → 30.4 ha, a few metres-in-park figures on stage 3).
Those small changes are data, not code.

`scikit-learn` is a direct dependency. osmnx needs it for nearest-node search on an unprojected
graph, which is how a route gap is bridged. Urban_Green_Spaces got it indirectly through
mapclassify, so the dependency was invisible until the tests here failed without it.

## 2026-12-03 — Km in parks was counting nested parks twice

Each stage's "km in parks", and the full route's, was the sum of `metres_on_route` over every
crossed feature. OSM maps a wood, meadow or nature reserve inside a park as a green space of its
own, so a stretch through Sidmouth Wood was counted once for the wood and again for Richmond Park.
Stage 12 came out at **100%** in parks (8.8 of 8.8 km), stage 6 at 96%, and the ring at **58%**.

`walk.km_in_parks` now measures the line against the *union* of the crossed parks. Stage 12 is
**60%**, stage 6 73%, and the ring **44%** (56.1 of 126.7 km). The old figure of 41% in Urban_Green_Spaces'
TODO came from before woodland joined the tag set. A park's own `metres_on_route` was always right
and is unchanged. Only the totals were wrong.

The new CSVs therefore differ from the carried-over ones in `km_in_parks` and `percent_in_parks`.
`test_a_wood_inside_a_park_is_not_counted_twice` fails against the old code.

## 2026-12-03 — The interactive map: a static site, with the stage as a filter

**Static files, no server code.** The page, its script and the data are written once by
`build-site`. `serve-site` is a local file server that gzips, and exists only because browsers
won't load data files into a `file://` page. Any static host can serve the same folder.

**Everything is sent once; a stage is a filter.** Each park carries the stages that cross it and the
stages that only pass it, as strings like `",3,4,"`. Picking out a stage's parks is then
`["in", ",4,", ["get", "crossed"]]`, which works on any GeoJSON source. MapLibre's support for
array-valued properties has varied between versions, so arrays were avoided. The surrounding commas
are what stop stage 1 matching stage 11, and a test asserts it. London's parks come to 11.9 MB, or
2.4 MB gzipped, after 1 m simplification and rounding to 6 decimal places (about 10 cm). The
whole-London view is the point, so there is no corridor cut-out and no vector tiles.

**Labels are placed in Python.** MapLibre labels each piece of a multipolygon separately, so a park
mapped in pieces would be named several times. `labels.geojson` holds one point per named park,
on the representative point of its largest piece. MapLibre's collision handling, with the biggest
park placed first, does the rest: the same rule the printable maps use.

**The sidebar lists a name once per shape.** Two overlapping features with the same name are folded
into one row that remembers both ids, so hovering the row outlines both (Wimbledon Common, mapped
twice). Two separate places that share a name stay as two rows (the Greenway). This is the printable
maps' labelling rule, applied to the list.

**Colours come from Python.** `guide.json` carries `maps.GREEN_BACKDROP`, `GREEN_ON_ROUTE`, the
route colour and the faint-ring alpha, so the two kinds of map can't drift apart. Water is the
styling app's softer `#3f6fb5` rather than the printed `blue`, which is far too loud on a street map.

**The stage lives in the URL** (`#stage-6`), so a stage can be linked to and Back works. `go()`
records the stage *before* changing the hash. `hashchange` arrives asynchronously, so reading the
stage from state in a keypress handler gave a stale value: six quick presses of → went to stage 3.

**The console's "Expected value to be of type number, but found null instead" is Positron's.**
Three of these appear the first time the map zooms in to street level. They were traced by
removing each of this page's layers in turn (no change) and then swapping the background: with
the plain-paper background, there are none. They come from OpenFreeMap's own style, so there is
nothing to fix here.

**Distances round the full route start at stage 1's start**, the Woolwich Foot Tunnel. The merged
route line starts wherever the bridged gap happened to be, at Abbey Mills partway through stage 14,
which is what `capital_ring_parks.csv` still measures from. The sidebar sums stage offsets instead.

---

*The entries below were written in Urban_Green_Spaces and moved here with the code. Module and file
names in them are that project's: `data/routes.py` is now `routes.py`, `scripts/capital_ring.py` is
now `walk.py` + `maps.py` + `cli/render_maps.py`, `viz.style.label_features` is
`house_style.label_features`, and "the cache" is what that project now calls `data/raw/`.*

## 2026-09-27 — Woodland joins the parks tag set, and moves to a medium-dark shade

Found by walking, not by reading code: stage 1 of the Capital Ring goes through Oxleas Wood, and
the stage map didn't show it. `PARKS_MAP_GREEN_TAGS` had `landuse=forest` but not `natural=wood`,
and OSM splits woodland between the two — roughly managed vs. unmanaged, a distinction about
ownership and forestry practice rather than anything you can see from the path. In London almost
all of it is `natural=wood`: Oxleas, Highgate, Sydenham Hill. Leaving it out dropped 9,708
features and took the park-ish set from 15,098 to 24,806.

So `natural=wood` is now in the set beside `landuse=forest`. The nesting invariant still holds
(`PARKS_MAP_GREEN_TAGS` ⊂ `DEFAULT_GREEN_TAGS` ⊂ `LARGER_GREEN_TAGS`), since both wider sets
already had wood.

**The Capital Ring maps needed no re-fetch, and the parks maps do.** `scripts/capital_ring.py`
filters `load_all_green_spaces` down to the tag set at *load* time, so widening the set
took effect immediately. `parks_map_green` is the other shape: it is filtered at *fetch* time in
`fetch_place_features`, so every cached copy is a snapshot of the tag set as it was, and
`plot-parks-map` will keep showing no woodland until the cache is refreshed. That is a general
hazard of filtering before caching rather than after, and it is worth remembering which of the
two a given file is.

Re-deriving `parks_map_green` locally would have worked in principle — the tag sets nest, so it
can be rebuilt from the cached `green_spaces_larger` with no network — but it was not done here.
Rebuilding with the *old* tags to check the method reproduced only 28 of 71 places: the other 43
differ in area (Cambridge, 672.7 ha cached against 463.8 ha rebuilt) because of the already-logged
mixed state of the cache, where some places were clipped at fetch time by code that has since
changed. Rebuilding now would quietly fold that unresolved refresh into a woodland fix. It belongs
in the re-fetch already on the TODO, which settles both at once.

**Woodland also moved from the light end of the collage ramp to just under the dark trio.** The
original order put scrub/heath/wood/grass at the light end, which was a guess about woodland
being a background texture. Walking the stage says otherwise: a wood is as much of the experience
as a park, and at the light end it barely registered. `natural=wood` and `landuse=forest` now sit
together at positions 14 and 15 of 19, below meadow/recreation_ground/park and above everything
else. They move as a pair because, again, the difference between them isn't visible from the path.
Everything else keeps its relative order.

This is one constant (`GREEN_COLLAGE_CATEGORY_ORDER`) and it feeds the matplotlib collages and the
web app alike, which is what "across the project" means here — `tests/test_webapp.py` asserts the
two agree on the order, and that test had to be updated, which is the invariant doing its job.

One knock-on for `label_features`: four more named woods on stage 1 crowded the labels enough to
show that "don't overlap" is not the same as "readable". `MAP_LABEL_PADDING` was 3 points, so two
names could sit flush and read as one run of words — "Castle Wood RoseJack Wood". Now 6. Ported to
the `House_Style` repo with the rest of the label helper.


## 2026-09-26 — A map per stage of the Capital Ring, and the four things it needed

Fifteen zoomed-in maps, one per signposted section, each naming the parks on that stage. The
whole-ring map answers "how green is this walk"; a stage map answers "what will I walk through
on Saturday", and that second question needs names on the page, which at London's extent is
impossible.

Four problems had to be solved to get there, none of them obvious from the outside.

**The sections need their own Overpass query.** `_ROUTE_QUERY` asks only for the ways, which is
all a single merged line needs. Drawing a stage needs to know *which* way belongs to *which*
section, so `_SECTIONS_QUERY` asks for the relations with `out body` (their member lists) rather
than `out tags`. It also asks the parent for its member list, because the parent's member order
is the order the route is walked and nothing else in the data says which section follows which —
the section *names* happen to sort correctly for the Capital Ring ("Section 01".."Section 15"),
but that is a coincidence of this route's mapping, not something to rely on.

**Sections arrive pointing in random directions.** `linemerge` gives each section whichever
direction its first member way happened to run, so about half came back reversed. That is not
cosmetic: each section carries `from`/`to` tags naming its two ends, and distance along a
reversed section is measured from the wrong one — a park 1 km into the walk would be reported at
km 6.7. `_orient_sections` chains them: each section is turned so it carries on from the previous
one's tail, and the first is turned so its end meets the second. Checked against the real data —
every stage's end is now exactly the next stage's start (0.0 m), and stage 15 closes back onto
stage 1.

**Section 14 has a hole in the middle, not at its ends.** The closed stretch of Greenway at
Abbey Mills (already handled for the full route by `bridge_route_gap`) breaks section 14 into two
pieces. `bridge_route_gap` is no use here: it joins a line's two loose ends, which for a linear
section are the start and finish of the walk — joining those would draw a 6 km shortcut and turn
the stage into a loop. So `bridge_line_parts` joins the *pieces*, nearest pair of ends first, and
never the outer ends. Nearest-pair matters: joining the pieces in the order they arrive would
have bridged the whole length of the section instead of the 1,200 m break. It adds the same
1,279 m of routed Greenway the whole-ring bridge does, which is the cross-check that both are
doing the same thing. `_network_path` is now shared by both.

**Clipping polygons and taking their boundary draws the cut edge.** The stage maps show borough
boundaries for orientation, and the first version drew a neat grey frame around the whole map.
`gpd.clip(boroughs, extent).boundary` includes the edge where the clip cut each polygon, which
follows the extent box. Turning the polygons into lines *before* clipping
(`gpd.clip(boroughs.boundary, extent)`) draws only the real boundaries. Worth remembering as a
general rule: clip lines as lines.

Also fixed on the way: `render_stage_maps` indexed with `stages.iloc[[stage.Index]]`, and
`itertuples` yields the index *label*, not a position. That is the same thing while the frame is
unfiltered, so it worked for a full run and blew up the moment `--stage 6` handed it a two-row
frame with labels 5 and 13. `.loc` throughout.

## 2026-09-26 — Park names on the map: greedy placement, and a name written once per shape

A stage map is only worth drawing if you can read which park is which, so `viz.style.label_features`
writes a feature's name on the map itself. This is the first thing in the project to put text
inside the plot area, so the rules are new.

Placement is greedy and measured in pixels. Labels go on largest feature first — a big park keeps
the spot it wants and the scraps give way — each one tried at its feature's representative point,
then at eight compass directions at growing distance, stopping at the first position that clashes
with nothing already placed. Straying outside the axes counts as a clash, which stops a label near
the edge being nudged off the map; if nothing is clear, the least-overlapping candidate wins, so a
crowded map degrades rather than dropping names. Nothing is ever dropped for want of room: a name
the reader cannot find is a worse failure than a name sitting slightly off its park. Past 20 points
of displacement a label gets a hairline leader back to its feature, drawn under the text so the
white halo hides where the line meets it.

Two consequences of measuring in pixels: `label_features` has to be called *after* the axes' limits
are final, or the features slide out from under their labels; and it takes a `placed` list it
extends, so a map can label its route's endpoints in one style and its parks in another without
the two sets colliding. A point feature reserves its own marker's space before its label is placed,
since a point has no interior to write inside.

**A name is written once per shape, not once per feature.** OSM has both cases and they look
identical until you test for overlap. Wimbledon Common is mapped as two near-identical relations
(4285358 and 4285108), and printed its name twice on top of itself. The Greenway is two genuinely
separate stretches of one named path, and a walker needs both. So a repeated name is skipped only
when its geometry *intersects* one already labelled. That is the overlap test the open TODO about
OSM duplicates asks for, applied to labels only — the underlying duplicate is still in the data and
still double-counted in the area figures, which is the right place to leave it until there is a
reason to merge.


## 2026-09-25 — Bridging a route's deliberate gaps, so the full route can be drawn

The Capital Ring's relation leaves out 1,235 m of the Greenway at Abbey Mills because it is
shut (see the entry below). Correct as a description of where you may walk today, wrong as a
picture of the ring — and a map of the ring is what this is for.

`routes.bridge_route_gap` fills the break from OSM's network graph rather than with a straight
line, so the result follows the real path: 1,279 m, every metre along ways named "Greenway".
The key detail is `network_type="all"`. osmnx's "walk" filter drops `foot=no`,
`access=private` and `highway=cycleway`, which is exactly the closed stretch that is needed;
"all" filters only on `highway`, so a path that is mapped but currently shut stays in the graph.

Kept honest two ways: the added length is recorded in `bridged_m`, so a bridged route never
passes itself off as what the relation says, and `--leave-gaps` draws the relation verbatim.
`download_route` re-fetches a route cached with its gap still in it when `bridge_gaps` is asked
for, rather than returning the stale copy — otherwise turning the option on would appear to do
nothing until the cache happened to be cleared.

## 2026-09-25 — A merged ring reports one continuous part even when it is broken

The rendered Capital Ring had a visible break in east London, and the route metadata said
`parts = 1`, i.e. continuous. Both were right, which is the point.

**The cause.** `linemerge` returns the fewest lines it can. A closed ring merges to one *closed*
LineString; a ring broken anywhere merges to one *open* LineString, because a broken ring is
still a single unbroken line — it just starts and ends at the break. So `parts` cannot tell the
two apart, and for a `roundtrip=yes` route it is the wrong question. The right one is how far
apart the two ends are: 1,235 m here.

**It is not a fetch problem, and not a Woolwich problem.** Checked per section: all 15 sections'
member ways were retrieved (0 missing), 14 of 15 merge into one piece, and every join between
consecutive sections — including Section 15 back to Section 01 at the Woolwich Foot Tunnel —
is 0.0 m. The break is *inside* Section 14, on the Greenway near Abbey Mills
([51.52917, 0.00907](https://www.openstreetmap.org/#map=15/51.52917/0.00907)).

**And it is correct.** The Greenway is mapped continuously across the gap — 29 ways — but 14 of
them carry `access=no`. It is a permissive Thames Water path closed for sewer works, so mappers
have quite rightly left that stretch out of the route relation. The walk really does have a
1.2 km diversion there.

**The fix.** `routes.endpoint_gap_metres` measures the distance between a merged route's two
loose ends, reported as `gap_m` alongside the `roundtrip` tag, and `scripts/capital_ring.py`
prints it. `parts` is kept, since it is still the right answer for a route in several pieces,
where there is no single pair of ends to measure.


## 2026-09-25 — Cross-place analysis unions duplicate features, because the cache isn't self-consistent

Asking which parks the Capital Ring crosses means combining all 33 boroughs' cached green
spaces, and the first attempt reported **Richmond Park as 0.5 ha**. It is about 860 ha.

**The cause.** A feature straddling a borough boundary is returned by a query for either
borough, so combining the caches repeats it, and the copies do not agree:

| Borough cache | Geometry for way 51260440 |
|---|---|
| Richmond upon Thames | Polygon, 860.2 ha |
| Kingston upon Thames | MultiPolygon, 0.5 ha |
| Wandsworth | MultiPolygon, 0.2 ha |

Deduplicating on `(element, id)` and keeping the first match had picked Kingston's sliver,
alphabetically first. The slivers exist because **the cache is not internally consistent**:
in 22 of the 33 boroughs, `green_spaces_default`/`green_spaces_larger` are clipped to the
borough boundary, and in the other 11 they are not. Measured as the share of features
extending past the boundary: exactly 0.0% in those 22, and 0.4–6.2% in the rest. All 22 were
written in one batch at `2026-09-22 15:04`; fetches three minutes either side are unclipped.
So it is a one-off backfill that clipped, not a code version — today's `fetch_place_features`
clips only `parks_map_green`, as documented.

**The fix.** `processing.merge_duplicate_features` unions the copies rather than choosing
between them, and `cache.load_all_cached_green_spaces` applies it when combining places. The
union is right whichever way the inconsistency falls: identical copies union to themselves,
and genuinely clipped halves reassemble — Hampstead Heath comes back as 309.5 ha from a
279.1 ha piece in Camden and a 30.4 ha piece in Barnet. Only ids appearing more than once are
dissolved (666 of 84,405), since dissolving the whole frame is slow and reorders it for nothing.

Two things this does **not** fix, both left visible rather than papered over. The 22 clipped
boroughs are still clipped where no neighbour holds the missing piece, so re-running
`download-place --london-boroughs --refresh` is the real repair. And OSM's own duplicates survive:
Wimbledon Common is two near-identical relations (4285358 and 4285108, ~267 ha each), which is
upstream data, not something to merge by name — two distinct parks may share a name. Measured,
they overlap by **99.7%** of the smaller (266.3 ha of 267.2 ha), differing by about a hectare of
edge each way, and one carries `wikidata`/`wikipedia` while the other does not. It is the same
common traced twice, not two things.

## 2026-09-25 — Routes are a separate kind of thing from places, and cached separately

Everything here starts from a place name, geocodes it to a boundary, and asks Overpass what is
inside. The Capital Ring fits none of that: it has no boundary, and it crosses fifteen
boroughs. Rather than bend `download_place` around it, `data/routes.py` holds routes end to end —
the Overpass query, the cache, and the spatial join — and routes are cached under
`data/raw/routes/<slug>.geojson`, beside the place folders rather than inside one. Nothing
that scans for places notices them: `find_places` matches on a place's feature files,
and a route folder has none.

This is the one module organised by *feature* rather than by *role* (`fetch`/`processing`/
`cache`). The alternative — the query in `fetch.py`, the cache functions in `cache.py`, the
join in `processing.py` — would scatter one small capability across three files whose
docstrings all describe per-place work.

**Three things the route data itself forced.**

*It is a `superroute`.* A long path is split into signposted sections, each its own relation,
under a parent `type=superroute` — the Capital Ring's parent has 15 members and no ways of its
own. A shorter route is a flat `type=route` holding ways directly. The query asks for both
shapes at once: the parent's own member ways, unioned with those of any child relations.

*The parent must be chosen by name, not by position.* The response carries the parent and
whatever sections come with it, in no promised order, and the first version took
`relations[0]` — which labelled the whole 125 km loop "Capital Ring (Section 01)". The test
fixture lists the section first on purpose, so position-based selection fails it.

*`linemerge` is enough.* Relation members are not reliably ordered, but the 1,739 ways collapse
to a **single** 125.4 km LineString, matching the relation's own `distance=125 km` tag. That
matters more than tidiness: a single line makes `project()` monotonic, which is what lets
parks be ordered by how far along the walk you meet them. `route_from_elements` records a
`parts` count so a route with gaps in its mapping says so rather than quietly producing
meaningless distances.

**Why both "crosses" and "passes".** A path running along a park's railing is outside it by a
metre or two of tracing error, so an exact intersection test alone loses it. `features_along_route`
takes a `buffer_m` (default 20) and reports `crosses` separately, rather than picking a
threshold and hiding the choice. On the Capital Ring: 88 crossed and 157 more within 20 m.

