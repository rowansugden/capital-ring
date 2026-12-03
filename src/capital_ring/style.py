"""
The printable maps' house style: type, greys, title, legend, save settings, the route, and park names.

Every value that shapes how a map *looks* (as opposed to what it shows) is a named constant here, so
the plotting code in `maps.py` has no magic numbers. The `style_*` helpers apply them to a matplotlib
`Axes`; `plot_route` draws the walk; `label_features` writes park names on the map, nudged apart so
none is hidden.

Originally a shared styling package; copied in, unchanged, with only the parts these maps use, so the
project depends on nothing outside itself.
"""

import math
import textwrap

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.patheffects import withStroke
from matplotlib.transforms import Bbox

# ---- Type, greys, title, legend, saving ---------------------------------------------------------

# Serif used for titles, legends and labels. Iowan Old Style ships with macOS; matplotlib falls back
# through the list (silently, per-glyph-lookup) on machines that don't have it.
FONT_FAMILY = ["Iowan Old Style", "Charter", "Georgia", "DejaVu Serif"]

# Text greys, darkest to lightest, as matplotlib grey-strings (0 = black, 1 = white). Text is never
# pure black: the title is the darkest thing on the page, then labels, then the legend title.
TITLE_COLOR = "0.15"
LEGEND_TEXT_COLOR = "0.2"
LEGEND_TITLE_COLOR = "0.25"

TITLE_FONTSIZE = 26
# Gap between the title and the plot, in points.
TITLE_PAD = 40

LEGEND_FONTSIZE = 15
LEGEND_TITLE_FONTSIZE = 16
LEGEND_SWATCH_SIZE = 1.4
LEGEND_LABEL_SPACING = 0.7

# Save settings. `bbox_inches="tight"` crops right up to the artists, so anything with a title needs
# `pad_inches` to keep the title clear of the image edge.
SAVEFIG_KWARGS = {"dpi": 150, "bbox_inches": "tight"}
SAVEFIG_KWARGS_TITLED = {**SAVEFIG_KWARGS, "pad_inches": 0.6}


def style_title(ax, text):
    """
    Set `text` as the axes' title: serif, dark grey, with generous space between it and the plot.
    """

    ax.set_title(text, fontsize=TITLE_FONTSIZE, fontfamily=FONT_FAMILY, color=TITLE_COLOR, pad=TITLE_PAD)


def style_legend(ax, handles, title):
    """
    Add a frameless, left-aligned legend just outside the axes' right edge.

    Anchored outside so it can never cover the map: no corner of a map's extent is reliably empty.
    Relies on `bbox_inches="tight"` when saving (`SAVEFIG_KWARGS`) so the legend isn't cropped.
    """

    legend = ax.legend(
        handles=handles,
        title=title,
        loc="upper left",
        bbox_to_anchor=(1.02, 1.0),
        borderaxespad=0,
        frameon=False,
        prop={"family": FONT_FAMILY, "size": LEGEND_FONTSIZE},
        title_fontproperties={"family": FONT_FAMILY, "size": LEGEND_TITLE_FONTSIZE, "style": "italic"},
        handlelength=LEGEND_SWATCH_SIZE,
        handleheight=LEGEND_SWATCH_SIZE,
        labelspacing=LEGEND_LABEL_SPACING,
        alignment="left",
    )
    legend.get_title().set_color(LEGEND_TITLE_COLOR)
    for text in legend.get_texts():
        text.set_color(LEGEND_TEXT_COLOR)

    return legend


def center_title_on_content(ax, legend):
    """
    Centre the axes' title over the map and its outside-the-axes legend together.

    A title is centred on the axes by default, but the legend sits outside the axes' right edge, so
    with `bbox_inches="tight"` the saved image is wider than the axes and the title lands left of the
    image's centre. Call this after the axes' layout is settled (i.e. after any plotting that changes
    the limits) and after `style_title` and `style_legend`.
    """

    fig = ax.figure
    ax.apply_aspect()
    renderer = FigureCanvasAgg(fig).get_renderer()
    axes_box = ax.get_window_extent(renderer)
    legend_box = legend.get_window_extent(renderer)
    center_x = (min(axes_box.x0, legend_box.x0) + max(axes_box.x1, legend_box.x1)) / 2
    ax.title.set_x(ax.transAxes.inverted().transform((center_x, 0))[0])


# ---- The route ----------------------------------------------------------------------------------

WATERWAY_LINEWIDTH = 0.5

# The walk drawn over the map. Warm red is the one strong contrast left once green is the subject
# and blue is water, and it stays readable where the route runs along the edge of a park rather than
# through it — which is most of the time, since paths follow park and river boundaries.
ROUTE_COLOR = "crimson"
ROUTE_LINEWIDTH = 2


def plot_route(ax, route, color=ROUTE_COLOR, linewidth=ROUTE_LINEWIDTH, label=None, alpha=None):
    """
    Draw a route line over a map, on top of whatever is already plotted.

    Round joins and caps stop a long line with thousands of vertices from showing mitre spikes
    everywhere it doubles back on itself. They are spelled `capstyle`/`joinstyle` rather than
    Line2D's `solid_capstyle`/`solid_joinstyle`, because geopandas draws a line GeoDataFrame as a
    `LineCollection`, which rejects the Line2D spelling.

    `alpha` is for drawing the whole ring faintly behind the stage a map is about: the rest of the
    route is what says where the walk carries on.
    """

    route.plot(
        ax=ax,
        color=color,
        linewidth=linewidth,
        capstyle="round",
        joinstyle="round",
        zorder=5,
        label=label,
        alpha=alpha,
    )


# ---- Names on the map ---------------------------------------------------------------------------

# Feature names written on the map itself, for a map zoomed in far enough to read them. Grey to match
# the other labels, over a white halo thick enough to lift the text off a filled shape without
# looking like a box. Names are wrapped rather than left to run wide, since a long name on one line
# collides with everything either side of it.
MAP_LABEL_FONTSIZE = 14
MAP_LABEL_COLOR = "0.2"
MAP_LABEL_HALO_WIDTH = 3
MAP_LABEL_WRAP_CHARS = 18

# Labels are drawn above the route (`plot_route` uses zorder 5), with their leader lines just under
# the text so the halo hides where a line meets it.
MAP_LABEL_ZORDER = 7

# How far a label may be nudged from the feature it names, in points, and in which directions. Tried
# nearest first, so a label moves only as far as it must to clear the ones already placed. Diagonals
# are the same length as the straight moves, hence the 0.7s.
MAP_LABEL_NUDGE_STEPS = (0, 14, 28, 44, 64, 88)
MAP_LABEL_DIRECTIONS = ((0, 1), (0, -1), (1, 0), (-1, 0), (0.7, 0.7), (0.7, -0.7), (-0.7, 0.7), (-0.7, -0.7))

# Breathing space kept between two labels, in points. Labels only have to *not overlap*, so without
# a margin two names end up flush against each other and read as one run of words — "Castle Wood
# RoseJack Wood" on the first stage.
MAP_LABEL_PADDING = 6

# The space a point feature's own marker takes up, in points, kept clear so its name does not land on
# it. A polygon needs none of this: its label sits inside it, which is where it belongs.
MAP_LABEL_ANCHOR_RADIUS = 8

# Past this much displacement a label gets a hairline back to its feature; below it, which feature
# the label belongs to is obvious enough without one.
MAP_LABEL_LEADER_MIN_POINTS = 20
MAP_LABEL_LEADER_COLOR = "0.45"
MAP_LABEL_LEADER_WIDTH = 0.6


def label_features(
    ax,
    features,
    name_column="name",
    fontsize=MAP_LABEL_FONTSIZE,
    color=MAP_LABEL_COLOR,
    placed=None,
    anchor_radius=MAP_LABEL_ANCHOR_RADIUS,
):
    """
    Write each named feature's name on the map, nudged apart so none is hidden.

    Meant for a map zoomed in far enough that the names are the point of it — one stage, rather than
    the whole ring. Features with no name are skipped; everything else gets a label, since one
    silently dropped for want of room is worse than one sitting slightly off its feature.

    Call this *after* the axes' limits are final. Placement is measured in pixels through the axes'
    transform, so a later change to the limits moves the features out from under their labels.

    `placed` is a list of pixel boxes already taken, which this extends. Pass the same list to
    successive calls to label two sets of things in different styles — the more important set first
    — and the second set will keep clear of the first.

    `anchor_radius` is how much room a point feature's marker needs, in points; set it to half the
    marker size the caller drew. Polygons ignore it, their labels going inside them.

    A name is written once per shape: a second feature with the same name is skipped if it overlaps
    one already labelled, and kept if it does not. Both cases are real in OSM — a park mapped twice
    as two near-identical relations, against two genuinely separate stretches of one named path.

    Returns the list of `Annotation`s, largest feature first — which is also the order they are
    placed in, so the biggest features get the position they want and the scraps give way.
    """

    named = features[features[name_column].notna()]
    if named.empty:
        return []

    named = named.iloc[named.geometry.area.to_numpy().argsort()[::-1]]
    ax.apply_aspect()
    renderer = FigureCanvasAgg(ax.figure).get_renderer()
    limit = ax.get_window_extent(renderer)

    placed = [] if placed is None else placed
    labels, written = [], []
    for name, geometry in zip(named[name_column], named.geometry, strict=True):
        if any(name == shown and geometry.intersects(shape) for shown, shape in written):
            continue
        written.append((name, geometry))
        anchor = geometry.representative_point()
        if geometry.area == 0:
            placed.append(_anchor_box(ax, anchor, anchor_radius))
        label = ax.annotate(
            textwrap.fill(str(name), MAP_LABEL_WRAP_CHARS),
            xy=(anchor.x, anchor.y),
            xytext=(0, 0),
            textcoords="offset points",
            ha="center",
            va="center",
            fontsize=fontsize,
            fontfamily=FONT_FAMILY,
            color=color,
            path_effects=[withStroke(linewidth=MAP_LABEL_HALO_WIDTH, foreground="white")],
            zorder=MAP_LABEL_ZORDER,
        )
        offset = _clearest_offset(label, renderer, placed, limit)
        label.xyann = offset
        placed.append(label.get_window_extent(renderer).padded(MAP_LABEL_PADDING))
        if math.hypot(*offset) >= MAP_LABEL_LEADER_MIN_POINTS:
            _draw_leader(ax, renderer, anchor, label)
        labels.append(label)

    return labels


def _anchor_box(ax, anchor, radius):
    """
    The pixel box a point feature's marker occupies, `radius` points across from its centre.
    """

    x, y = ax.transData.transform((anchor.x, anchor.y))
    pixels = radius * ax.figure.dpi / 72

    return Bbox.from_extents(x - pixels, y - pixels, x + pixels, y + pixels)


def _clearest_offset(label, renderer, placed, limit, steps=MAP_LABEL_NUDGE_STEPS):
    """
    The offset, in points, at which `label` clashes least with the labels already placed.

    Candidates are tried nearest first and the search stops at the first one that is clear, so a
    label only moves as far as it has to. Straying outside the axes counts as a clash, which keeps a
    label near the edge of the map from being nudged off it; an overlap is scored by area, so the
    fallback when nothing is clear is the least bad position rather than the last one tried.
    """

    best = None
    for distance in steps:
        for direction in [(0, 0)] if distance == 0 else MAP_LABEL_DIRECTIONS:
            offset = (direction[0] * distance, direction[1] * distance)
            label.xyann = offset
            extent = label.get_window_extent(renderer)
            clash = sum(_overlap_area(extent, other) for other in placed) + _area_outside(extent, limit)
            if clash == 0:
                return offset
            if best is None or clash < best[0]:
                best = (clash, offset)

    return best[1]


def _overlap_area(extent, other):
    """
    How much of `extent` overlaps `other`, in square pixels.
    """

    shared = Bbox.intersection(extent, other)

    return 0.0 if shared is None else shared.width * shared.height


def _area_outside(extent, limit):
    """
    How much of `extent` falls outside `limit`, in square pixels.
    """

    return extent.width * extent.height - _overlap_area(extent, limit)


def _draw_leader(ax, renderer, anchor, label):
    """
    Draw a hairline from a nudged label back to the feature it names.

    Only worth it once the label has moved far enough that which feature it belongs to is no longer
    obvious. It is drawn under the label, so the label's white halo hides the end of it and the line
    appears to stop at the text.
    """

    extent = label.get_window_extent(renderer)
    x, y = ax.transData.inverted().transform(((extent.x0 + extent.x1) / 2, (extent.y0 + extent.y1) / 2))
    ax.plot(
        [anchor.x, x],
        [anchor.y, y],
        color=MAP_LABEL_LEADER_COLOR,
        linewidth=MAP_LABEL_LEADER_WIDTH,
        solid_capstyle="round",
        zorder=MAP_LABEL_ZORDER - 1,
    )
