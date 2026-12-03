"""
The printable maps: the whole ring over London's green spaces, and one page per stage.

Styled through `style` (title, legend, fonts, the route and park names), and in line with the
interactive map: the same faded Positron street map underneath, its softer water, and London's edge
dashed where the park data stops. The colours are the single source of truth for both — `site` sends them to the browser
rather than restating them.
"""

import io

import matplotlib

matplotlib.use("Agg")  # headless: these are written to files, never shown in a window

import geopandas as gpd  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import ListedColormap, to_hex  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from PIL import Image  # noqa: E402
from shapely.geometry import Point, box  # noqa: E402

from capital_ring.basemap import CREDIT as BASEMAP_CREDIT  # noqa: E402
from capital_ring.basemap import render_basemap  # noqa: E402
from capital_ring.paths import slugify  # noqa: E402
from capital_ring.routes import ROUTE_CRS  # noqa: E402
from capital_ring.style import (  # noqa: E402
    FONT_FAMILY,
    MAP_LABEL_FONTSIZE,
    ROUTE_COLOR,
    SAVEFIG_KWARGS_TITLED,
    WATERWAY_LINEWIDTH,
    center_title_on_content,
    label_features,
    plot_route,
    style_legend,
    style_title,
)

# Urban_Green_Spaces' green ramp, rebuilt the same way so the shades match its maps exactly: twenty
# steps of matplotlib's Greens, skipping the near-white start and the near-black end.
GREEN_PALETTE = ListedColormap(plt.cm.Greens(np.linspace(0.15, 0.95, 20)))

# A pale wash for green space in general, and a deep shade for the parks the route actually enters.
GREEN_BACKDROP = to_hex(GREEN_PALETTE(0.3))
GREEN_ON_ROUTE = to_hex(GREEN_PALETTE(0.85))

FIGSIZE = (20, 20)

# Heavier than the default, because at London's extent a 125 km loop is a hairline otherwise.
ROUTE_LINEWIDTH = 2.5

# A square page and a square extent for all fifteen stages, so the set can be leafed through
# without the page shape jumping about; the price is that a 13.5 km stage is drawn at a smaller
# scale than a 5.8 km one, which is the right way round for a page-per-stage guide.
STAGE_FIGSIZE = (16, 16)
STAGE_MARGIN_FRAC = 0.07
# A short stage would otherwise be blown up until its parks lost all context.
STAGE_MIN_SPAN_M = 4000

# Zoomed in this far the stage can be much heavier than on the overview, with the rest of the ring
# faint behind it: without the neighbouring stages the walk appears to start and stop in mid-air.
STAGE_ROUTE_LINEWIDTH = 3.5
STAGE_RING_LINEWIDTH = 2
STAGE_RING_ALPHA = 0.45

# Water a softer blue than the house style's pure `blue`, and part-transparent: over a street map,
# #0000ff is the loudest thing on the page. The same values the interactive map draws with.
WATER_COLOR = "#3f6fb5"
WATER_FILL_ALPHA = 0.55
WATERWAY_ALPHA = 0.75

# Greater London's edge, which is where the park data stops: faint and dashed, because it is a
# caveat rather than a feature, and so it doesn't read as one more road on the street map.
OUTLINE_COLOR = "#5f5f5f"
OUTLINE_LINEWIDTH = 1.4
OUTLINE_ALPHA = 0.7
OUTLINE_DASHES = (0, (3, 2))

# The stage's two ends, named from the section's OSM `from`/`to` tags, in the route colour so they
# read as part of the walk rather than as two more parks.
STAGE_END_MARKERSIZE = 13
STAGE_END_LABEL_FONTSIZE = MAP_LABEL_FONTSIZE + 1

# Twice the usual dpi for the overview, so individual parks stay legible when zoomed in on a map of
# the whole of London, with double the usual white margin to match.
SAVEFIG_KWARGS_HIGH_RES = {
    **SAVEFIG_KWARGS_TITLED,
    "dpi": SAVEFIG_KWARGS_TITLED["dpi"] * 2,
    "pad_inches": SAVEFIG_KWARGS_TITLED["pad_inches"] * 2,
}

# The PNGs are saved with a palette of this many colours rather than matplotlib's full RGBA, which
# about halves them (the overview from 9.8 MB to 4.3 MB) with no difference visible at full size: the
# maps are flat fills, lines and text. No dithering, which would speckle the flat fills.
PNG_COLOURS = 256


# ---- Saving -------------------------------------------------------------------------------------


def reduce_colours(image):
    """
    `image` as a palette image of `PNG_COLOURS` colours, any transparency flattened onto white.
    """

    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, "white")
        image = Image.alpha_composite(background, image)

    return image.convert("RGB").quantize(PNG_COLOURS, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)


def save_png(fig, path, savefig_kwargs):
    """
    Save `fig` to `path` as a reduced-colour PNG, keeping the dpi it was drawn at.
    """

    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", **savefig_kwargs)
    buffer.seek(0)
    with Image.open(buffer) as image:
        reduce_colours(image).save(path, optimize=True, dpi=image.info.get("dpi"))


# ---- The background map -------------------------------------------------------------------------

# Washed halfway to white, as the interactive map's white scrim does, so the street map is a faint
# plate the green sits on rather than competing with it. The street map itself is drawn by
# `basemap.render_basemap`.
BASEMAP_FADE = 0.5

BASEMAP_CREDIT_FONTSIZE = 9
BASEMAP_CREDIT_COLOR = "0.35"


def fade(image, amount=BASEMAP_FADE):
    """
    An RGB(A) image washed towards white by `amount`, its alpha channel left alone.
    """

    faded = image.astype(float)
    faded[..., :3] = faded[..., :3] * (1 - amount) + 255 * amount

    return faded.round().astype(np.uint8)


def add_basemap(ax, dpi):
    """
    Lay the faded Positron street map under everything on `ax`, over its current extent.

    Call it once the extent is final: the street map is drawn for exactly that, as many pixels across
    as the axes will be in the image saved at `dpi`. The credit the map's licence asks for goes in
    the bottom-right corner.
    """

    ax.apply_aspect()
    width_px = round(ax.get_position().width * ax.figure.get_figwidth() * dpi)
    (xmin, xmax), (ymin, ymax) = ax.get_xlim(), ax.get_ylim()
    image, extent = render_basemap((xmin, ymin, xmax, ymax), width_px)
    ax.imshow(fade(image), extent=extent, zorder=0)
    # `imshow` widens the limits to the whole of the last tile; put them back.
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)
    ax.text(
        0.995,
        0.004,
        BASEMAP_CREDIT,
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        fontsize=BASEMAP_CREDIT_FONTSIZE,
        fontfamily=FONT_FAMILY,
        color=BASEMAP_CREDIT_COLOR,
        zorder=8,
    )


# ---- Drawing --------------------------------------------------------------------------------------


def plot_water(ax, water, waterway, boundary=None):
    """
    Water and waterways as the interactive map draws them, clipped to `boundary` if one is given.

    A softer, part-transparent blue rather than pure `blue`, which shouts over a street map.
    """

    if boundary is not None:
        water, waterway = gpd.clip(water, boundary), gpd.clip(waterway, boundary)
    if not water.empty:
        water.plot(ax=ax, color=WATER_COLOR, edgecolor="none", alpha=WATER_FILL_ALPHA)
    if not waterway.empty:
        waterway.plot(ax=ax, color=WATER_COLOR, linewidth=WATERWAY_LINEWIDTH, alpha=WATERWAY_ALPHA)


def plot_outline(ax, outline_lines):
    """
    Draw London's edge, where the park data stops, faint and dashed.
    """

    if not outline_lines.empty:
        outline_lines.plot(
            ax=ax, color=OUTLINE_COLOR, linewidth=OUTLINE_LINEWIDTH, alpha=OUTLINE_ALPHA, linestyle=OUTLINE_DASHES
        )


def _outline_handle():
    """
    The key's entry for London's edge.
    """

    return Line2D(
        [],
        [],
        color=OUTLINE_COLOR,
        linewidth=OUTLINE_LINEWIDTH,
        alpha=OUTLINE_ALPHA,
        linestyle=OUTLINE_DASHES,
        label="Edge of the park data",
    )


def _water_handle():
    """
    The key's entry for water, in the colour and transparency it is drawn with.
    """

    return Patch(facecolor=WATER_COLOR, edgecolor="none", alpha=WATER_FILL_ALPHA, label="Water")


def plot_ring_map(route, parks, crossed, outline, water, waterway, basemap=True):
    """
    Draw the whole route over London's green spaces, with the parks it crosses picked out.

    `basemap=False` leaves out the street map, for drawing without a network.
    """

    fig, ax = plt.subplots(figsize=FIGSIZE)
    outline = outline.to_crs(ROUTE_CRS)

    plot_outline(ax, outline.boundary)
    # Clipped at plot time, per the house style: a feature's whole geometry is held, so without this
    # the green backdrop spills raggedly past the London outline. The parks on the route are left
    # whole because they are the subject.
    gpd.clip(parks.to_crs(ROUTE_CRS), outline).plot(ax=ax, color=GREEN_BACKDROP, edgecolor="none")
    plot_water(ax, water.to_crs(ROUTE_CRS), waterway.to_crs(ROUTE_CRS))
    crossed.to_crs(ROUTE_CRS).plot(ax=ax, color=GREEN_ON_ROUTE, edgecolor="none")
    plot_route(ax, route.to_crs(ROUTE_CRS), linewidth=ROUTE_LINEWIDTH)

    ax.set_aspect("equal")
    ax.axis("off")
    if basemap:
        add_basemap(ax, SAVEFIG_KWARGS_HIGH_RES["dpi"])
    handles = [
        Line2D([], [], color=ROUTE_COLOR, linewidth=ROUTE_LINEWIDTH, label="The Capital Ring"),
        Patch(facecolor=GREEN_ON_ROUTE, edgecolor="none", label="Park on the route"),
        Patch(facecolor=GREEN_BACKDROP, edgecolor="none", label="Other green space"),
        _water_handle(),
        _outline_handle(),
    ]
    legend = style_legend(ax, handles, title="Key")
    style_title(ax, "Parks along the Capital Ring")
    center_title_on_content(ax, legend)
    plt.close(fig)

    return fig


def stage_extent(line, margin_frac=STAGE_MARGIN_FRAC, min_span_m=STAGE_MIN_SPAN_M):
    """
    A square box around one stage, in `ROUTE_CRS` metres, with room to breathe around it.

    Square, and the same margin for every stage, so the fifteen maps are drawn to one recipe — a
    stage that happens to run north-south is not squeezed into a tall thin page. Widening the short
    side rather than cropping the long one means the extra space shows real surroundings: the parks
    either side of the walk, and where the neighbouring stages go.
    """

    xmin, ymin, xmax, ymax = line.bounds
    span = max(xmax - xmin, ymax - ymin, min_span_m) * (1 + 2 * margin_frac)
    middle_x, middle_y = (xmin + xmax) / 2, (ymin + ymax) / 2

    return box(middle_x - span / 2, middle_y - span / 2, middle_x + span / 2, middle_y + span / 2)


def stage_title(stage):
    """
    The title for one stage's map: which stage it is, where it runs, and how long it is.
    """

    km = stage.geometry.length / 1000

    return f"Stage {stage.stage} of the {stage.route}: {stage.from_place} to {stage.to_place} ({km:.1f} km)"


def stage_slug(stage):
    """
    The file stem for one stage's PNG, ordered so the fifteen sort into walking order.
    """

    return f"stage_{stage.stage:02d}_{slugify(f'{stage.from_place} to {stage.to_place}')}"


def stage_endpoints(stage):
    """
    The stage's start and finish as a two-row frame, named from its OSM `from`/`to` tags.

    The sections are oriented when they are fetched (`routes._orient_sections`), so the line's first
    coordinate really is where this stage starts.
    """

    coords = stage.geometry.coords

    return gpd.GeoDataFrame(
        {"name": [stage.from_place, stage.to_place]},
        geometry=[Point(coords[0]), Point(coords[-1])],
        crs=ROUTE_CRS,
    )


def plot_stage_map(stage, ring, parks, along, outline, water, waterway, basemap=True):
    """
    Draw one stage of the walk, zoomed in far enough to name the parks it goes through.

    Everything arrives in `ROUTE_CRS` and is clipped to the stage's extent before it is drawn: that
    keeps the drawing quick, and makes the park labels land inside the shapes they name, since a
    label is placed on the geometry that actually appears on the page. No borough boundaries: the
    street map underneath says where in London you are. `basemap=False` leaves that out, for drawing
    without a network.
    """

    extent = stage_extent(stage.geometry)
    within = gpd.GeoSeries([extent], crs=ROUTE_CRS)

    fig, ax = plt.subplots(figsize=STAGE_FIGSIZE)
    # The outline becomes a line *before* the clip: clipping the polygon and then taking its
    # boundary draws the cut edges too, which paints a frame round the whole map.
    edge = gpd.clip(outline.to_crs(ROUTE_CRS).boundary, extent)
    plot_outline(ax, edge)
    gpd.clip(parks, extent).plot(ax=ax, color=GREEN_BACKDROP, edgecolor="none")
    plot_water(ax, water, waterway, boundary=within)
    gpd.clip(along[along["crosses"]], extent).plot(ax=ax, color=GREEN_ON_ROUTE, edgecolor="none")
    plot_route(ax, ring, linewidth=STAGE_RING_LINEWIDTH, alpha=STAGE_RING_ALPHA)
    plot_route(ax, gpd.GeoSeries([stage.geometry], crs=ROUTE_CRS), linewidth=STAGE_ROUTE_LINEWIDTH)

    ends = stage_endpoints(stage)
    ends.plot(
        ax=ax,
        color=ROUTE_COLOR,
        markersize=STAGE_END_MARKERSIZE**2,
        edgecolor="white",
        linewidth=1.5,
        zorder=6,
    )

    # The extent is set before anything is labelled, because `label_features` measures in pixels
    # through the axes' transform — labels placed against provisional limits end up adrift.
    ax.set_xlim(extent.bounds[0], extent.bounds[2])
    ax.set_ylim(extent.bounds[1], extent.bounds[3])
    ax.set_aspect("equal")
    ax.axis("off")
    if basemap:
        add_basemap(ax, SAVEFIG_KWARGS_TITLED["dpi"])

    # The two ends are labelled first so they get the room they want: they are the one thing on the
    # page a walker needs to find, and unlike a park they have no shape to be read from.
    placed = []
    label_features(
        ax,
        ends,
        color=ROUTE_COLOR,
        fontsize=STAGE_END_LABEL_FONTSIZE,
        placed=placed,
        anchor_radius=STAGE_END_MARKERSIZE / 2,
    )
    label_features(ax, gpd.clip(along, extent), placed=placed)

    handles = [
        Line2D([], [], color=ROUTE_COLOR, linewidth=STAGE_ROUTE_LINEWIDTH, label="This stage"),
        Line2D(
            [],
            [],
            color=ROUTE_COLOR,
            linewidth=STAGE_RING_LINEWIDTH,
            alpha=STAGE_RING_ALPHA,
            label="Rest of the ring",
        ),
        Patch(facecolor=GREEN_ON_ROUTE, edgecolor="none", label="Park on this stage"),
        Patch(facecolor=GREEN_BACKDROP, edgecolor="none", label="Other green space"),
        _water_handle(),
        # Only where London's edge is actually on the page: most stages are well inside it.
        *([_outline_handle()] if not edge.empty else []),
    ]
    legend = style_legend(ax, handles, title="Key")
    style_title(ax, stage_title(stage))
    center_title_on_content(ax, legend)
    plt.close(fig)

    return fig


def render_stage_maps(walk, output_dir, stages=None, basemap=True):
    """
    Render one PNG per stage into `output_dir` (all of them, or just `stages`), returning the paths.
    """

    stages = walk.stages if stages is None else stages
    outline = walk.outline.to_crs(ROUTE_CRS)
    water = walk.water.to_crs(ROUTE_CRS)
    waterway = walk.waterway.to_crs(ROUTE_CRS)

    output_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for position, stage in enumerate(stages.itertuples(), start=1):
        along = walk.along_by_stage[stage.stage]
        fig = plot_stage_map(stage, walk.ring, walk.parks_m, along, outline, water, waterway, basemap=basemap)
        path = output_dir / f"{stage_slug(stage)}.png"
        save_png(fig, path, SAVEFIG_KWARGS_TITLED)
        written.append(path)
        print(f"[{position}/{len(stages)}] Saved {path.name}")

    return written
