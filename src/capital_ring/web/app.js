/*
 * The interactive Capital Ring.
 *
 * Everything is loaded once, up front: London's named parks, water and outline, the ring, its fifteen
 * stages and their ends, and `guide.json` with the figures and park lists. Choosing a stage then
 * costs no request — each park carries the stages that go through it (`crossed`) and the ones that
 * only pass it (`passed`) as ",3,4," strings, so picking out "the parks on stage 4" is a MapLibre
 * filter, and the sidebar is redrawn from the guide.
 *
 * The look is the printable stage maps' — the route in crimson, the parks it goes through in a deep
 * green, every other green space a pale wash — laid over the faded Positron street map of the
 * Urban_Green_Spaces styling app. The colours arrive in `guide.json`, from the same Python constants
 * the printable maps are drawn with, so the two cannot drift apart.
 *
 * The selected stage lives in the URL (#stage-6, or #ring), so a stage can be linked to and the
 * browser's back button steps back through the stages visited.
 *
 * On a phone (760 px wide or less) the map fills the screen and the panel becomes a sheet pulled up
 * from the bottom. With a finger rather than a mouse, what hovering does on a desktop is done by
 * tapping: a park tapped on the map or in the list is outlined and its details shown in a card.
 * The desktop layout and its mouse behaviour are left exactly as they were.
 */

const DATA_FILES = ["ring", "stages", "ends", "parks", "labels", "water", "waterway", "outline"];

// The background map: OpenFreeMap's Positron, the faded grey the styling app settled on, free and
// without an API key. There used to be a choice of others; Positron was the only one needed.
const BASEMAP_STYLE = "https://tiles.openfreemap.org/styles/positron";

const OPENFREEMAP_ATTRIBUTION =
  '<a href="https://openfreemap.org/">OpenFreeMap</a>, ' +
  '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap</a> contributors';

// The park and place names on the map need glyphs even if Positron fails to load and the map falls
// back to plain paper, so the style always points at OpenFreeMap's.
const GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";
const PARK_FONT = ["Noto Sans Regular"];
const END_FONT = ["Noto Sans Bold"];

const BLANK_STYLE = { version: 8, glyphs: GLYPHS, sources: {}, layers: [] };

// How solid the green is. It was a slider once; this is the setting that looked right. The parks
// on the selected stage are a touch more solid than the rest. How far the background map is faded
// comes from `guide.json` (`colors.basemap_fade`), shared with the printable maps.
const GREEN_OPACITY = 0.75;

// How far the whole-ring view sits back from a tight fit round the route, in zoom levels: 0.4 shows
// about a quarter more of London on each side.
const RING_ZOOM_OUT = 0.4;

// Zoomed out to the full route, a hundred park names would be noise; they appear from here in.
const RING_LABEL_MINZOOM = 12.5;
const RING_END_LABEL_MINZOOM = 10;

const state = {
  guide: null,
  data: {},
  stage: 0,               // 0 is the full route
  order: "walk",          // the park list's order: "walk" or "size"
  highlighted: [],        // park_ids outlined on the map
  hoveredStage: null,
};

const el = (id) => document.getElementById(id);

// The phone layout (the CSS's own breakpoint), and a screen with no hover at all.
const phone = window.matchMedia("(max-width: 760px)");
const hoverless = window.matchMedia("(hover: none)");

// What the last press was made with. A laptop with a touchscreen, or an iPad with a trackpad, can
// be either, so taps are told from clicks event by event rather than once for the whole page. The
// mouse events a browser makes up after a tap are then recognised as a finger, not a mouse.
let lastPointer = "mouse";
document.addEventListener("pointerdown", (event) => (lastPointer = event.pointerType), true);
const isTouch = () => lastPointer !== "mouse";

// How far from a finger a tap still counts as on a stage or a park, in pixels: a fingertip is
// much less exact than a cursor.
const TOUCH_SLOP = 12;

/* ---- Formatting -------------------------------------------------------- */

function formatKm(km) {
  return `${km.toFixed(1)} km`;
}

function formatMetres(metres) {
  return metres >= 1000 ? formatKm(metres / 1000) : `${Math.round(metres)} m`;
}

// Always in hectares, so a list of parks reads down one column of like numbers: two decimal places
// under a hectare (a 963 m² garden is 0.10 ha), and anything smaller than 0.01 ha says so.
function formatArea(sqm) {
  const hectares = sqm / 10_000;
  if (hectares >= 100) return `${Math.round(hectares)} ha`;
  if (hectares >= 1) return `${hectares.toFixed(1)} ha`;
  if (hectares >= 0.005) return `${hectares.toFixed(2)} ha`;

  return "< 0.01 ha";
}

function escapeHtml(text) {
  const node = document.createElement("div");
  node.textContent = text;

  return node.innerHTML;
}

function stageInfo(n) {
  return state.guide.stages.find((stage) => stage.stage === n);
}

function stageCount() {
  return state.guide.stages.length;
}

/* ---- The map ----------------------------------------------------------- */

const map = new maplibregl.Map({
  container: "map",
  style: BLANK_STYLE,
  center: [-0.12, 51.5],
  zoom: 9.6,
  // Needed for "Save PNG": without it the WebGL drawing buffer is cleared before it can be read.
  preserveDrawingBuffer: true,
  // On a phone the attribution folds into an (i), rather than a line across the whole map. On a
  // desktop the option is left out altogether: even `true` sets the control up differently from the
  // default, and nudges where labels land.
  ...(phone.matches ? { attributionControl: { compact: true } } : {}),
});

map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");

// Positron, or null if OpenFreeMap can't be reached: the parks and the route are still worth
// drawing on plain paper rather than failing to load at all.
async function backgroundStyle() {
  try {
    const response = await fetch(BASEMAP_STYLE);
    if (!response.ok) return null;
    const style = await response.json();
    for (const source of Object.values(style.sources ?? {})) {
      source.attribution = source.attribution ?? OPENFREEMAP_ATTRIBUTION;
    }

    return style;
  } catch {
    return null;
  }
}

function dataSources() {
  // The data goes into the style itself rather than being added after it loads, so switching
  // background never leaves the map briefly empty.
  const empty = { type: "FeatureCollection", features: [] };
  const sources = {};
  for (const name of DATA_FILES) {
    sources[name] = { type: "geojson", data: state.data[name] ?? empty };
  }
  // Ids that mean something, so the sidebar can outline a park and the map can light up a stage
  // through feature-state rather than by refiltering a layer on every mouse move.
  sources.parks.promoteId = "park_id";
  sources.stages.promoteId = "stage";

  return sources;
}

function dataLayers() {
  const colors = state.guide.colors;
  const round = { "line-cap": "round", "line-join": "round" };
  const routeWidth = (low, high) => ["interpolate", ["linear"], ["zoom"], 9, low, 15, high];

  // Drawn in the printable maps' order: London's outline, green, water, the parks on the route,
  // then the route on top of everything, its ends, and the names last so nothing covers them.
  // Unlike the printable maps there are no borough boundaries: the street map underneath already
  // says where you are. The outline stays, faint, because it is where the parks stop.
  return [
    {
      id: "outline-line",
      type: "line",
      source: "outline",
      paint: { "line-color": colors.outline, "line-width": 1.4, "line-opacity": 0.7, "line-dasharray": [3, 2] },
    },
    {
      id: "parks-backdrop",
      type: "fill",
      source: "parks",
      paint: { "fill-color": colors.backdrop, "fill-opacity": GREEN_OPACITY },
    },
    { id: "water-fill", type: "fill", source: "water", paint: { "fill-color": colors.water, "fill-opacity": 0.55 } },
    {
      id: "waterway-line",
      type: "line",
      source: "waterway",
      paint: { "line-color": colors.water, "line-width": 1.1, "line-opacity": 0.75 },
    },
    {
      id: "parks-on",
      type: "fill",
      source: "parks",
      paint: { "fill-color": colors.on_route, "fill-opacity": Math.min(1, GREEN_OPACITY + 0.1) },
    },
    {
      id: "parks-highlight",
      type: "line",
      source: "parks",
      paint: {
        "line-color": "#1f1f1f",
        "line-width": 1.8,
        "line-opacity": ["case", ["boolean", ["feature-state", "highlight"], false], 1, 0],
      },
    },
    {
      id: "ring-line",
      type: "line",
      source: "ring",
      layout: round,
      paint: { "line-color": colors.route, "line-width": routeWidth(1.8, 3.2) },
    },
    // A stage under the cursor on the whole-ring view, drawn heavier so it reads as one thing to click.
    {
      id: "stage-hover",
      type: "line",
      source: "stages",
      layout: round,
      paint: {
        "line-color": colors.route,
        "line-width": routeWidth(4.5, 7),
        "line-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 1, 0],
      },
    },
    {
      id: "stage-line",
      type: "line",
      source: "stages",
      layout: round,
      paint: { "line-color": colors.route, "line-width": routeWidth(3.5, 5.5) },
    },
    // Invisible and wide: the target the mouse actually finds when it goes for a stage.
    {
      id: "stage-hit",
      type: "line",
      source: "stages",
      paint: { "line-color": colors.route, "line-width": 16, "line-opacity": 0 },
    },
    {
      id: "ends-circle",
      type: "circle",
      source: "ends",
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 4, 14, 7],
        "circle-color": colors.route,
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": 2,
      },
    },
    {
      id: "park-labels",
      type: "symbol",
      source: "labels",
      layout: {
        "text-field": ["get", "name"],
        "text-font": PARK_FONT,
        "text-size": 12.5,
        "text-max-width": 8,
        "text-variable-anchor": ["center", "top", "bottom", "left", "right"],
        "text-radial-offset": 0.5,
        "text-padding": 3,
        // Biggest first, so a big park keeps its name when two collide — the printable maps' rule.
        "symbol-sort-key": ["-", 0, ["get", "area_sqm"]],
      },
      paint: { "text-color": "#333333", "text-halo-color": "#ffffff", "text-halo-width": 1.6 },
    },
    {
      id: "end-labels",
      type: "symbol",
      source: "ends",
      layout: {
        "text-field": ["get", "name"],
        "text-font": END_FONT,
        "text-size": 13.5,
        "text-max-width": 9,
        "text-variable-anchor": ["top", "bottom", "left", "right"],
        "text-radial-offset": 0.9,
        "text-padding": 4,
      },
      paint: { "text-color": colors.route, "text-halo-color": "#ffffff", "text-halo-width": 2 },
    },
  ];
}

async function buildStyle() {
  const style = (await backgroundStyle()) ?? BLANK_STYLE;

  return {
    ...style,
    glyphs: style.glyphs ?? GLYPHS,
    sources: { ...style.sources, ...dataSources() },
    layers: [
      // Paper underneath, so a background with gaps in it still sits on white rather than grey.
      { id: "paper", type: "background", paint: { "background-color": "#ffffff" } },
      ...style.layers,
      // The fade: a white wash over the background and under the data, which turns a
      // full-strength street map into the faint plate the green sits on.
      { id: "scrim", type: "background", paint: { "background-color": "#ffffff", "background-opacity": state.guide.colors.basemap_fade } },
      ...dataLayers(),
    ],
  };
}

async function applyStyle() {
  map.setStyle(await buildStyle());
  await new Promise((resolve) => map.once("styledata", resolve));
  applySelection();
}

/* ---- What the map shows for the selected stage -------------------------- */

function crossedOn(n) {
  // The leading and trailing commas in the property are what stop ",1," matching stage 11.
  return ["in", `,${n},`, ["get", "crossed"]];
}

function applySelection() {
  if (!map.getLayer("parks-on")) return;

  const n = state.stage;
  // Dark green only for the parks the selected stage goes through. On the whole-ring view that is
  // none, rather than one dark band round London that says little about any one stage. (Shading a
  // stage's parks on hover too was tried, and made the map lag.) The empty filter has to be an
  // expression: `["==", 1, 0]` reads as legacy filter syntax and is rejected.
  const shaded = n ? crossedOn(n) : ["boolean", false];
  map.setFilter("parks-on", shaded);
  // Left out where the dark shade goes on top, so a part-transparent fill doesn't blend the two.
  map.setFilter("parks-backdrop", ["!", shaded]);

  map.setFilter(
    "park-labels",
    n ? ["any", crossedOn(n), ["in", `,${n},`, ["get", "passed"]]] : ["!=", ["get", "crossed"], ""],
  );
  map.setLayerZoomRange("park-labels", n ? 0 : RING_LABEL_MINZOOM, 24);

  map.setFilter("stage-line", ["==", ["get", "stage"], n || -1]);
  map.setFilter("ends-circle", n ? ["==", ["get", "stage"], n] : ["==", ["get", "role"], "start"]);
  map.setFilter("end-labels", n ? ["==", ["get", "stage"], n] : ["==", ["get", "role"], "start"]);
  map.setLayerZoomRange("end-labels", n ? 0 : RING_END_LABEL_MINZOOM, 24);

  // On a stage, the rest of the ring is drawn faintly behind it, as on the printable maps: it is
  // what says where the walk carries on past the edge of the stage.
  map.setPaintProperty("ring-line", "line-opacity", n ? state.guide.colors.ring_alpha : 1);
}

/* ---- Moving between stages --------------------------------------------- */

function stageFromHash() {
  const match = location.hash.match(/^#stage-(\d+)$/);
  const n = match ? Number(match[1]) : 0;

  return n >= 1 && n <= stageCount() ? n : 0;
}

function go(n) {
  // Through the URL, so the back button and a shared link both land on the same view. The stage is
  // recorded straight away rather than when the hash change arrives, so pressing → five times
  // quickly moves five stages, not one. On a phone the sheet drops so the stage can be seen.
  state.stage = n;
  setSheet(false);
  const hash = n ? `#stage-${n}` : "#ring";
  if (location.hash === hash) show(n);
  else location.hash = hash;
}

function nextStage(n) {
  return n >= stageCount() ? 1 : n + 1;
}

function previousStage(n) {
  return n <= 1 ? stageCount() : n - 1;
}

// The room to leave round a stage or park when fitting the map to it. On a phone that is the title
// at the top and the sheet at the bottom, both of which sit over the map.
function cameraPadding() {
  if (!phone.matches) return { top: 120, bottom: 70, left: 70, right: 70 };

  return { top: el("map-caption").getBoundingClientRect().bottom + 12, bottom: sheetPeek() + 16, left: 28, right: 28 };
}

// Extra room round a park zoomed to from the list on a phone, in pixels.
const PHONE_PARK_MARGIN = 40;

function widen(padding, by) {
  return Object.fromEntries(Object.entries(padding).map(([side, value]) => [side, value + by]));
}

function show(n, { animate = true } = {}) {
  state.stage = n;
  setHighlight([]);
  hideCard();
  applySelection();
  renderSidebar();
  renderCaption();

  const bounds = n ? stageInfo(n).bounds : state.guide.route.bounds;
  const camera = map.cameraForBounds([[bounds[0], bounds[1]], [bounds[2], bounds[3]]], {
    padding: cameraPadding(),
    maxZoom: 15,
  });
  if (!camera) return;
  // The full route is shown with some of London round it rather than fitted tight to the route. Not
  // on a phone, where the ring is small enough already.
  if (!n && !phone.matches) camera.zoom -= RING_ZOOM_OUT;
  if (animate) map.easeTo({ ...camera, duration: 900 });
  else map.jumpTo(camera);
}

/* ---- The sidebar ------------------------------------------------------- */

function renderSidebar() {
  const n = state.stage;
  el("stage").value = String(n);
  el("stages-section").hidden = n !== 0;
  renderFigures();
  renderParks();
  renderKey();

  const link = n ? stageInfo(n).map : state.guide.route.map;
  el("printable").hidden = !link;
  if (link) {
    el("printable").href = link;
    el("printable").textContent = n ? `Printable map of stage ${n}` : "Printable map of the ring";
  }
}

function shareBar(percent) {
  return `<span class="bar" title="${Math.round(percent)}% in parks"><span style="width:${Math.min(100, percent)}%"></span></span>`;
}

function renderFigures() {
  const n = state.stage;
  const route = state.guide.route;
  const rows = [];

  if (n) {
    const stage = stageInfo(n);
    el("figures-heading").textContent = `Stage ${n} of ${stageCount()}`;
    rows.push(["From", escapeHtml(stage.from_place)]);
    rows.push(["To", escapeHtml(stage.to_place)]);
    rows.push(["Length", formatKm(stage.km)]);
    rows.push([
      "In parks",
      `${formatKm(stage.km_in_parks)} · ${Math.round(stage.percent_in_parks)}% ${shareBar(stage.percent_in_parks)}`,
    ]);
    rows.push(["Parks", `${stage.parks_crossed} gone through`]);
    rows.push([
      "On the ring",
      `km ${stage.start_km.toFixed(1)} to ${(stage.start_km + stage.km).toFixed(1)} <span class="aside">of ${route.km.toFixed(1)}</span>`,
    ]);
  } else {
    el("figures-heading").textContent = "The full route";
    rows.push(["Length", `${formatKm(route.km)} <span class="aside">in ${stageCount()} stages</span>`]);
    rows.push([
      "In parks",
      `${formatKm(route.km_in_parks)} · ${Math.round(route.percent_in_parks)}% ${shareBar(route.percent_in_parks)}`,
    ]);
    rows.push([
      "Parks",
      `${route.parks_crossed} gone through <span class="aside">+ ${route.parks_passed} passed</span>`,
    ]);
  }

  el("figures").innerHTML = rows.map(([label, value]) => `<dt>${label}</dt><dd>${value}</dd>`).join("");
}

function renderStageList() {
  const container = el("stage-list");
  container.innerHTML = "";

  for (const stage of state.guide.stages) {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "row";
    row.title = `${formatKm(stage.km_in_parks)} of ${formatKm(stage.km)} in parks — click to go to it`;
    row.innerHTML =
      `<span class="lead">${stage.stage}</span>` +
      `<span class="name wrap">${escapeHtml(stage.from_place)} to ${escapeHtml(stage.to_place)}</span>` +
      `<span class="share">${formatKm(stage.km)}</span>${shareBar(stage.percent_in_parks)}`;
    row.addEventListener("click", () => go(stage.stage));
    row.addEventListener("mouseenter", () => setHoveredStage(stage.stage));
    row.addEventListener("mouseleave", () => setHoveredStage(null));
    container.append(row);
  }
}

function currentParks() {
  const n = state.stage;
  const entries = n ? state.guide.parks[String(n)] ?? [] : state.guide.ring_parks;

  return state.order === "size" ? [...entries].sort((a, b) => b.area_sqm - a.area_sqm) : entries;
}

function renderParks() {
  const n = state.stage;
  const container = el("park-list");
  container.innerHTML = "";

  for (const entry of currentParks()) {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "row";
    const where = entry.crosses
      ? `the path goes through it for ${formatMetres(entry.metres_in)}`
      : `passes within ${state.guide.route.buffer_m} m`;
    row.title = `${entry.kind} · ${formatArea(entry.area_sqm)} · ${where}` + (n ? "" : ` · stage ${entry.stage}`);
    row.innerHTML =
      `<span class="lead">${(n ? entry.km : entry.ring_km).toFixed(1)}</span>` +
      `<span class="swatch ${entry.crosses ? "through" : "past"}"></span>` +
      `<span class="name">${escapeHtml(entry.name)}</span>` +
      `<span class="share">${formatArea(entry.area_sqm)}</span>`;
    row.addEventListener("mouseenter", () => setHighlight(entry.park_ids));
    row.addEventListener("mouseleave", () => setHighlight([]));
    row.addEventListener("click", () => {
      const [west, south, east, north] = entry.bounds;
      // With a finger there is no hover to outline the park, so the tap does it, and shows the
      // park's details; on a phone the sheet drops out of the way first.
      if (isTouch()) {
        setSheet(false);
        setHighlight(entry.park_ids);
        showCard(parkFromEntry(entry));
      }
      // On a phone, a park fitted edge to edge fills the screen with green and loses its
      // surroundings, so it gets a margin on every side too, and sits clear of its card.
      const padding = phone.matches ? widen(cameraPadding(), PHONE_PARK_MARGIN) : 80;
      if (phone.matches && isTouch()) padding.bottom += el("tooltip").offsetHeight + 24;
      map.fitBounds([[west, south], [east, north]], { padding, maxZoom: phone.matches ? 15 : 16, duration: 700 });
    });
    container.append(row);
  }

  const start = state.guide.stages[0].from_place;
  // One sentence a line (the hint keeps its line breaks, see app.css).
  el("park-hint").textContent = [
    "Dark: the path goes through it.",
    `Pale: it passes within ${state.guide.route.buffer_m} m.`,
    n ? "Distances are in km from the start of the stage." : `Distances are in km round the ring from ${start}, where stage 1 starts.`,
    hoverless.matches ? "Tap one to find it on the map." : "Hover one to find it on the map; click to zoom to it.",
  ].join("\n");
}

function renderKey() {
  const colors = state.guide.colors;
  const n = state.stage;
  const rows = [
    [`<div class="mark line" style="background:${colors.route};height:4px"></div>`, n ? "This stage" : "The Capital Ring"],
    ...(n
      ? [[`<div class="mark line" style="background:${colors.route};opacity:${colors.ring_alpha}"></div>`, "Rest of the ring"]]
      : []),
    [`<div class="mark dot" style="background:${colors.route}"></div>`, n ? "Start and finish" : "Where each stage starts"],
    ...(n ? [[`<div class="mark" style="background:${colors.on_route}"></div>`, "Park on this stage"]] : []),
    [`<div class="mark" style="background:${colors.backdrop}"></div>`, n ? "Other green space" : "Green space"],
    [`<div class="mark" style="background:${colors.water};opacity:0.7"></div>`, "Water"],
    [`<div class="mark line" style="border-top:1.4px dashed ${colors.outline};height:0"></div>`, "Edge of the park data"],
  ];

  el("key").innerHTML = rows.map(([mark, label]) => `${mark}<span>${label}</span>`).join("");
}

function renderCaption() {
  const n = state.stage;
  if (n) {
    const stage = stageInfo(n);
    el("map-title").textContent = `Stage ${n}: ${stage.from_place} to ${stage.to_place}`;
    el("map-subtitle").textContent =
      `${formatKm(stage.km)} · ${Math.round(stage.percent_in_parks)}% of it through parks`;
  } else {
    const route = state.guide.route;
    el("map-title").textContent = "The Capital Ring";
    el("map-subtitle").textContent =
      `${formatKm(route.km)} round London · ${Math.round(route.percent_in_parks)}% of it through parks`;
  }
}

/* ---- Highlighting ------------------------------------------------------ */

function setHighlight(parkIds) {
  for (const id of state.highlighted) map.setFeatureState({ source: "parks", id }, { highlight: false });
  state.highlighted = parkIds;
  for (const id of parkIds) map.setFeatureState({ source: "parks", id }, { highlight: true });
}

function setHoveredStage(n) {
  if (n === state.hoveredStage) return;

  if (state.hoveredStage !== null) map.setFeatureState({ source: "stages", id: state.hoveredStage }, { hover: false });
  state.hoveredStage = n;
  if (n !== null) map.setFeatureState({ source: "stages", id: n }, { hover: true });
}

/* ---- Hover and click on the map ---------------------------------------- */

function entryFor(parkId) {
  const entries = state.stage ? state.guide.parks[String(state.stage)] ?? [] : state.guide.ring_parks;

  return entries.find((entry) => entry.park_ids.includes(parkId));
}

// What is under the cursor that is worth talking about, most specific first. On the whole-ring
// view a stage wins over a park, since picking a stage is the thing to do there; on a stage, only
// the *other* stages do, so hovering along the walk still names the parks it goes through. Only
// named parks are sent, but the name check stays so a park with an empty name never says nothing.
function pick(point, slop = 0) {
  const layers = ["ends-circle", "stage-hit", "parks-on", "parks-backdrop"].filter((id) => map.getLayer(id));
  const where = slop
    ? [[point.x - slop, point.y - slop], [point.x + slop, point.y + slop]]
    : point;
  const features = map.queryRenderedFeatures(where, { layers });
  const end = features.find((f) => f.layer.id === "ends-circle");
  if (end) return { kind: "end", feature: end };

  const stage = features.find((f) => f.layer.id === "stage-hit" && f.properties.stage !== state.stage);
  if (stage) return { kind: "stage", feature: stage };

  const park = features.find(
    (f) => (f.layer.id === "parks-on" || f.layer.id === "parks-backdrop") && f.properties.name,
  );
  if (park) return { kind: "park", feature: park };

  return null;
}

function tooltipHtml(found) {
  const p = found.feature.properties;
  if (found.kind === "end") {
    return (
      `<div class="tip-name">${escapeHtml(p.name)}</div>` +
      `<div class="tip-meta">${p.role === "start" ? "Start" : "End"} of stage ${p.stage}</div>`
    );
  }
  if (found.kind === "stage") {
    return (
      `<div class="tip-name">Stage ${p.stage}: ${escapeHtml(p.from_place)} to ${escapeHtml(p.to_place)}</div>` +
      `<div class="tip-meta">${formatKm(p.km)} · ${Math.round(p.percent_in_parks)}% in parks · click to go to it</div>`
    );
  }

  const entry = entryFor(p.park_id);
  const lines = [`${escapeHtml(p.kind ?? "Green space")} · ${formatArea(p.area_sqm ?? 0)}`];
  if (entry) {
    lines.push(
      entry.crosses
        ? `The path goes through it for ${formatMetres(entry.metres_in)}`
        : `The path passes within ${state.guide.route.buffer_m} m`,
    );
  } else if (!state.stage && p.crossed) {
    const stages = p.crossed.split(",").filter(Boolean);
    lines.push(`On stage${stages.length > 1 ? "s" : ""} ${stages.join(" and ")}`);
  }

  return (
    `<div class="tip-name">${escapeHtml(p.name)}</div>` +
    lines.map((line) => `<div class="tip-meta">${line}</div>`).join("")
  );
}

// Next to `point`, kept inside the pane so a feature near the right edge doesn't push it off.
function placeTooltip(point) {
  const tooltip = el("tooltip");
  const pane = el("map-pane").getBoundingClientRect();
  const x = Math.min(point.x + 14, pane.width - tooltip.offsetWidth - 8);
  const y = Math.min(point.y + 14, pane.height - tooltip.offsetHeight - 8);
  tooltip.style.left = `${Math.max(8, x)}px`;
  tooltip.style.top = `${Math.max(8, y)}px`;
}

// A park's row in the list, in the shape `pick` gives a park on the map, so both make the same card.
function parkFromEntry(entry) {
  const properties = { park_id: entry.park_ids[0], name: entry.name, kind: entry.kind, area_sqm: entry.area_sqm };

  return { kind: "park", feature: { properties } };
}

// The tooltip, pinned: what a tap shows, staying put until the next tap or a change of stage. On
// a phone the CSS moves it to a card above the sheet; elsewhere it sits by the tap.
function showCard(found, point = null) {
  const tooltip = el("tooltip");
  tooltip.innerHTML = tooltipHtml(found);
  tooltip.hidden = false;
  tooltip.classList.add("pinned");
  if (point && !phone.matches) placeTooltip(point);
}

function hideCard() {
  const tooltip = el("tooltip");
  if (!tooltip.classList.contains("pinned")) return;
  tooltip.hidden = true;
  tooltip.classList.remove("pinned");
}

function setUpPointer() {
  const tooltip = el("tooltip");

  map.on("mousemove", (event) => {
    // The mouse events a browser invents after a tap would otherwise leave a stale tooltip behind.
    if (isTouch()) return;
    const found = pick(event.point);
    setHoveredStage(found?.kind === "stage" ? found.feature.properties.stage : null);

    if (!found) {
      tooltip.hidden = true;
      map.getCanvas().style.cursor = "";
      return;
    }

    tooltip.innerHTML = tooltipHtml(found);
    tooltip.hidden = false;
    placeTooltip(event.point);
    map.getCanvas().style.cursor = found.kind === "stage" ? "pointer" : "";
  });

  map.on("mouseout", () => {
    if (isTouch()) return;
    tooltip.hidden = true;
    setHoveredStage(null);
    setHighlight([]);
  });

  map.on("click", (event) => {
    const touch = isTouch();
    // A tap on the map while the sheet is up just puts it down again.
    if (touch && sheetOpen()) {
      setSheet(false);
      return;
    }

    const found = pick(event.point, touch ? TOUCH_SLOP : 0);
    if (found?.kind === "stage") {
      go(found.feature.properties.stage);
      return;
    }
    if (!touch) return;

    // With a finger, a tap is the hover: a park is outlined and its details shown, until the next tap.
    if (!found) {
      hideCard();
      setHighlight([]);
      return;
    }
    setHighlight(found.kind === "park" ? [found.feature.properties.park_id] : []);
    showCard(found, event.point);
  });
}

/* ---- The bottom sheet (phones) --------------------------------------- */

const sheetOpen = () => document.body.classList.contains("sheet-open");

function setSheet(open) {
  if (!phone.matches || open === sheetOpen()) return;
  document.body.classList.toggle("sheet-open", open);
  el("sheet-handle").setAttribute("aria-expanded", String(open));
  if (!open) el("controls").scrollTop = 0;
}

// How much of the sheet shows when it is down: its grip and the stage picker. Measured rather than
// fixed, so it follows the fonts and the text size the phone is set to.
function sheetPeek() {
  const nav = el("nav-section");

  return nav.offsetTop + nav.offsetHeight + 12;
}

function measureSheet() {
  if (phone.matches) document.documentElement.style.setProperty("--peek", `${sheetPeek()}px`);
}

// MapLibre's compact attribution starts unfolded and only folds once the map is dragged; on a phone
// that is a line of small print across the map until then. Fold it straight away.
function foldAttribution() {
  const attribution = document.querySelector(".maplibregl-ctrl-attrib.maplibregl-compact");
  if (!attribution) return;
  attribution.classList.remove("maplibregl-compact-show");
  attribution.removeAttribute("open");
}

// Pulled up or down by its grip, following the finger, then settling whichever way it was moving.
// A tap on the grip without a drag just flips it.
function setUpSheet() {
  const controls = el("controls");
  const handle = el("sheet-handle");
  let drag = null;

  handle.addEventListener("pointerdown", (event) => {
    if (!phone.matches) return;
    const base = new DOMMatrix(getComputedStyle(controls).transform).m42;
    drag = { y: event.clientY, base, moved: false };
    controls.classList.add("dragging");
    handle.setPointerCapture(event.pointerId);
  });

  handle.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const dy = event.clientY - drag.y;
    if (Math.abs(dy) > 4) drag.moved = true;
    const offset = Math.max(0, Math.min(controls.offsetHeight - 40, drag.base + dy));
    controls.style.transform = `translateY(${offset}px)`;
  });

  const release = (event) => {
    if (!drag) return;
    const dy = event.clientY - drag.y;
    controls.classList.remove("dragging");
    controls.style.transform = "";
    setSheet(drag.moved ? dy < 0 : !sheetOpen());
    drag = null;
  };
  handle.addEventListener("pointerup", release);
  handle.addEventListener("pointercancel", release);

  phone.addEventListener("change", () => {
    if (!phone.matches) document.body.classList.remove("sheet-open");
    measureSheet();
  });
  window.addEventListener("resize", measureSheet);
}

/* ---- Saving the view --------------------------------------------------- */

function downloadPng() {
  // Read from inside a render pass: WebGL may clear the buffer once a frame is presented, so
  // reading it while the map is idle gives a blank image. Ask for one more frame and read that.
  const name = state.stage ? `capital_ring_stage_${String(state.stage).padStart(2, "0")}` : "capital_ring";

  map.once("render", () => {
    const link = document.createElement("a");
    link.download = `${name}.png`;
    link.href = map.getCanvas().toDataURL("image/png");
    link.click();
  });
  map.triggerRepaint();
}

/* ---- Loading and wiring ------------------------------------------------ */

async function loadData() {
  const fetchJson = async (path) => {
    const response = await fetch(path);
    if (!response.ok) throw new Error(`${path}: ${response.status} ${response.statusText}`);

    return response.json();
  };

  const [guide, ...layers] = await Promise.all([
    fetchJson("data/guide.json"),
    ...DATA_FILES.map((name) => fetchJson(`data/${name}.geojson`)),
  ]);
  state.guide = guide;
  DATA_FILES.forEach((name, index) => (state.data[name] = layers[index]));

  // The page's own colours (list swatches, bars) follow the map's.
  const root = document.documentElement.style;
  root.setProperty("--route", guide.colors.route);
  root.setProperty("--on-route", guide.colors.on_route);
  root.setProperty("--backdrop", guide.colors.backdrop);
  root.setProperty("--water", guide.colors.water);
}

// The photo beside the story in "About this map": the one marked `featured` in photos.json, or the
// first. It is left off the photos page, so it isn't shown twice. With no photos imported, neither
// it nor the link to the photos page is shown.
async function fillStoryPhoto() {
  const response = await fetch("data/photos.json");
  const photos = response.ok ? await response.json() : [];
  if (!photos.length) return;

  const photo = photos.find((p) => p.featured) ?? photos[0];
  const figure = el("story-photo");
  const image = figure.querySelector("img");
  image.src = `photos/${photo.thumb}`;
  image.width = photo.width;
  image.height = photo.height;
  image.alt = photo.caption || "At the start of the walk";
  figure.hidden = false;
  el("photos-link").hidden = false;
}

function fillControls() {
  const route = state.guide.route;
  el("status").textContent = `${formatKm(route.km)} round London in ${stageCount()} stages`;

  const select = el("stage");
  select.innerHTML = "";
  const ring = document.createElement("option");
  ring.value = "0";
  ring.textContent = "The full route";
  select.append(ring);
  for (const stage of state.guide.stages) {
    const option = document.createElement("option");
    option.value = String(stage.stage);
    option.textContent = `${stage.stage}. ${stage.from_place} to ${stage.to_place}`;
    select.append(option);
  }

  const data = state.guide.data;
  el("provenance").innerHTML =
    `Route: <a href="https://www.openstreetmap.org/relation/${route.osm_id}">OpenStreetMap relation ${route.osm_id}</a>. ` +
    `Parks and water: © OpenStreetMap contributors` +
    (data.downloaded_up_to ? `, downloaded ${data.downloaded_up_to}` : "") +
    `. A park is somewhere named and tagged as a park, garden, nature reserve, meadow, forest, heath or wood.`;

  renderStageList();
}

function setUpControls() {
  el("stage").addEventListener("change", () => go(Number(el("stage").value)));
  el("prev").addEventListener("click", () => go(previousStage(state.stage)));
  el("next").addEventListener("click", () => go(nextStage(state.stage)));

  el("park-order").addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    for (const other of el("park-order").querySelectorAll("button")) other.classList.toggle("on", other === button);
    state.order = button.dataset.value;
    renderParks();
  });

  el("download-png").addEventListener("click", downloadPng);

  document.addEventListener("keydown", (event) => {
    // Left alone inside a form control, where the arrow keys already mean something.
    if (event.target.closest("select, input, textarea") || event.metaKey || event.ctrlKey || event.altKey) return;
    if (event.key === "ArrowRight") go(nextStage(state.stage));
    else if (event.key === "ArrowLeft") go(previousStage(state.stage));
    else if (event.key === "Escape") go(0);
    else return;
    event.preventDefault();
  });

  window.addEventListener("hashchange", () => show(stageFromHash()));
}

map.on("load", async () => {
  el("spinner").hidden = false;
  try {
    await loadData();
    fillControls();
    setUpControls();
    fillStoryPhoto().catch(() => {}); // a missing photo is no reason to stop the map loading
    setUpPointer();
    setUpSheet();
    measureSheet();
    await applyStyle();
    show(stageFromHash(), { animate: false });
    if (phone.matches) map.once("idle", foldAttribution);
  } catch (error) {
    el("status").textContent = `Could not load the walk: ${error.message}`;
  } finally {
    el("spinner").hidden = true;
  }
});
