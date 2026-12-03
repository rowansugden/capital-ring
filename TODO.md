# TODO

## Setting up

- [x] Fixed km-in-parks double-counting nested parks: the ring is 44% in parks, not 58%; stage 12 is
      60%, not 100%. See decisions log.
- [x] Interactive map (`build-site`, `serve-site`): Positron underneath, route in crimson, the
      stage's parks in deep green, park names, a sidebar of figures and parks in walking order,
      stage navigation by keys, buttons, list and map, and a link from each stage to its printable map.
- [x] Re-rendered `outputs/` with the faded Positron basemap, after the km-in-parks fix.
- [x] `data/raw/` is tracked in git (~20 MB), so the snapshot is backed up with the repo and a fresh
      clone has all the data it needs. See decisions log.
- [ ] `git init` is done but nothing is committed yet.

## The interactive map

- [x] Publish it: GitHub Pages, built and deployed by `.github/workflows/pages.yml` on every
      push to `main`.
- [ ] Turn on Pages (Settings → Pages → Source: "GitHub Actions") and check the first deploy.
- [ ] A locator inset: where the stage sits on the ring, the one thing the printable maps still lack.
      The interactive map gets it for free by zooming out; the PNGs don't.
- [ ] Walking-order distances on the whole-ring CSV still start at Abbey Mills (where the merged line
      starts), while the site counts from stage 1's start at Woolwich. Make the CSV match.
- [x] Phone layout (760 px wide or less): full-screen map, the panel as a bottom sheet, a one- or
      two-line title, and tap in place of hover (a tapped park is outlined and gets a details card).
      Checked by driving an emulated iPhone 15 with touch in Chrome. The desktop site was confirmed
      unchanged by pixel-diffing five states before and after.
- [ ] Try it on a real iPhone in Safari: the emulation was Chrome's engine, not WebKit. Worth checking
      the sheet's drag, `dvh` under Safari's collapsing toolbar, and the safe-area insets.
- [x] A home-screen icon (a ring-topped fingerpost, simplified from `app_icon.png`) and a manifest,
      so the site can be saved to a phone's home screen and opens full-screen.
- [ ] Save it to a real iPhone's home screen once deployed: check the icon, and that the full-screen
      mode leaves the status bar clear.
- [ ] "Where am I?": a locate button (MapLibre's GeolocateControl) showing your position on the route.
      Needs HTTPS, so it comes with publishing.
- [ ] Installable from Safari: a web app manifest, home-screen icon and `display: standalone`, plus a
      service worker so the data and the map tiles already seen still work with poor signal on the walk.
- [x] Photos from the walks: `import-photos` makes web copies (EXIF stripped), the site places them
      on the ring from their GPS, shows one in "About this map" and all of them on `photos.html`.
- [ ] Captions for the stage 1 photos (`caption` in `data/raw/photos/photos.json`): e.g. the Thames
      Barrier has no park to name it by, so it is only "1.8 km in".
- [ ] Photos on the map: a small camera marker at each photo's position on the selected stage,
      opening the photo. The positions are already in `data/raw/photos/photos.json`.
- [ ] No test covers `web/app.js`. It was driven headless in Chrome by hand (stage stepping, row
      hover, map tooltip, keyboard). Worth a small Playwright smoke test if bugs land there.

## Data

- [ ] Decide what to do about OSM's own duplicates (Wimbledon Common is two near-identical
      relations). The labels and the sidebar list now show it once; the area figures and CSV rows
      still count both.
- [ ] Fetch green spaces directly from Overpass instead of importing per-borough downloads, for
      refreshing the data or adding other routes. A corridor round the route covers the stage maps
      and the analysis, but the overview map and the site draw all of London's green space as
      backdrop, so either fetch all of London (slow, and rate-limited) or clip those two to the
      fetched area.
- [ ] Other routes: the London LOOP and the Thames Path. `routes.py` is generic already; `walk.py`
      hard-codes the route name only as a default.
