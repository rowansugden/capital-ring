/*
 * The photos page: the photos in `data/photos.json`, one section per walk (the day they were taken),
 * in the order taken. Clicking one opens it full size; ← and → step through them all, Esc closes.
 *
 * The photo beside the story in the map's "About this map" (the `featured` one, or the first) is
 * left out, so it isn't shown twice.
 *
 * `photos.json` is written by `build-site`, which has already worked out each photo's stage, how
 * far into the stage it was taken, and the park it was taken in.
 */

const el = (id) => document.getElementById(id);
let photos = [];
let current = -1;

// "Stage 1 · Oxleas Meadow, 7.9 km in" (or "Stage 1 · at the start"), after the photo's own caption.
function placeLine(photo) {
  const distance = photo.km < 0.05 ? "at the start" : `${photo.km.toFixed(1)} km in`;
  const where = photo.stage ? `Stage ${photo.stage} · ${[photo.park, distance].filter(Boolean).join(", ")}` : "";

  return [photo.caption, where].filter(Boolean).join(" · ");
}

function altText(photo) {
  return photo.caption || (photo.park ? `At ${photo.park}` : "On the walk");
}

// "Stage 1", "Stages 1 and 2", "Stages 1, 2 and 3".
function stagesLine(stages) {
  if (!stages.length) return "";
  if (stages.length === 1) return `Stage ${stages[0]}`;

  return `Stages ${stages.slice(0, -1).join(", ")} and ${stages.at(-1)}`;
}

// "26 September 2026 · Stages 1 and 2" for the photos taken on one day.
function walkTitle(day, group) {
  if (!day) return "Other photos";
  const date = new Date(`${day}T12:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
  const stages = [...new Set(group.map((p) => p.stage).filter(Boolean))].sort((a, b) => a - b);

  return [date, stagesLine(stages)].filter(Boolean).join(" · ");
}

function thumbnail(photo, index) {
  const figure = document.createElement("figure");
  const button = document.createElement("button");
  button.type = "button";
  button.addEventListener("click", () => open(index));
  const image = document.createElement("img");
  image.src = `photos/${photo.thumb}`;
  image.alt = altText(photo);
  image.loading = "lazy";
  button.append(image);

  const caption = document.createElement("figcaption");
  caption.textContent = placeLine(photo);
  figure.append(button, caption);

  return figure;
}

function render() {
  const gallery = el("gallery");
  gallery.innerHTML = "";
  if (!photos.length) {
    el("status").textContent = "No photos yet.";
    return;
  }
  el("status").hidden = true; // only there for "Loading…" and "No photos yet."

  // One section per day, earliest first, then any photo with no date.
  const day = (photo) => (photo.taken ? photo.taken.slice(0, 10) : "");
  const days = [...new Set(photos.map(day))].sort((a, b) => (a || "~").localeCompare(b || "~"));
  for (const d of days) {
    const group = photos.filter((photo) => day(photo) === d);
    const section = document.createElement("section");
    const heading = document.createElement("h2");
    heading.textContent = walkTitle(d, group);
    const grid = document.createElement("div");
    grid.className = "grid";
    photos.forEach((photo, index) => {
      if (day(photo) === d) grid.append(thumbnail(photo, index));
    });
    section.append(heading, grid);
    gallery.append(section);
  }
}

function open(index) {
  current = (index + photos.length) % photos.length;
  const photo = photos[current];
  const image = el("viewer").querySelector("img");
  image.src = `photos/${photo.file}`;
  image.alt = altText(photo);
  el("viewer").querySelector("figcaption").textContent = placeLine(photo);
  if (!el("viewer").open) el("viewer").showModal();
}

function setUpViewer() {
  el("viewer-prev").addEventListener("click", () => open(current - 1));
  el("viewer-next").addEventListener("click", () => open(current + 1));
  el("viewer-close").addEventListener("click", () => el("viewer").close());
  // A click on the dark surround, rather than the photo or a button, closes it too.
  el("viewer").addEventListener("click", (event) => {
    if (event.target === el("viewer") || event.target.tagName === "FIGURE") el("viewer").close();
  });
  document.addEventListener("keydown", (event) => {
    if (!el("viewer").open) return;
    if (event.key === "ArrowRight") open(current + 1);
    else if (event.key === "ArrowLeft") open(current - 1);
  });
}

async function load() {
  try {
    const response = await fetch("data/photos.json");
    const all = response.ok ? await response.json() : [];
    // The same photo the map's sidebar shows: the featured one, or the first.
    const inIntro = all.find((photo) => photo.featured) ?? all[0];
    photos = all.filter((photo) => photo !== inIntro);
  } catch {
    photos = [];
  }
  render();
}

setUpViewer();
load();
