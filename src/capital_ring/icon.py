"""
The site's home-screen icon and favicon: a ring-topped fingerpost with two arms, a walker and a tree.

Simplified from a fuller signpost design so it still reads at home-screen and browser-tab size: flat
colours, two large arms and a big ring (the Capital Ring) on top. Drawn with Pillow rather than kept
as image files, so the build writes every size from one description and nothing binary sits in git.

Everything is laid out on a unit square (0 to 1, y downwards) and drawn at `SUPERSAMPLE` pixels
before being shrunk to each size, which smooths the edges. The background runs to the edges and
there is no transparency: iOS and Android round the corners themselves, and iOS shows transparent
pixels as black.
"""

import numpy as np
from PIL import Image, ImageDraw

SUPERSAMPLE = 2048

CREAM = (250, 246, 228)
WHITE = (255, 255, 255)

# The colourways. `ICON_STYLE` picks the one the site uses; "waymark" is the alternative, kept so
# switching is a one-word change.
#   background: one colour, or (top, bottom) for a vertical gradient
#   post: the post, the ring and the left arm; arm: the right arm; symbol: the walker and the tree
#   outline: the edging round every part, or None; collars: the bands on the post, or None
STYLES = {
    "sky": {
        "background": ((30, 122, 230), (170, 222, 252)),
        "post": (18, 62, 48),
        "arm": (58, 150, 72),
        "symbol": CREAM,
        "outline": CREAM,
        "collars": CREAM,
    },
    "waymark": {
        "background": (40, 112, 80),
        "post": WHITE,
        "arm": WHITE,
        "symbol": (40, 112, 80),
        "outline": None,
        "collars": None,
    },
}
ICON_STYLE = "sky"

# Files written into the site, by pixel size. 180 is what iOS uses for "Add to Home Screen".
ICON_FILES = {
    "apple-touch-icon.png": 180,
    "icon-192.png": 192,
    "icon-512.png": 512,
    "favicon-32.png": 32,
}

# The layout, in unit-square measures.
POST_X = 0.5
POST_HALF_WIDTH = 0.05
POST_TOP = 0.36
RING_Y = 0.215
RING_RADIUS = 0.15  # to its outer edge; Pillow draws the band inwards from there
RING_THICKNESS = 0.06
OUTLINE = 0.014  # edging width; the arms' is drawn centred on their edge, so a little wider
LEFT_ARM = (0.1, 0.42, 0.6)  # tip x, top, bottom
RIGHT_ARM = (0.9, 0.64, 0.82)
ARROW_POINT = 0.075  # how far the arrow point sticks out past the arm's square end
COLLARS = (0.355, 0.615)  # their tops
COLLAR_HEIGHT = 0.035
COLLAR_OVERHANG = 0.022


def _box(x0, y0, x1, y1, size):
    """
    A unit-square box in pixels at `size`.
    """

    return [x0 * size, y0 * size, x1 * size, y1 * size]


def _background(colours, size):
    """
    The background: one colour, or a vertical gradient from the first colour to the second.
    """

    if isinstance(colours[0], int):
        return Image.new("RGB", (size, size), colours)
    top, bottom = (np.array(c) for c in colours)
    t = np.linspace(0, 1, size)[:, None, None]
    gradient = top * (1 - t) + bottom * t

    return Image.fromarray(np.broadcast_to(gradient, (size, size, 3)).round().astype(np.uint8))


def draw_arm(draw, x_tip, top, bottom, fill, outline, size):
    """
    A finger sign from the post out to an arrow point at `x_tip`, edged if `outline` is given.
    """

    mid = (top + bottom) / 2
    point = ARROW_POINT if x_tip > POST_X else -ARROW_POINT
    shape = [(POST_X, top), (x_tip - point, top), (x_tip, mid), (x_tip - point, bottom), (POST_X, bottom)]
    shape = [(x * size, y * size) for x, y in shape]
    if outline:
        draw.polygon(shape, fill=fill, outline=outline, width=round(1.15 * OUTLINE * size))
    else:
        draw.polygon(shape, fill=fill)


def draw_walker(draw, cx, cy, height, colour, size, facing=-1):
    """
    A walking figure `height` tall, centred on (cx, cy), facing left (-1) or right (1).
    """

    width = round(0.1 * height * size)

    def point(u, v):
        """A point in the figure's own box, u and v running from -0.5 to 0.5."""
        return ((cx + facing * u * height) * size, (cy + v * height) * size)

    def limb(*points):
        """A thick line through figure points, with rounded ends and joints."""
        points = [point(*p) for p in points]
        draw.line(points, fill=colour, width=width, joint="curve")
        for x, y in points:
            draw.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=colour)

    head_x, head_y = point(0.1, -0.39)
    head = 0.105 * height * size
    draw.ellipse([head_x - head, head_y - head, head_x + head, head_y + head], fill=colour)
    shoulder, hip = (0.05, -0.2), (-0.02, 0.08)
    limb(shoulder, hip)
    limb(shoulder, (0.16, -0.03), (0.24, 0.08))  # front arm
    limb(shoulder, (-0.08, -0.04), (-0.17, 0.06))  # back arm
    limb(hip, (0.12, 0.27), (0.2, 0.47))  # front leg
    limb(hip, (-0.08, 0.29), (-0.24, 0.45))  # back leg


def draw_tree(draw, cx, cy, height, colour, size):
    """
    A round-crowned tree `height` tall, centred on (cx, cy): a trunk under four overlapping circles.
    """

    top = cy - height / 2
    trunk = 0.06 * height
    draw.rectangle(_box(cx - trunk, cy, cx + trunk, cy + height / 2, size), fill=colour)
    for dx, dy, r in [(0, 0.3, 0.3), (-0.22, 0.45, 0.22), (0.22, 0.45, 0.22), (0, 0.5, 0.25)]:
        x, y = cx + dx * height, top + dy * height
        draw.ellipse(_box(x - r * height, y - r * height, x + r * height, y + r * height, size), fill=colour)


def draw_post(draw, post, outline, collars, size):
    """
    The post with its ring on top, edged if `outline` is given, with bands round it if `collars` is.
    """

    if outline:
        draw.rectangle(_box(POST_X - POST_HALF_WIDTH - OUTLINE, POST_TOP, POST_X + POST_HALF_WIDTH + OUTLINE, 1.01,
                            size), fill=outline)
        edge = RING_RADIUS + OUTLINE
        draw.ellipse(_box(POST_X - edge, RING_Y - edge, POST_X + edge, RING_Y + edge, size),
                     outline=outline, width=round((RING_THICKNESS + 2 * OUTLINE) * size))
    draw.rectangle(_box(POST_X - POST_HALF_WIDTH, POST_TOP, POST_X + POST_HALF_WIDTH, 1.01, size), fill=post)
    edge = RING_RADIUS
    draw.ellipse(_box(POST_X - edge, RING_Y - edge, POST_X + edge, RING_Y + edge, size),
                 outline=post, width=round(RING_THICKNESS * size))
    if collars:
        half = POST_HALF_WIDTH + COLLAR_OVERHANG
        for top in COLLARS:
            draw.rounded_rectangle(_box(POST_X - half, top, POST_X + half, top + COLLAR_HEIGHT, size),
                                   radius=0.012 * size, fill=collars)
    else:
        # With no collar to hide the join, the post carries on up into the ring.
        neck = RING_Y + RING_RADIUS - RING_THICKNESS / 2
        draw.rectangle(_box(POST_X - POST_HALF_WIDTH, neck, POST_X + POST_HALF_WIDTH, POST_TOP + 0.01, size),
                       fill=post)


def draw_icon(size, style=ICON_STYLE):
    """
    The icon as a `size`-pixel square RGB image, in the colourway `style` from `STYLES`.
    """

    colours = STYLES[style]
    big = SUPERSAMPLE
    image = _background(colours["background"], big)
    draw = ImageDraw.Draw(image)
    draw_arm(draw, *LEFT_ARM, colours["post"], colours["outline"], big)
    draw_arm(draw, *RIGHT_ARM, colours["arm"], colours["outline"], big)
    draw_walker(draw, 0.3, 0.51, 0.145, colours["symbol"], big)
    draw_tree(draw, 0.7, 0.73, 0.13, colours["symbol"], big)
    draw_post(draw, colours["post"], colours["outline"], colours["collars"], big)

    return image.resize((size, size), Image.Resampling.LANCZOS)


def write_icons(site_dir, style=ICON_STYLE):
    """
    Write every size in `ICON_FILES` into `site_dir`.
    """

    for name, size in ICON_FILES.items():
        draw_icon(size, style).save(site_dir / name, optimize=True)
