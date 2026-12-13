"""Draw a part's side view for a part family generator.

Every number is inches in the part frame: +X from the cable-entry face
toward the mating face, +Y up, the origin on the axis at x = 0. This
module turns inches into SVG pixels (96 per inch) and flips Y, so a
generator never does either. ``revolve`` and ``sweep`` take the same
arguments as ``cad.revolve`` and ``cad.sweep``, so the drawing and the
STEP come from the same numbers.

``new`` starts a drawing. ``rect``, ``polygon``, ``circle``, ``revolve``,
``sweep``, and ``line`` add shapes in the order they are called, so the
last one is on top. ``flagnotes`` returns flagnote ``csys_children`` for
the outline drawn so far. ``save`` writes ``drawing.svg``.
"""

import math
import os


class Drawing:
    def __init__(self, pn):
        self.pn = pn
        self.shapes = []
        self.outlines = []


def new(pn: str) -> Drawing:
    """Start an empty side view for part number ``pn``.

    **Args:**
    - `pn` (str): The part number. It names the drawing group in the SVG.

    **Returns:**
    - `Drawing`: Pass it to the other functions in this module.
    """
    if not isinstance(pn, str) or not pn.strip():
        raise ValueError("pn must be a part number")
    return Drawing(pn.strip())


def _style(fill, stroke, stroke_width):
    return f'fill="{fill}" stroke="{stroke}" stroke-width="{stroke_width}"'


def rect(
    drawing: Drawing,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    fill: str,
    stroke: str = "#222222",
    stroke_width: float = 1.5,
) -> None:
    """Add a box from ``x0`` to ``x1`` and ``y0`` to ``y1``, inches.

    **Args:**
    - `drawing` (Drawing): From ``new``.
    - `x0` (float): Left edge, inches.
    - `x1` (float): Right edge, inches. Greater than ``x0``.
    - `y0` (float): Bottom edge, inches.
    - `y1` (float): Top edge, inches. Greater than ``y0``.
    - `fill` (str): Fill color, a name or ``#RRGGBB``.
    - `stroke` (str): Outline color.
    - `stroke_width` (float): Outline width in pixels.
    """
    if not x1 > x0 or not y1 > y0:
        raise ValueError(f"rect needs x0 < x1 and y0 < y1, got x {x0}..{x1}, y {y0}..{y1}")
    drawing.shapes.append(
        f'<rect x="{x0 * 96:.2f}" y="{-y1 * 96:.2f}" width="{(x1 - x0) * 96:.2f}" '
        f'height="{(y1 - y0) * 96:.2f}" {_style(fill, stroke, stroke_width)}/>'
    )
    drawing.outlines.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def polygon(
    drawing: Drawing,
    points: list,
    fill: str,
    stroke: str = "#222222",
    stroke_width: float = 1.5,
) -> None:
    """Add a closed shape through ``points``, each ``(x, y)`` inches.

    **Args:**
    - `drawing` (Drawing): From ``new``.
    - `points` (list): At least three ``(x, y)`` corners, inches.
    - `fill` (str): Fill color, a name or ``#RRGGBB``.
    - `stroke` (str): Outline color.
    - `stroke_width` (float): Outline width in pixels.
    """
    points = [(float(x), float(y)) for x, y in points]
    if len(points) < 3:
        raise ValueError("polygon needs at least 3 points")
    attr = " ".join(f"{x * 96:.2f},{-y * 96:.2f}" for x, y in points)
    drawing.shapes.append(f'<polygon points="{attr}" {_style(fill, stroke, stroke_width)}/>')
    drawing.outlines.append(points)


def circle(
    drawing: Drawing,
    x: float,
    y: float,
    radius: float,
    fill: str,
    stroke: str = "#222222",
    stroke_width: float = 1.5,
) -> None:
    """Add a circle centered on ``(x, y)``, inches.

    **Args:**
    - `drawing` (Drawing): From ``new``.
    - `x` (float): Center, inches.
    - `y` (float): Center, inches.
    - `radius` (float): Radius, inches. Greater than zero.
    - `fill` (str): Fill color, a name or ``#RRGGBB``.
    - `stroke` (str): Outline color.
    - `stroke_width` (float): Outline width in pixels.
    """
    if not radius > 0:
        raise ValueError("circle radius must be greater than zero")
    drawing.shapes.append(
        f'<circle cx="{x * 96:.2f}" cy="{-y * 96:.2f}" r="{radius * 96:.2f}" '
        f"{_style(fill, stroke, stroke_width)}/>"
    )
    drawing.outlines.append(
        [(x + radius * math.cos(2 * math.pi * k / 32), y + radius * math.sin(2 * math.pi * k / 32)) for k in range(32)]
    )


def revolve(
    drawing: Drawing,
    stations: list,
    fill: str,
    stroke: str = "#222222",
    stroke_width: float = 1.5,
) -> None:
    """Add the side view of a round body: ``(x, radius)`` stations about the axis.

    Takes the same stations as ``cad.revolve``. The outline runs along the
    top at +radius and back along the bottom at -radius.

    **Args:**
    - `drawing` (Drawing): From ``new``.
    - `stations` (list): ``(x, radius)`` pairs, inches, in order along the axis.
    - `fill` (str): Fill color, a name or ``#RRGGBB``.
    - `stroke` (str): Outline color.
    - `stroke_width` (float): Outline width in pixels.
    """
    stations = [(float(x), float(r)) for x, r in stations]
    if len(stations) < 2:
        raise ValueError("revolve needs at least two stations")
    for x, r in stations:
        if not r > 0:
            raise ValueError(f"revolve radius must be greater than zero, got {r} at x = {x}")
    points = [(x, r) for x, r in stations] + [(x, -r) for x, r in reversed(stations)]
    polygon(drawing, points, fill, stroke, stroke_width)


def sweep(
    drawing: Drawing,
    points: list,
    radii: list,
    fill: str,
    stroke: str = "#222222",
    stroke_width: float = 1.5,
) -> None:
    """Add the side view of a round tube that follows ``points``.

    Takes the same arguments as ``cad.sweep``, with every point at z = 0.
    At each point the section is offset by its radius, square to the
    direction halfway between the segment in and the segment out. A sharp
    bend therefore pinches; put two or three points around a bend. Keep the
    bend radius larger than the tube radius, or the inside of the bend
    folds over itself.

    **Args:**
    - `drawing` (Drawing): From ``new``.
    - `points` (list): Centerline points, ``(x, y)`` or ``(x, y, 0)``, inches.
    - `radii` (list): Radius at each point, inches.
    - `fill` (str): Fill color, a name or ``#RRGGBB``.
    - `stroke` (str): Outline color.
    - `stroke_width` (float): Outline width in pixels.
    """
    if len(points) != len(radii) or len(points) < 2:
        raise ValueError("sweep needs matching points and radii, at least two of each")
    centers = []
    for point in points:
        if len(point) == 3 and abs(float(point[2])) > 1e-9:
            raise ValueError("a drawn sweep must stay in the z = 0 plane")
        centers.append((float(point[0]), float(point[1])))
    left, right = [], []
    for i, (x, y) in enumerate(centers):
        before = centers[max(i - 1, 0)]
        after = centers[min(i + 1, len(centers) - 1)]
        dx, dy = after[0] - before[0], after[1] - before[1]
        length = math.hypot(dx, dy)
        if length < 1e-12:
            raise ValueError("sweep has two points in the same place")
        nx, ny = -dy / length, dx / length
        r = float(radii[i])
        if not r > 0:
            raise ValueError(f"sweep radius must be greater than zero, got {r}")
        left.append((x + nx * r, y + ny * r))
        right.append((x - nx * r, y - ny * r))
    polygon(drawing, left + list(reversed(right)), fill, stroke, stroke_width)


def line(
    drawing: Drawing,
    start: tuple,
    end: tuple,
    stroke: str = "#222222",
    stroke_width: float = 1.0,
) -> None:
    """Add a line from ``start`` to ``end``, each ``(x, y)`` inches.

    Use it for knurl, threads, and seams inside a body. A line is not part
    of the outline that ``flagnotes`` aims at.

    **Args:**
    - `drawing` (Drawing): From ``new``.
    - `start` (tuple): ``(x, y)`` inches.
    - `end` (tuple): ``(x, y)`` inches.
    - `stroke` (str): Line color.
    - `stroke_width` (float): Line width in pixels.
    """
    drawing.shapes.append(
        f'<line x1="{start[0] * 96:.2f}" y1="{-start[1] * 96:.2f}" '
        f'x2="{end[0] * 96:.2f}" y2="{-end[1] * 96:.2f}" '
        f'stroke="{stroke}" stroke-width="{stroke_width}"/>'
    )


def flagnotes(
    drawing: Drawing,
    angles: list = None,
    offset: float = 0.5,
    center: tuple = None,
) -> dict:
    """Flagnote ``csys_children`` for the outline drawn so far.

    A ray leaves ``center`` at each angle. Its leader ends at the farthest
    place the ray crosses any drawn shape, so it lands on the outside
    outline. Every balloon sits on one circle, ``offset`` inches past the
    farthest leader, so no balloon is on the part. An angle whose ray
    misses every shape is skipped, and the rest are numbered in order.
    Values are cartesian ``x``/``y`` inches. Merge the result into
    ``csys_children``.

    **Args:**
    - `drawing` (Drawing): From ``new``, with its shapes already added.
    - `angles` (list): Degrees, counterclockwise from +X. Defaults to 0, 15, -15, 30, -30, ... 90, -90.
    - `offset` (float): Inches from the farthest leader out to the balloon circle.
    - `center` (tuple): ``(x, y)`` inches the rays leave from. Defaults to the middle of the drawn shapes. Pick a point inside the body for an L-shaped part.

    **Returns:**
    - `dict`: ``leader_center``, ``flagnote-N``, and ``flagnote-N-leader_dest`` children.
    """
    if not drawing.outlines:
        raise ValueError("draw the part before placing flagnotes")
    if angles is None:
        angles = [0, 15, -15, 30, -30, 45, -45, 60, -60, 75, -75, 90, -90]
    if center is None:
        xs = [x for outline in drawing.outlines for x, _y in outline]
        ys = [y for outline in drawing.outlines for _x, y in outline]
        center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    cx, cy = float(center[0]), float(center[1])

    leaders = []
    for angle in angles:
        dx, dy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        farthest = None
        for outline in drawing.outlines:
            for i in range(len(outline)):
                (ax, ay), (bx, by) = outline[i], outline[(i + 1) % len(outline)]
                ex, ey = bx - ax, by - ay
                det = dx * ey - dy * ex
                if abs(det) < 1e-12:
                    continue
                t = ((ax - cx) * ey - (ay - cy) * ex) / det
                u = ((ax - cx) * dy - (ay - cy) * dx) / det
                if t > 1e-6 and -1e-9 <= u <= 1 + 1e-9 and (farthest is None or t > farthest):
                    farthest = t
        if farthest is not None:
            leaders.append((angle, farthest))
    if not leaders:
        raise ValueError("no flagnote ray reached the outline; pass a center inside the part")

    balloon = max(distance for _angle, distance in leaders) + offset
    children = {"leader_center": {"x": round(cx, 4), "y": round(cy, 4), "rotation": 0}}
    for number, (angle, distance) in enumerate(leaders, start=1):
        dx, dy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        children[f"flagnote-{number}"] = {
            "x": round(cx + balloon * dx, 4),
            "y": round(cy + balloon * dy, 4),
            "rotation": 0,
        }
        children[f"flagnote-{number}-leader_dest"] = {
            "x": round(cx + distance * dx, 4),
            "y": round(cy + distance * dy, 4),
            "rotation": 0,
        }
    return children


def save(drawing: Drawing, path: str) -> None:
    """Write the drawing as a 400 x 400 ``drawing.svg`` the part build reads.

    The shapes go inside ``{pn}-drawing-contents-start``, at their part-frame
    position, with no transform.

    **Args:**
    - `drawing` (Drawing): From ``new``, with its shapes added.
    - `path` (str): Where to write, usually ``{rev folder}/drawing.svg``.
    """
    if not drawing.shapes:
        raise ValueError("no shapes to save")
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    group = f"{drawing.pn}-drawing"
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="400" height="400">',
        f'  <g id="{group}-contents-start">',
    ]
    lines += ["    " + shape for shape in drawing.shapes]
    lines += [
        "  </g>",
        f'  <g id="{group}-contents-end">',
        "  </g>",
        "</svg>",
    ]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
