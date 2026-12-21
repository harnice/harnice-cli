import html
import os
import re
import math

from harnice import cli
from harnice.utils import appearance


# Printed text sizes in px on a 96 dpi sheet (1 pt = 96 / 72 px). Every text a
# drawing puts on a PDF at its default scale uses one of these two sizes.
TEXT_SIZE_PX = 8 * 96 / 72  # 8 pt
TRACE_LABEL_SIZE_PX = 4 * 96 / 72  # 4 pt, printed trace overlay labels

# Arial widths of the characters from space to "~", in 1/1000 of the font size.
# Kept here so a table wraps the same on a computer without Arial.
_ARIAL_CHAR_WIDTHS = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
]

# Defaults for harness Analyze overlays and system block-diagram traces.
# ``trace_overlay_style`` starts as a copy of this at each build. A script
# writes that object; ``regenerate_trace_overlays`` writes it and redraws.
# Trace thickness is in inches (``draw_styled_path`` multiplies by 96). The
# other lengths are SVG user units in the same space as the network.
TRACE_OVERLAY_STYLE = {
    "label_font_size": TRACE_LABEL_SIZE_PX,
    "segment_spacing": 1.5,
    "stroke_width": 0.5 / 96,
    "min_label_segment_length": None,
    # Harness trace labels on a system block diagram. None makes their boxes
    # two harness trace widths tall.
    "harness_label_font_size": None,
    "network_segment_stroke_width": 1.8,
    "network_segment_font_size": 11,
    "network_node_radius": 2.2,
    "network_node_font_size": 10,
}

# Keys whose None is a setting, not "restore the default".
_TRACE_OVERLAY_STYLE_NONE_OK = ("min_label_segment_length", "harness_label_font_size")

class _TraceOverlayStyle:
    """Live overlay style for the build that is running.

    Harness and system builds reset this to the defaults before the script.
    Read it with ``trace_overlay_style()`` or ``trace_overlay_style.stroke_width``.
    Write it with an attribute, an item, or ``update``. A later conductor or
    cable layout drawing, and the block diagram copied into a PDF, use the
    values still set when they run. The Analyze overlays and the block diagram
    file are drawn again after the script with whatever is left.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        """Restore every key to the defaults."""
        object.__setattr__(self, "_values", dict(TRACE_OVERLAY_STYLE))

    def _merge(self, base, style):
        """Return ``base`` with ``style`` applied. Does not store it."""
        if not isinstance(style, dict):
            raise TypeError(
                "trace overlay style must be a dict; "
                f"got {type(style).__name__}"
            )
        unknown = [str(key) for key in style if key not in TRACE_OVERLAY_STYLE]
        if unknown:
            known = ", ".join(TRACE_OVERLAY_STYLE)
            raise ValueError(
                "unknown trace overlay style keys: "
                + ", ".join(unknown)
                + f". Keys are: {known}"
            )
        merged = dict(base)
        for key, value in style.items():
            if value is None and key not in _TRACE_OVERLAY_STYLE_NONE_OK:
                merged[key] = TRACE_OVERLAY_STYLE[key]
                continue
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float))
            ):
                none_ok = " or None" if key in _TRACE_OVERLAY_STYLE_NONE_OK else ""
                raise TypeError(
                    f"trace overlay style {key} must be a number{none_ok}; "
                    f"got {value!r}"
                )
            if value is not None and not math.isfinite(float(value)):
                raise ValueError(f"trace overlay style {key} must be a finite number")
            merged[key] = value
        return merged

    def __call__(self, style=None):
        """Copy of the style. A dict changes only the returned copy."""
        if style is None:
            return dict(self._values)
        return self._merge(self._values, style)

    def keys(self):
        return self._values.keys()

    def __getitem__(self, key):
        if key not in TRACE_OVERLAY_STYLE:
            raise KeyError(key)
        return self._values[key]

    def __setitem__(self, key, value):
        self.update({key: value})

    def __getattr__(self, key):
        if key in TRACE_OVERLAY_STYLE:
            return self._values[key]
        raise AttributeError(key)

    def __setattr__(self, key, value):
        if key in TRACE_OVERLAY_STYLE:
            self.update({key: value})
            return
        object.__setattr__(self, key, value)

    def update(self, style):
        """Merge ``style`` into the live values. ``None`` restores a key's default, except ``min_label_segment_length``."""
        object.__setattr__(self, "_values", self._merge(self._values, style))
        return self


# Reset to the defaults at the start of each harness or system build.
trace_overlay_style = _TraceOverlayStyle()


# Placed by the build-instructions ribbon. Keys match TRACE_OVERLAY_STYLE.
REGENERATE_TRACE_OVERLAYS_SNIPPET = """\
svg_utils.regenerate_trace_overlays(
    style={
        # Live style for this build. Assign svg_utils.trace_overlay_style.stroke_width
        # or call .update({...}) to change it without redrawing. A later conductor
        # or cable layout, and the block diagram copied into a PDF, read it then.
        # A key left at its default keeps that sheet's existing number.
        # This call also redraws the overlays now. After the script they are drawn
        # again with whatever is still set.
        "label_font_size": 4 * 96 / 72,  # 4 pt printed, SVG user units
        "segment_spacing": 1.5,  # gap between parallel traces, network units
        "stroke_width": 0.5 / 96,  # inches
        "min_label_segment_length": None,  # None sizes this from the network span
        "harness_label_font_size": None,  # None: boxes two harness trace widths tall
        # Harness Analyze skeleton. A system block diagram ignores these.
        "network_segment_stroke_width": 1.8,
        "network_segment_font_size": 11,
        "network_node_radius": 2.2,
        "network_node_font_size": 10,
    },
)
"""


def regenerate_trace_overlays(style=None):
    """
    Use this when a harness or system build should regenerate trace overlays now, or change their font size, spacing, and thickness partway through the script.

    Harness builds write the Analyze overlays: the network skeleton, conductor
    traces, and cable traces. System builds replace the block-diagram
    ``applied-traces`` layers. The build draws these again after the script
    finishes, using whatever ``trace_overlay_style`` still holds.

    The same object is what a conductor or cable layout drawing reads, and what
    is drawn onto the block diagram when a PDF copies it. Write it without
    redrawing by assigning ``svg_utils.trace_overlay_style.stroke_width`` or
    calling ``svg_utils.trace_overlay_style.update({...})``. Set the numbers
    before that drawing runs. Write the saved defaults back afterward when the
    GUI should keep them. A key left at its overlay default keeps the sheet
    drawing's existing thickness, spacing, or label size. ``stroke_width`` is
    inches. On those sheets, ``segment_spacing`` and ``label_font_size`` are
    in the drawing's own units (the layout label size is the printed px size).

    Omit ``style`` to regenerate with the style already set. Keys you leave out
    keep their current values. ``None`` restores a key's default, except
    ``min_label_segment_length``, where ``None`` means the length is chosen
    from the network span, and ``harness_label_font_size``, where ``None``
    makes harness label boxes two harness trace widths tall. The ribbon inserts this call with every key filled
    in. ``dict(svg_utils.trace_overlay_style)`` is the current style;
    ``dict(svg_utils.TRACE_OVERLAY_STYLE)`` is the starting point.

    **Args:**
    - `style` (dict, optional): Overlay settings.
        - `label_font_size`: trace label height in SVG user units. Default ``4 * 96 / 72`` (4 pt on a 96 dpi sheet).
        - `segment_spacing`: gap between parallel traces, in network units. Default ``1.5``.
        - `stroke_width`: trace thickness in inches. Default ``0.5 / 96``.
        - `min_label_segment_length`: shortest sub-segment that gets a midpoint label, in network units. Default ``None`` (from the network span).
        - `harness_label_font_size`: harness trace label height on a system block diagram, in SVG user units. Default ``None`` (label boxes two harness trace widths tall).
        - `network_segment_stroke_width`: harness Analyze segment stroke, in SVG user units. Default ``1.8``. A system block diagram ignores this.
        - `network_segment_font_size`: harness Analyze segment-id label size. Default ``11``.
        - `network_node_radius`: harness Analyze node marker radius. Default ``2.2``.
        - `network_node_font_size`: harness Analyze node-id label size. Default ``10``.

    **Returns:**
    - `dict`: Paths written. A harness returns ``flattened network svg``,
      ``circuits overlay``, ``cable overlay``, and ``trace overlays``.
      A system returns ``block diagram``.

    **Raises:**
    - `TypeError`: If ``style`` is not a dict, or a value is not a number.
    - `ValueError`: If ``style`` contains an unknown key, or this build is not a harness or system.
    """
    from harnice import state

    if style is not None:
        trace_overlay_style._merge(trace_overlay_style._values, style)
    project_type = getattr(state, "project_type", None)
    if project_type == "harness":
        writer_name = "harness"
    elif project_type == "system":
        writer_name = "system"
    else:
        raise ValueError(
            "svg_utils.regenerate_trace_overlays regenerates harness Analyze overlays "
            "or system block-diagram traces. "
            f"This project type is {project_type!r}."
        )
    if style is not None:
        trace_overlay_style.update(style)
    if writer_name == "harness":
        from harnice.lists import flattened_network

        return flattened_network.write_trace_overlays_svg()
    from harnice import fileio
    from harnice.utils import system_utils

    bd_path = fileio.path("block diagram")
    with open(bd_path, "r", encoding="utf-8") as f:
        original = f.read()
    updated = system_utils.apply_block_diagram_trace_overlays(original)
    if updated != original:
        from harnice.utils import block_diagram_utils

        block_diagram_utils.write_block_diagram_svg(bd_path, updated)
    return {"block diagram": bd_path}


def add_entire_svg_file_contents_to_group(filepath, new_group_name):
    """
    Use this when a build that is writing an SVG needs the contents of another SVG file wrapped in a new group.

    Wraps the entire contents of an SVG file in a new group element.

    Reads an SVG file, extracts its inner content (everything between `<svg>` tags),
    and wraps it in a new group element with start and end markers. The original
    file is modified in place.

    **Args:**
    - `filepath` (str): Path to the SVG file to modify.
    - `new_group_name` (str): Name to use for the new group element (will create
        `{new_group_name}-contents-start` and `{new_group_name}-contents-end` markers).

    **Raises:**
    - `ValueError`: If the file does not appear to be a valid SVG or has no inner contents.
    """
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as file:
                svg_content = file.read()

            match = re.search(r"<svg[^>]*>(.*?)</svg>", svg_content, re.DOTALL)
            if not match:
                raise ValueError(
                    "File does not appear to be a valid SVG or has no inner contents."
                )
            inner_content = match.group(1).strip()

            updated_svg_content = (
                f'<svg xmlns="http://www.w3.org/2000/svg">\n'
                f'  <g id="{new_group_name}-contents-start">\n'
                f"    {inner_content}\n"
                f"  </g>\n"
                f'  <g id="{new_group_name}-contents-end"></g>\n'
                f"</svg>\n"
            )

            with open(filepath, "w", encoding="utf-8") as file:
                file.write(updated_svg_content)

        except Exception as e:
            cli.warn(
                f"could not add contents of {os.path.basename(filepath)} "
                f"to a new group {new_group_name}: {e}"
            )
    else:
        cli.warn(
            f"could not add contents of {os.path.basename(filepath)} "
            "to a new group; file does not exist"
        )


def find_and_replace_svg_group(
    source_svg_filepath,
    source_group_name,
    destination_svg_filepath,
    destination_group_name,
):
    """
    Use this when a build that is writing an SVG needs one group's contents copied from another file, replacing that group.

    Copies SVG group content from one file to another, replacing existing group content.

    Extracts the content between group markers in a source SVG file and replaces
    the content between corresponding markers in a destination SVG file. The group
    markers are identified by `{group_name}-contents-start` and `{group_name}-contents-end` IDs.
    Namespace prefixes the copied content uses, such as `xlink`, are declared on the
    destination's root tag when missing.

    **Args:**
    - `source_svg_filepath` (str): Path to the source SVG file containing the group to copy.
    - `source_group_name` (str): Name of the source group to extract content from.
    - `destination_svg_filepath` (str): Path to the destination SVG file to modify.
    - `destination_group_name` (str): Name of the destination group to replace content in.

    **Returns:**
    - `int`: Always returns `1` (success indicator).

    **Raises:**
    - `ValueError`: If any of the required group markers are not found in the source
        or destination files.
    """
    with open(source_svg_filepath, "r", encoding="utf-8") as source_file:
        source_svg_content = source_file.read()
    with open(destination_svg_filepath, "r", encoding="utf-8") as target_file:
        target_svg_content = target_file.read()

    source_start_tag = f'id="{source_group_name}-contents-start"'
    source_end_tag = f'id="{source_group_name}-contents-end"'
    dest_start_tag = f'id="{destination_group_name}-contents-start"'
    dest_end_tag = f'id="{destination_group_name}-contents-end"'

    source_start_index = source_svg_content.find(source_start_tag)
    if source_start_index == -1:
        raise ValueError(
            f"Source start tag <{source_start_tag}> not found in <{source_svg_filepath}>."
        )
    source_start_index = source_svg_content.find(">", source_start_index) + 1

    source_end_index = source_svg_content.find(source_end_tag)
    if source_end_index == -1:
        raise ValueError(
            f"Source end tag <{source_end_tag}> not found in <{source_svg_filepath}>."
        )
    source_end_index = source_svg_content.rfind("<", 0, source_end_index)

    dest_start_index = target_svg_content.find(dest_start_tag)
    if dest_start_index == -1:
        raise ValueError(
            f"Target start tag <{dest_start_tag}> not found in <{destination_svg_filepath}>."
        )
    dest_start_index = target_svg_content.find(">", dest_start_index) + 1

    dest_end_index = target_svg_content.find(dest_end_tag)
    if dest_end_index == -1:
        raise ValueError(
            f"Target end tag <{dest_end_tag}> not found in <{destination_svg_filepath}>."
        )
    dest_end_index = target_svg_content.rfind("<", 0, dest_end_index)

    replacement_group_content = source_svg_content[source_start_index:source_end_index]

    updated_svg_content = (
        target_svg_content[:dest_start_index]
        + replacement_group_content
        + target_svg_content[dest_end_index:]
    )

    # Declare the prefixes the copied content uses (such as xlink:href) on the
    # destination's root tag. Without that the file is not valid XML.
    source_root = re.search(r"<svg\b[^>]*>", source_svg_content)
    if source_root:
        for prefix, uri in re.findall(r'\sxmlns:([\w.-]+)="([^"]*)"', source_root.group(0)):
            if not re.search(rf"[\s</]{re.escape(prefix)}:", replacement_group_content):
                continue
            target_root = re.search(r"<svg\b[^>]*>", updated_svg_content)
            if target_root and f"xmlns:{prefix}=" not in target_root.group(0):
                insert_at = target_root.start() + len("<svg")
                updated_svg_content = (
                    updated_svg_content[:insert_at]
                    + f' xmlns:{prefix}="{uri}"'
                    + updated_svg_content[insert_at:]
                )

    with open(destination_svg_filepath, "w", encoding="utf-8") as updated_file:
        updated_file.write(updated_svg_content)

    return 1


def _cubic_controls(p0, p1):
    # Half-chord handle along each tangent. A tangent facing back along
    # the chord gets no handle.
    x0 = p0["x"]
    y0 = p0["y"]
    x1 = p1["x"]
    y1 = p1["y"]
    dx = x1 - x0
    dy = y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 1e-9:
        return x0, y0, x1, y1
    t0 = math.radians(p0.get("tangent", 0.0) or 0.0)
    t1 = math.radians(p1.get("tangent", 0.0) or 0.0)
    chord = math.atan2(dy, dx)
    d0 = t0 - chord
    d1 = t1 - chord
    ctrl0 = 0.0 if math.cos(d0) < -1e-6 else dist * 0.5
    ctrl1 = 0.0 if math.cos(d1) < -1e-6 else dist * 0.5
    # Where the two tangent lines meet ahead of the span, a handle as long as
    # the distance to that corner hugs it, and a longer one bulges past it.
    u0x, u0y = math.cos(t0), math.sin(t0)
    u1x, u1y = math.cos(t1), math.sin(t1)
    cross = u0x * u1y - u0y * u1x
    if abs(cross) > 1e-9:
        to_corner0 = (dx * u1y - dy * u1x) / cross
        to_corner1 = (u0x * dy - u0y * dx) / cross
        if to_corner0 > 1e-9 * dist and to_corner1 > 1e-9 * dist:
            # 0.5523 of the way to the corner is a circular arc when the two
            # legs are equal, rounder than a curve that hugs the corner.
            ctrl0 = min(ctrl0, 0.5523 * to_corner0)
            ctrl1 = min(ctrl1, 0.5523 * to_corner1)
    return (
        x0 + math.cos(t0) * ctrl0,
        y0 + math.sin(t0) * ctrl0,
        x1 - math.cos(t1) * ctrl1,
        y1 - math.sin(t1) * ctrl1,
    )


def _even_turns(points, widths=None):
    """Points with a straight run added before each turn whose two legs differ.

    Where the two tangent lines of a span meet ahead of it, the longer leg runs
    straight until it is as long as the shorter one, so the turn is an even arc
    with the shorter leg as its radius. The shorter leg first takes up to half
    of a straight run next to it, so the arc is as wide as there is room for. ``widths`` (one per point) gets the
    width of the point each new one runs straight from. Returns
    ``(points, widths)``.
    """

    def legs(p0, p1):
        """Distances from p0 and p1 to where their tangent lines meet ahead, or None."""
        dx, dy = p1["x"] - p0["x"], p1["y"] - p0["y"]
        dist = math.hypot(dx, dy)
        t0 = math.radians(p0.get("tangent", 0.0) or 0.0)
        t1 = math.radians(p1.get("tangent", 0.0) or 0.0)
        cross = math.cos(t0) * math.sin(t1) - math.sin(t0) * math.cos(t1)
        if dist < 1e-9 or abs(cross) < 1e-9:
            return None
        leg0 = (dx * math.sin(t1) - dy * math.cos(t1)) / cross
        leg1 = (math.cos(t0) * dy - math.sin(t0) * dx) / cross
        if leg0 > 1e-9 * dist and leg1 > 1e-9 * dist:
            return leg0, leg1
        return None

    def straight_run(p0, p1):
        """Length of a straight run from p0 to p1 along their shared tangent, else 0."""
        t0 = math.radians(p0.get("tangent", 0.0) or 0.0)
        if abs(math.sin(math.radians((p1.get("tangent", 0.0) or 0.0)) - t0)) > 1e-6:
            return 0.0
        dx, dy = p1["x"] - p0["x"], p1["y"] - p0["y"]
        along = dx * math.cos(t0) + dy * math.sin(t0)
        if along <= 0 or abs(dy * math.cos(t0) - dx * math.sin(t0)) > 1e-6 * max(along, 1.0):
            return 0.0
        return along

    # A turn whose short leg ends where a straight run starts (or begins where
    # one ends) may use up to half that run, so the arc is wider. A trace's own
    # two ends stay where they are.
    points = [dict(point) for point in points]
    runs = [straight_run(points[i], points[i + 1]) for i in range(len(points) - 1)]
    for i in range(len(points) - 1):
        turn = legs(points[i], points[i + 1])
        if turn is None:
            continue
        leg0, leg1 = turn
        if leg1 < leg0 and i + 2 < len(points) and runs[i + 1] > 0:
            move = min(leg0 - leg1, runs[i + 1] / 2)
            t = math.radians(points[i + 1].get("tangent", 0.0) or 0.0)
            points[i + 1]["x"] += math.cos(t) * move
            points[i + 1]["y"] += math.sin(t) * move
            runs[i + 1] -= move
        elif leg0 < leg1 and i >= 1 and runs[i - 1] > 0:
            move = min(leg1 - leg0, runs[i - 1] / 2)
            t = math.radians(points[i].get("tangent", 0.0) or 0.0)
            points[i]["x"] -= math.cos(t) * move
            points[i]["y"] -= math.sin(t) * move
            runs[i - 1] -= move

    out = [points[0]] if points else []
    out_widths = [widths[0]] if widths else None
    for i in range(len(points) - 1):
        p0, p1 = points[i], points[i + 1]
        dx, dy = p1["x"] - p0["x"], p1["y"] - p0["y"]
        dist = math.hypot(dx, dy)
        t0 = math.radians(p0.get("tangent", 0.0) or 0.0)
        t1 = math.radians(p1.get("tangent", 0.0) or 0.0)
        u0x, u0y = math.cos(t0), math.sin(t0)
        u1x, u1y = math.cos(t1), math.sin(t1)
        cross = u0x * u1y - u0y * u1x
        added = None
        if dist > 1e-9 and abs(cross) > 1e-9:
            leg0 = (dx * u1y - dy * u1x) / cross
            leg1 = (u0x * dy - u0y * dx) / cross
            if leg0 > 1e-9 * dist and leg1 > 1e-9 * dist:
                if leg0 - leg1 > 1e-6 * dist:
                    run = leg0 - leg1
                    added = (dict(p0, x=p0["x"] + u0x * run, y=p0["y"] + u0y * run), i, True)
                elif leg1 - leg0 > 1e-6 * dist:
                    run = leg1 - leg0
                    added = (dict(p1, x=p1["x"] - u1x * run, y=p1["y"] - u1y * run), i + 1, False)
        if added:
            point, from_index, _before = added
            out.append(point)
            if out_widths is not None:
                out_widths.append(widths[from_index])
        out.append(p1)
        if out_widths is not None:
            out_widths.append(widths[i + 1])
    return out, out_widths


# Drawn in place of an appearance that is missing or has no base_color.
PLACEHOLDER_APPEARANCE = {
    "base_color": "red",
    "perpstripe": ["orange", "yellow", "green", "blue", "purple"],
}


def draw_styled_path(
    spline_points, stroke_width_inches, appearance_dict, local_group, linecap="round"
):
    """
    Use this when a build that is writing an SVG needs a styled spline added to the current group.

    Adds a styled spline path to the local group.
    Call as if you were appending any other element to an svg group.

    Spline points are a list of dictionaries with x and y coordinates. [{"x": 0, "y": 0, "tangent": 0}, {"x": 1, "y": 1, "tangent": 0}]
    Each span is a cubic with a half-chord handle along each point's travel
    tangent. A tangent that faces back along the chord gets no handle, so the
    span cannot loop. Where the two tangent lines meet ahead of the span, the
    longer leg runs straight until both legs are equal, and the turn is a
    circular arc (handles 0.5523 of the way to the corner).
    Plots physical geometry from an engineering appearance dict (conductor, cable,
    segment). Keys: base_color, outline_color, parallelstripe, perpstripe, slash_lines.
    Slash lines: direction, angle, step, color, slash_width_inches.

    Do not pass a drafting style (fill_color / stroke_color / text_color).

    If ``appearance_dict`` is missing/empty, or if it does not define ``base_color``,
    a rainbow placeholder spline is drawn.

    ``linecap`` is the SVG ``stroke-linecap`` for the path ends: ``"round"`` (default),
    ``"butt"`` for square ends that stop at the end points, or ``"square"``.
    """

    parsed_appearance = appearance.parse(appearance_dict) if appearance_dict else None
    if not parsed_appearance or not parsed_appearance.get("base_color"):
        appearance_dict = appearance.parse(PLACEHOLDER_APPEARANCE)
        stroke_width_inches = 0.01
    else:
        appearance_dict = parsed_appearance
    spline_points, _widths = _even_turns(spline_points)

    # ---------------------------------------------------------------------
    # --- spline_to_path
    # ---------------------------------------------------------------------
    def spline_to_path(points):
        if len(points) < 2:
            return ""
        path = f"M {points[0]['x']:.3f},{-points[0]['y']:.3f}"
        for i in range(len(points) - 1):
            p0, p1 = points[i], points[i + 1]
            c1x, c1y, c2x, c2y = _cubic_controls(p0, p1)
            path += f" C {c1x:.3f},{-c1y:.3f} {c2x:.3f},{-c2y:.3f} {p1['x']:.3f},{-p1['y']:.3f}"
        return path

    # ---------------------------------------------------------------------
    # --- draw consistent slanted hatches (twisted wire)
    # ---------------------------------------------------------------------
    def draw_slash_lines(points, slash_lines_dict):
        if slash_lines_dict.get("direction") in ("RH", "LH"):
            if slash_lines_dict.get("angle") is not None:
                angle_slant = slash_lines_dict.get("angle")
            else:
                angle_slant = 20
            if slash_lines_dict.get("step") is not None:
                step_dist = slash_lines_dict.get("step")
            else:
                step_dist = stroke_width * 3
            if slash_lines_dict.get("color") is not None:
                color_line = slash_lines_dict.get("color")
            else:
                color_line = "black"
            if slash_lines_dict.get("color") is not None:
                color_line = slash_lines_dict.get("color")
            else:
                color_line = "black"
            if slash_lines_dict.get("slash_width_inches") is not None:
                slash_width = slash_lines_dict.get("slash_width_inches") * 96
            else:
                slash_width = 0.25

        line_elements = []

        def bezier_eval(p0, c1, c2, p1, t):
            mt = 1 - t
            x = (
                (mt**3) * p0[0]
                + 3 * (mt**2) * t * c1[0]
                + 3 * mt * (t**2) * c2[0]
                + (t**3) * p1[0]
            )
            y = (
                (mt**3) * p0[1]
                + 3 * (mt**2) * t * c1[1]
                + 3 * mt * (t**2) * c2[1]
                + (t**3) * p1[1]
            )
            dx = (
                3 * (mt**2) * (c1[0] - p0[0])
                + 6 * mt * t * (c2[0] - c1[0])
                + 3 * (t**2) * (p1[0] - c2[0])
            )
            dy = (
                3 * (mt**2) * (c1[1] - p0[1])
                + 6 * mt * t * (c2[1] - c1[1])
                + 3 * (t**2) * (p1[1] - c2[1])
            )
            return {"x": x, "y": y, "tangent": math.degrees(math.atan2(dy, dx))}

        def bezier_length(p0, c1, c2, p1, samples=80):
            prev = bezier_eval(p0, c1, c2, p1, 0)
            L = 0.0
            for i in range(1, samples + 1):
                t = i / samples
                pt = bezier_eval(p0, c1, c2, p1, t)
                L += math.hypot(pt["x"] - prev["x"], pt["y"] - prev["y"])
                prev = pt
            return L

        # -------------------------------------------------------------
        # Iterate through Bézier segments
        for i in range(len(points) - 1):
            p0 = (points[i]["x"], points[i]["y"])
            p1 = (points[i + 1]["x"], points[i + 1]["y"])
            c1x, c1y, c2x, c2y = _cubic_controls(points[i], points[i + 1])
            c1 = (c1x, c1y)
            c2 = (c2x, c2y)

            L = bezier_length(p0, c1, c2, p1)
            num_steps = max(1, int(L / step_dist))
            step_dist_actual = L / num_steps  # uniform spacing

            for z in range(num_steps + 1):
                # ------------------------------------------------------------------
                # 1. Evaluate point along Bézier curve
                # ------------------------------------------------------------------
                t_norm = min(1.0, (z * step_dist_actual) / L)
                P = bezier_eval(p0, c1, c2, p1, t_norm)

                # Centerpoint on spline
                center = (P["x"], P["y"])

                # ------------------------------------------------------------------
                # 2. Tangent and hatch angle computation
                # ------------------------------------------------------------------
                # Tangent direction of the spline at this point (radians)
                tangent_angle = math.radians(P["tangent"])

                # LH vs RH determines whether we add or subtract the slant
                if slash_lines_dict.get("direction") == "LH":
                    line_angle = tangent_angle + math.radians(angle_slant)
                else:  # "RH"
                    line_angle = tangent_angle - math.radians(angle_slant)

                # ------------------------------------------------------------------
                # 3. Compute hatch line geometry
                # ------------------------------------------------------------------
                # Shorter lines at steep slant; normalize by cos(slant)
                line_length = stroke_width / math.sin(math.radians(angle_slant))

                # Vector along hatch direction
                dx = math.cos(line_angle) * (line_length / 2)
                dy = math.sin(line_angle) * (line_length / 2)

                # Line endpoints
                x1 = center[0] - dx
                y1 = center[1] - dy
                x2 = center[0] + dx
                y2 = center[1] + dy

                # ------------------------------------------------------------------
                # 4. Append SVG element
                # ------------------------------------------------------------------
                line_elements.append(
                    f'<line x1="{x1:.2f}" y1="{-y1:.2f}" '
                    f'x2="{x2:.2f}" y2="{-y2:.2f}" '
                    f'stroke="{color_line}" stroke-width="{slash_width}" />'
                )

        local_group.extend(line_elements)

    # ---------------------------------------------------------------------
    # --- Main body rendering
    # ---------------------------------------------------------------------
    base_color = appearance_dict.get("base_color", "white")
    outline_color = appearance_dict.get("outline_color")
    path_d = spline_to_path(spline_points)

    # outline path
    stroke_width = stroke_width_inches * 96
    if outline_color:
        local_group.append(
            f'<path d="{path_d}" stroke="{outline_color}" stroke-width="{stroke_width}" '
            f'fill="none" stroke-linecap="{linecap}" stroke-linejoin="round"/>'
        )
        stroke_width = stroke_width - 0.5

    # base path
    local_group.append(
        f'<path d="{path_d}" stroke="{base_color}" stroke-width="{stroke_width}" '
        f'fill="none" stroke-linecap="{linecap}" stroke-linejoin="round"/>'
    )

    # ---------------------------------------------------------------------
    # --- Add pattern overlays
    # ---------------------------------------------------------------------
    if appearance_dict.get("parallelstripe"):
        stripes = appearance_dict["parallelstripe"]
        num = len(stripes)
        stripe_thickness = stroke_width / 3
        usable = max(stroke_width - stripe_thickness, 0)
        if num == 1:
            offsets = [usable / 4]
        else:
            step = usable / (num - 1)
            offsets = [-usable / 2 + i * step for i in range(num)]

        def offset_spline(points, distance):
            if not distance:
                return points
            out = []
            for p in points:
                t = math.radians(p.get("tangent", 0))
                out.append(
                    {
                        **p,
                        "x": p["x"] - math.sin(t) * distance,
                        "y": p["y"] + math.cos(t) * distance,
                    }
                )
            return out

        for color, distance in zip(stripes, offsets):
            local_group.append(
                f'<path d="{spline_to_path(offset_spline(spline_points, distance))}" '
                f'stroke="{color}" stroke-width="{stripe_thickness}" fill="none" '
                f'stroke-linecap="{linecap}" stroke-linejoin="round"/>'
            )

    if appearance_dict.get("perpstripe"):
        stripes = appearance_dict["perpstripe"]
        num = len(stripes)
        pattern_length = 30
        dash = pattern_length / (num + 1)
        gap = pattern_length - dash
        offset = 0
        for color in stripes:
            offset += dash
            local_group.append(
                f'<path d="{path_d}" stroke="{color}" stroke-width="{stroke_width}" '
                f'stroke-dasharray="{dash},{gap}" stroke-dashoffset="{offset}" '
                f'fill="none" />'
            )

    # --- Slash lines ---
    if appearance_dict.get("slash_lines") is not None:
        slash_lines_dict = appearance_dict.get("slash_lines")
        draw_slash_lines(spline_points, slash_lines_dict)


def draw_filleted_styled_path(
    points, stroke_width_inches, appearance_dict, local_group
):
    """
    Use this when a build that is writing an SVG needs a path through corner points with a fillet at each interior corner.

    Draws a path through a list of corner points, inserting a circular fillet
    at each interior point, and appends a single SVG <path> element to
    local_group.

    Each point carries its own fillet radius.  At every interior corner the
    straight segments are trimmed back by R * tan(alpha / 2) and a cubic
    Bezier arc approximation of that radius is inserted, where alpha is the
    turn angle at that corner.  First and last points are endpoints — no
    fillet is applied there.

    The setback is clamped to half the shorter adjacent segment so fillets
    never overlap each other regardless of how tight the geometry is.

    Args:
        points:              list of {"x": float, "y": float, "radius": float}
                             Corner positions in SVG pixel coordinates.
                             "radius" is ignored for the first and last points.
        stroke_width_inches: Stroke width in inches (multiplied by 96 for px).
        appearance_dict:     Engineering appearance; at least {"base_color": <css-color>}.
        local_group:         List to which the SVG <path> element is appended.
    """
    if len(points) < 2:
        return

    parsed_appearance = appearance.parse(appearance_dict) if appearance_dict else None
    stroke_width_px = stroke_width_inches * 96
    color = (parsed_appearance or {}).get("base_color") or "#000000"
    n = len(points)

    # Precompute fillet geometry for every interior point.
    # Each entry is either None (no fillet) or
    # (fillet_start, fillet_end, ctrl_dist, v_in, v_out).
    fillets = [None] * n
    for i in range(1, n - 1):
        p_prev, p_curr, p_next = points[i - 1], points[i], points[i + 1]
        R = p_curr.get("radius", 0.0)

        dx_in = p_curr["x"] - p_prev["x"]
        dy_in = p_curr["y"] - p_prev["y"]
        len_in = math.hypot(dx_in, dy_in)

        dx_out = p_next["x"] - p_curr["x"]
        dy_out = p_next["y"] - p_curr["y"]
        len_out = math.hypot(dx_out, dy_out)

        if len_in < 1e-9 or len_out < 1e-9 or R <= 0:
            continue

        v_in = (dx_in / len_in, dy_in / len_in)
        v_out = (dx_out / len_out, dy_out / len_out)

        dot = max(-1.0, min(1.0, v_in[0] * v_out[0] + v_in[1] * v_out[1]))
        alpha = math.acos(dot)

        if alpha < math.radians(1.0):
            continue

        setback = min(R * math.tan(alpha / 2.0), len_in / 2.0, len_out / 2.0)
        actual_alpha = 2.0 * math.atan2(setback, R)
        ctrl_dist = (4.0 / 3.0) * R * math.tan(actual_alpha / 4.0)

        fs = {
            "x": p_curr["x"] - v_in[0] * setback,
            "y": p_curr["y"] - v_in[1] * setback,
        }
        fe = {
            "x": p_curr["x"] + v_out[0] * setback,
            "y": p_curr["y"] + v_out[1] * setback,
        }

        fillets[i] = (fs, fe, ctrl_dist, v_in, v_out)

    # Build the SVG path d-string.
    # Current pen position after each step is either fillet_end[i] (when a
    # fillet was drawn) or the raw point (when there was none).
    d = f"M {points[0]['x']:.3f},{-points[0]['y']:.3f}"

    for i in range(1, n):
        fillet = fillets[i] if i < n - 1 else None

        if fillet is None:
            p = points[i]
            d += f" L {p['x']:.3f},{-p['y']:.3f}"
        else:
            fs, fe, ctrl_dist, v_in, v_out = fillet

            # Straight segment up to the fillet start.
            d += f" L {fs['x']:.3f},{-fs['y']:.3f}"

            # Cubic Bezier arc through the corner.
            c1x = fs["x"] + v_in[0] * ctrl_dist
            c1y = fs["y"] + v_in[1] * ctrl_dist
            c2x = fe["x"] - v_out[0] * ctrl_dist
            c2y = fe["y"] - v_out[1] * ctrl_dist
            d += (
                f" C {c1x:.3f},{-c1y:.3f}"
                f" {c2x:.3f},{-c2y:.3f}"
                f" {fe['x']:.3f},{-fe['y']:.3f}"
            )

    local_group.append(
        f'<path d="{d}" fill="none" stroke="{color}"'
        f' stroke-width="{stroke_width_px:.3f}"'
        f' stroke-linecap="round" stroke-linejoin="round"/>'
    )


def table(
    layout_dict,
    format_dict,
    columns_list,
    content_list,
    path_to_svg,
    contents_group_name,
):
    """
    Use this when a build that is writing an SVG needs a table.

    This function is called when the user needs to build a general SVG table.
    ```python
    svg_utils.table(
        layout_dict,
        format_dict,
        columns_list,
        content_list,
        path_to_caller,
        svg_name
    )
    ```
    ### Arguments

    - `layout_dict` expects a dictionary describing in which direction the table is built
    - `format_dict` expects a dictionary of named styles (drafting ink) for the table.
    - `columns_list` expects a list containing your column header content, width, and formatting rules.
    - `content_list` expects a list containing what is actually presented on your table.
    - `path_to_svg`: File path the finished SVG table is written to.
    - `contents_group_name`: Id prefix for the SVG groups that wrap the table. The file contains ``{contents_group_name}-contents-start`` and ``{contents_group_name}-contents-end``.

    ### Returns

    - A string of SVG primatives in xml format intended to look like a table.

    ---

    ## 1. Layout

    The SVG origin (0,0) must exist somewhere in your table. Defining this correctly will help later when tables dynamically update with changing inputs.

    *example:*
    ```json
    layout = {
        "origin_corner": "top-left",
        "build_direction": "down",
    }
    ```
    Both fields are required.
    ### Origin Corner

    The origin is defined to be at one of the four corners of the first row `content[0]`. Valid options:

    - `top-left`
    - `top-right`
    - `bottom-left`
    - `bottom-right`

    ### Build Direction
    When building a table, you can choose to build rows downwards (below the previous, positive y in svg coords) or upwards (above the previous, negative y in svg coords). The direction property defines this:

    - `down` → rows appear below the previous
    - `up` → new rows appear above the previous

    ---

    ## 2. Format

    The format dictionary defines the style of the table (drafting ink).

    Any number of style keys can be defined and named with an identifier that is called when printing that row. This allows you to have rows that whose style can be varied dynamically with the table contents.

    *example:*
    ```json
    format_dict={
        "globals": {
            "font_size": 8 * 96 / 72,
            "row_height": 20,
        },
        "header": {
            "font_weight":"B",
            "fill_color": "lightgray",
        },
        "row_with_bubble": {
            "row_height": 40,
        },
    }
    ```

    The only reserved key is `globals` which can optionally be used to define fallbacks for any row that does not have a style explicitly called out.

    ### Format Arguments
    Any of the following keys can be defined in any of the format dictionaries.

    - `font_size` *(number, default=8 * 96 / 72)* Default font size (px) for all text. The default prints at 8 pt.
    - `font_family` *(string, default=helvetica)* Default font family (e.g., "Arial", "Helvetica")
    - `font_weight`*(`BIU`, default=None)* Add each character for bold, italic, or underline
    - `row_height` *(number, default=15.36)* Smallest height of the row (px). Wrapped text can make the row taller
    - `padding` *(number, default=3)* Default text inset from border if not center or middle justified
    - `line_spacing` *(number, default=14)* Vertical spacing between multi-line text entries
    - `justify` *(`left` | `center` | `right`, default=center)* Default horizontal alignment
    - `valign` *(`top` | `middle` | `bottom`, default=center)* Default vertical alignment
    - `fill_color` *(default=white)* Cell background. Style color token (`#rrggbb` or CSS name).
    - `stroke_color` *(default=black)* Border line color (style)
    - `stroke_width` *(number, default=1)* Border width
    - `text_color` *(default=black)* Glyph color (style)

    ### Style Resolution Order
    If something is defined at the row level, it takes precedent over some parameter defined at the column level, which takes precedent over a definition in key `globals`, if defined. If something is not defined at all, the above defaults will apply.

    ### Color Standard

    Colors are style keys (`fill_color`, `stroke_color`, `text_color`). CSS names are hexified at paint. Convert an instance appearance to those keys at the instance, before calling ``table``.

    ---

    ## 3. Columns

    The column argument is a list of dictionaries containing definition of how many columns there are, the order in which they exist, how to reference them, and any applicable formatting.

    *ex:*
    ```json
    columns_list=[
        {
            "name": "rev"
            "width": 60,
            "justify": "center"
        },
        {
            "name": "updated"
            "width": 260,
        },
            "name": "status"
            "width": 120,
            "fill_color": "yellow",
        }
    ]
    ```

    ### Column Arguments
    Each field must have the following required keys:

    - `name` *(string)* Used to identify a column when defining contents later. Must be unique.
    - `width` *(number)* Self-explanatory (px)

    You may add any formatting key as defined in the formatting section as needed.

    Note that the order of the items in the list represents the order in which they will be printed from left to right, regardless of the layout you've chosen for this table.

    ---

    ## 4. Content Structure

    The table content will be referenced from information stored in this argument. It is a list (rows) of dictionaries (columns).

    ```json
    content_list = [
        {
            "format_key": "header"
            "columns": {
                "rev": "REV",
                "updated": "UPDATED",
                "status": "STATUS",
            }
        },
        {
            "columns": {
                "rev": "1",
                "updated": "12/6/25",
                "status": "requires review",
            }
        },
        {
            "columns": {
                "rev": "2",
                "updated": ["12/6/25", "update incomplete"],
            }
        },
        {
            "format_key": "row_with_bubble",
            "columns": {
                "rev": {
                    "instance_name": "rev3-bubble",
                    "item_type": "flagnote"
                },
                "updated": "12/6/25",
                "status": "clear"
            }
        }
    ]
    ```

    Content (the root argument) is a list. Each entry of the root list is representative of a row's worth of data.

    Each entry of that list must contain the dictionary `columns` and may contain dictionary `format_key`.

    `format_key` may only contain one value which corresponds to the name of a key in the format dictionary. It selects the style of that row. If it is not defined, the format of that row will fall back to globals and defaults. Custom formatting of individual cells is not supported.

    `columns` is a dictionary that contains the actual content you want to appear in each column. The name of each key at this level must match one of the keys in the `columns` argument. It is agnostic to order, and by leaving a key out, simply nothing will appear in that cell. Existing formatting (cell fill and border) will still apply.

    The value of each column key may take one of the following forms:

    - string or number → text, wrapped at spaces when it is wider than the cell
    - list[str] → multi-line text where the 0th element prints highest within the cell. An element wider than the cell wraps too. Use format key `line_spacing` as needed.
    - dict with `text` and `url` → the text as above, printed as a link. The whole cell is clickable in a PDF made by the `pdf_generator` macro. A `url` with no scheme, such as `example.com`, gets `https://`. A blank `url` prints plain text.
    - dict with `instance_name` → a symbol, described below

    A row gets taller when wrapped text needs more than its `row_height`. A single word wider than the cell is not split.

    ### Importing a Symbol into a Cell

    If you add a dictionary to one of the content cells, content start/end groups will be written into your svg. This will allow the user to generate and/or import symbols into the table using their own logic, without regard for placement into the table.

    ```python
    #from your macro or wherever you're building the table from...
    example_symbol = {
        "lib_repo": instance.get("lib_repo"),
        "item_type": "flagnote",
        "mpn": instance.get("mpn"),
        "instance_name": f"bubble{build_note_number}",
        "note_text": build_note_number,
    }
    symbols_to_build=[example_symbol]

    svg_utils.table(
        layout_dict,
        format_dict,
        columns_list,
        content_list,
        os.dirname(path_to_table_svg),
        artifact_id
    )

    # user import logic
    for symbol in symbols_to_build:
        path_to_symbol = #...
        library_utils.pull(
            symbol,
            update_instances_file=False,
            destination_directory=path_to_symbol,
        )

        svg_utils.find_and_replace_svg_group(
            os.path.join(path_to_symbol, f"{symbol.get('instance_name')}-drawing.svg"),
            symbol.get("instance_name"),
            path_to_table_svg,
            symbol.get("instance_name")
        )
    """

    # --- Default Style Values (Local to the table() function) ---
    DEFAULTS = {
        "font_size": TEXT_SIZE_PX,
        "font_family": "helvetica",
        "font_weight": None,
        "row_height": 0.16 * 96,
        "padding": 3,
        "line_spacing": 14,
        "justify": "center",
        "valign": "middle",
        "fill_color": "#ffffff",
        "stroke_color": "#000000",
        "stroke_width": 1,
        "text_color": "#000000",
    }

    # --- Helper functions ---

    def _validate_layout(layout):
        """Validates the layout dictionary."""
        valid_corners = {"top-left", "top-right", "bottom-left", "bottom-right"}
        valid_directions = {"down", "up"}
        corner = layout.get("origin_corner")
        direction = layout.get("build_direction")
        if corner not in valid_corners:
            raise ValueError(
                f"Invalid origin_corner: {corner}. Must be one of {valid_corners}."
            )
        if direction not in valid_directions:
            raise ValueError(
                f"Invalid build_direction: {direction}. Must be one of {valid_directions}."
            )
        return layout

    def _validate_columns(columns_list):
        """Validates the columns list, ensuring 'name' and 'width' are present."""
        if not columns_list:
            raise ValueError("columns_list cannot be empty.")
        names = set()
        for col in columns_list:
            if "name" not in col or "width" not in col:
                raise ValueError("Each column must have 'name' and 'width' keys.")
            if col["name"] in names:
                raise ValueError(f"Duplicate column name: {col['name']}.")
            names.add(col["name"])
        return columns_list

    _COLOR_KEYS = ("fill_color", "stroke_color", "text_color")

    def _apply_format_layer(style, layer):
        """Merge one format layer into cell style. Color keys are hexified; other DEFAULTS keys copy through."""
        if not layer:
            return
        for k in _COLOR_KEYS:
            raw = layer.get(k)
            if isinstance(raw, str) and raw:
                style[k] = appearance.normalize_color_into_rrggbb(raw)
        style.update(
            {k: v for k, v in layer.items() if k in DEFAULTS and k not in _COLOR_KEYS}
        )

    def _resolve_style(row_format_key, col_data, format_dict, columns_list):
        """Resolves the final style for a cell."""
        style = DEFAULTS.copy()
        _apply_format_layer(style, format_dict.get("globals", {}))
        col_name = col_data.get("name")
        column_def = next((c for c in columns_list if c["name"] == col_name), {})
        _apply_format_layer(style, column_def)
        _apply_format_layer(style, format_dict.get(row_format_key))
        return style

    def _wrap_line(text, width, style):
        """Split one line of text at spaces so each piece fits inside the cell padding."""

        def text_width(words):
            total = 0
            for char in html.unescape(words):
                if " " <= char <= "~":
                    total += _ARIAL_CHAR_WIDTHS[ord(char) - ord(" ")]
                else:
                    total += 1000 if ord(char) >= 0x2E80 else 600
            if "B" in (style["font_weight"] or ""):
                total *= 1.07
            return total * style["font_size"] / 1000

        available = width - 2 * style["padding"]
        if text_width(text) <= available:
            return [text]
        lines = []
        for word in text.split():
            if lines and text_width(f"{lines[-1]} {word}") <= available:
                lines[-1] = f"{lines[-1]} {word}"
            else:
                lines.append(word)
        return lines or [text]

    def _generate_symbol_placeholder(instance_name, bubble_x, bubble_y):
        """Generates the SVG group structure placeholder."""
        svg_lines = []
        svg_lines.append(
            f'<g id="{instance_name}" transform="translate({bubble_x},{bubble_y})">'
        )
        svg_lines.append(f'  <g id="{instance_name}-contents-start">')
        svg_lines.append("  </g>")
        svg_lines.append(f'  <g id="{instance_name}-contents-end"/>')
        svg_lines.append("</g>")
        return "\n".join(svg_lines)

    def _draw_cell_content(
        x, y, width, height, content, style, columns_list, format_dict
    ):
        """Generates the SVG for the cell's content (text or symbol)."""
        svg_primitives = []
        instances_to_copy_in = []

        if isinstance(content, dict) and "instance_name" in content:
            instance_name = content["instance_name"]
            item_type = content.get("item_type")

            align_x = (
                width / 2
                if style["justify"] == "center"
                else (
                    width - style["padding"]
                    if style["justify"] == "right"
                    else style["padding"]
                )
            )
            align_y = (
                height / 2
                if style["valign"] == "middle"
                else (
                    height - style["padding"]
                    if style["valign"] == "bottom"
                    else style["padding"]
                )
            )

            symbol_xml = _generate_symbol_placeholder(
                instance_name=instance_name, bubble_x=x + align_x, bubble_y=y + align_y
            )
            instances_to_copy_in.append(
                {"item_type": item_type, "instance_name": instance_name}
            )
            svg_primitives.append(symbol_xml)

        else:
            text_lines = content if isinstance(content, list) else []
            if not text_lines:
                return "", []

            x_pos = x
            text_anchor = "start"
            if style["justify"] == "center":
                x_pos += width / 2
                text_anchor = "middle"
            elif style["justify"] == "right":
                x_pos += width - style["padding"]
                text_anchor = "end"
            elif style["justify"] == "left":
                x_pos += style["padding"]
                text_anchor = "start"

            num_lines = len(text_lines)
            total_text_height = (num_lines - 1) * style["line_spacing"] + style[
                "font_size"
            ]
            y_start = y
            if style["valign"] == "middle":
                y_start += (height - total_text_height) / 2
            elif style["valign"] == "bottom":
                y_start += height - total_text_height - style["padding"]
            elif style["valign"] == "top":
                y_start += style["padding"]
            y_pos = y_start + style["font_size"] * 0.8

            text_style = {
                "font-size": f"{style['font_size']}px",
                "font-family": style["font_family"],
                "fill": style["text_color"],
                "text-anchor": text_anchor,
            }
            if style["font_weight"]:
                if "B" in style["font_weight"]:
                    text_style["font-weight"] = "bold"
                if "I" in style["font_weight"]:
                    text_style["font-style"] = "italic"
                if "U" in style["font_weight"]:
                    text_style["text-decoration"] = "underline"
            style_str = "; ".join(f"{k}: {v}" for k, v in text_style.items())

            for i, line in enumerate(text_lines):
                current_y = y_pos + i * style["line_spacing"]
                svg_primitives.append(
                    f'<text x="{x_pos}" y="{current_y}" style="{style_str}">{line}</text>'
                )

        return "\n".join(svg_primitives), instances_to_copy_in

    def _draw_cell_rect(x, y, width, height, style, url):
        """Generates the SVG for the cell's background and border.

        ``data-href`` is read by ``pdf_drawings_utils.add_pdf_links``. An SVG ``<a>``
        is not used because Inkscape misplaces the link of a cloned one.
        """
        rect_style = {
            "fill": style["fill_color"],
            "stroke": style["stroke_color"],
            "stroke-width": style["stroke_width"],
        }
        style_str = "; ".join(f"{k}: {v}" for k, v in rect_style.items())
        link = f' data-href="{html.escape(url)}"' if url else ""
        return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" style="{style_str}"{link} />'

    # ====================================================================
    # MAIN FUNCTION LOGIC START
    # ====================================================================

    # 1. INITIAL VALIDATION (and state definition)
    layout = _validate_layout(layout_dict)
    columns = _validate_columns(columns_list)
    total_width = sum(col["width"] for col in columns)

    # ... (Setup for BUILD_SVG LOGIC remains unchanged) ...
    svg_rows = []
    col_x_starts = [0]
    current_x = 0
    for col in columns[:-1]:
        current_x += col["width"]
        col_x_starts.append(current_x)

    # reverse content list if building upwards so the first row stays on top but is now printed last.
    # Reverse before measuring so each row keeps its own row_height.
    if layout["build_direction"] == "up":
        content_list = list(reversed(content_list))

    # Wrap the text first, because wrapped text can make its row taller.
    row_cells = []
    row_urls = []
    row_heights = []
    for row in content_list:
        row_key = row.get("format_key")
        row_height = _resolve_style(row_key, {}, format_dict, columns)["row_height"]
        cells = dict(row.get("columns", {}))
        urls = {}
        for col in columns:
            content = cells.get(col["name"])
            if isinstance(content, dict) and "text" in content:
                url = str(content.get("url") or "").strip()
                # A PDF viewer reads an address with no scheme as a file path.
                if url and "://" not in url and not url.startswith("mailto:"):
                    url = f"https://{url}"
                urls[col["name"]] = url
                content = content["text"]
                cells[col["name"]] = content
            if isinstance(content, (str, int, float)):
                content = [content]
            if not isinstance(content, list):
                continue
            style = _resolve_style(row_key, col, format_dict, columns)
            lines = []
            for line in content:
                lines.extend(_wrap_line(str(line), col["width"], style))
            cells[col["name"]] = lines
            if len(lines) > len(content):
                text_height = (len(lines) - 1) * style["line_spacing"] + style["font_size"]
                row_height = max(row_height, text_height + 2 * style["padding"])
        row_cells.append(cells)
        row_urls.append(urls)
        row_heights.append(row_height)

    total_table_height = sum(row_heights)
    row_height_0 = row_heights[0]

    current_y_offset = 0
    instances_to_copy_in = []

    # 3. BUILD ROW BY ROW
    for row_index, row_data in enumerate(content_list):
        row_key = row_data.get("format_key")
        row_height = row_heights[row_index]
        row_svg = []

        if layout["build_direction"] == "down":
            cell_y_start = current_y_offset
            current_y_offset += row_height
        elif layout["build_direction"] == "up":
            current_y_offset -= row_height
            cell_y_start = current_y_offset

        for col_index, col_def in enumerate(columns):
            col_name = col_def["name"]
            col_width = col_def["width"]
            cell_content = row_cells[row_index].get(col_name)
            cell_style = _resolve_style(row_key, col_def, format_dict, columns)
            cell_x_start = col_x_starts[col_index]
            cell_url = row_urls[row_index].get(col_name)
            if cell_url:
                cell_style["text_color"] = "#0000ee"
                cell_style["font_weight"] = (cell_style["font_weight"] or "") + "U"

            rect_svg = _draw_cell_rect(
                cell_x_start, cell_y_start, col_width, row_height, cell_style, cell_url
            )
            row_svg.append(rect_svg)

            if cell_content is not None:
                content_svg, instances = _draw_cell_content(
                    cell_x_start,
                    cell_y_start,
                    col_width,
                    row_height,
                    cell_content,
                    cell_style,
                    columns,
                    format_dict,
                )
                row_svg.append(content_svg)
                instances_to_copy_in.extend(instances)

        svg_rows.append("\n".join(row_svg))

    # 4. FINAL TRANSFORM CALCULATION
    tx = 0
    ty = 0

    if layout["origin_corner"] in ("top-right", "bottom-right"):
        tx = -total_width

    if layout["build_direction"] == "down":
        if layout["origin_corner"] in ("bottom-left", "bottom-right"):
            ty = -row_height_0
    elif layout["build_direction"] == "up":
        if layout["origin_corner"] in ("top-left", "top-right"):
            ty = total_table_height

    table_contents = "\n".join(svg_rows)

    # 5. WRAP, SAVE, AND INJECT
    group_output = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="1000">
  <g id="{contents_group_name}-contents-start">
    <g id="translate" transform="translate({tx}, {ty})">
{table_contents}
    </g>
  </g>
  <g id="{contents_group_name}-contents-end"/>
</svg>"""

    # Save the master SVG file
    with open(path_to_svg, "w") as f:
        f.write(group_output.strip())


def normalize_angle_deg(deg):
    """Normalize degrees into ``[0, 360)``."""
    a = float(deg or 0) % 360
    if a < 0:
        a += 360
    return a


# Project convention for vertical SVG text: read bottom→top (glyph baseline on the RIGHT).
# Wire labels use ``rotate(-angle)``; device groups use parent ``rotate(+worldDeg)``. Those
# opposite signs need dual upright ranges so both land on the same visual convention:
#   - upright_wire_label_angle: prefer 90° when vertical (for rotate(-angle))
#   - text_world_orientation_needs_upright_flip: prefer 270° when vertical (for rotate(+deg))


def upright_wire_label_angle(angle):
    """
    Normalize a wire-tangent angle for labels drawn with ``rotate(-angle)``.

    Keeps text left-to-right on near-horizontal wires and bottom-to-top
    (baseline right) on vertical wires. Flips the open interval that would
    otherwise read top-to-bottom or upside-down.
    """
    a = normalize_angle_deg(angle)
    # Inclusive 270 so exact verticals prefer 90° → rotate(-90) → baseline right.
    if 90 < a <= 270:
        a = (a + 180) % 360
    return a


def text_world_orientation_needs_upright_flip(world_deg):
    """
    True when text under parent ``rotate(+worldDeg)`` would read upside-down
    or top-to-bottom. Callers then apply ``rotate(180)`` about the text anchor.

    Prefer LTR (≈0°) or bottom-to-top (≈270° / baseline right) when vertical.
    Dual of :func:`upright_wire_label_angle` (see comment above that helper).
    """
    a = normalize_angle_deg(world_deg)
    return 90 <= a < 270


def escape_svg_text(text):
    """Escape characters that would break XML when interpolated into SVG markup."""
    if text is None:
        return ""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _device_side_name(row, side):
    """What a channel or circuit row is called on the device at its ``side``
    (``"from"`` or ``"to"``) end: the device's channel, or its contact."""
    item_type = row.get("item_type")
    if item_type in ("harness-channel", "channel"):
        return row.get(f"this_harness_{side}_device_channel_id") or ""
    if item_type == "circuit":
        return row.get(f"device_side_{side}_cavity") or ""
    return ""


def _label_width(text, font_size):
    """Width of the box ``label_svg`` draws around ``text``."""
    return max(font_size * 1.25, len(str(text)) * font_size * 0.55 + 2.0 * font_size * 0.32)


def label_svg(
    x,
    y,
    angle,
    text,
    text_color="black",
    background_color="white",
    outline="black",
    font_size=TEXT_SIZE_PX,
    font_family="Arial, Helvetica, sans-serif",
    font_weight="normal",
    bom_line_number: str | None = None,
):
    """
    Use this when a build that is writing an SVG needs a text label in a box, aligned to a wire.

    Generate an SVG label: text in a rectangular box, aligned to a wire tangent.

    Args:
        x: X position in SVG **user units** (same space as path geometry)
        y: Y position in SVG **user units**
        angle: Wire tangent angle in degrees; text is rendered parallel to wire
            via ``rotate(-angle)`` after :func:`upright_wire_label_angle`
            (vertical text reads bottom→top, baseline on the right)
        text: Label content (drafting ink, not a physical object)
        text_color: Style text color (CSS name or hex)
        background_color: Style fill for the box
        outline: Style stroke for the box
        font_size: Single control in SVG **user units**: nominal text height, rectangle height
            ``≈ font_size + 2×margin``, width from content + padding, with ``margin = 0.32×font_size``.
            Passed as ``font-size`` on ``<text>`` (presentation attribute), not CSS ``style``.
        font_family: CSS font-family string
        font_weight: CSS font-weight string

    **Args:**
    - `bom_line_number` (str | None): When given, drawn in a circle of the box's colors against the start of the box.

    **Returns:**
    - `str`: SVG markup for the label group element.
    """
    text_str = str(text) if text is not None else ""
    if not text_str.strip():
        text_str = "?"

    text_escaped = escape_svg_text(text_str)
    y_svg = -y

    angle = upright_wire_label_angle(angle)

    background_color = appearance.normalize_color_into_rrggbb(background_color)
    text_color = appearance.normalize_color_into_rrggbb(text_color)
    outline = appearance.normalize_color_into_rrggbb(outline)

    # One length ``font_size`` (user units) sets nominal text height; margin and box follow.
    s = float(font_size)
    margin = s * 0.32
    width = _label_width(text_str, s)
    height = s + 2.0 * margin
    rect_x = -width / 2
    rect_y = -height / 2

    stroke_color = (
        outline if appearance.to_rgb(background_color) != (0, 0, 0) else background_color
    )
    stroke_width = max(0.03, min(0.2, s * 0.012))

    bom_circle = ""
    if bom_line_number:
        circle_x = -width / 2 - s
        bom_circle = f"""
  <circle class="bom-circle" cx="{circle_x:.3f}" cy="0" r="{s:.3f}" fill="{background_color}" stroke="{stroke_color}" stroke-width="{stroke_width}"/>
  <text x="{circle_x:.3f}" y="0" text-anchor="middle" font-size="{font_size:.4f}"
        style="fill:{text_color};dominant-baseline:middle;font-weight:{font_weight};font-family:{font_family}">{escape_svg_text(str(bom_line_number))}</text>"""

    # font-size must be a presentation attribute (SVG user units). A unitless font-size inside
    # the CSS ``style`` string is invalid in HTML/CSS and UAs ignore it → ~16px screen text that
    # does not scale with viewBox, so changing label_font_size in Python had no visible effect.
    return f"""
<g transform="translate({x:.3f},{y_svg:.3f}) rotate({-angle:.3f})">
  <rect x="{rect_x:.3f}" y="{rect_y:.3f}"
        width="{width:.3f}" height="{height:.3f}"
        fill="{background_color}" stroke="{stroke_color}" stroke-width="{stroke_width}"/>
  <text x="0" y="0" text-anchor="middle" font-size="{font_size:.4f}"
        style="fill:{text_color};dominant-baseline:middle;font-weight:{font_weight};font-family:{font_family}">{text_escaped}</text>{bom_circle}
</g>
""".strip()


def _svg_xml_attr_escape(val):
    """Escape ``&``, ``<``, ``"`` for double-quoted XML/SVG attributes."""
    return (
        str(val)
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
    )


def _trace_group_open_tag(instance, group_opacity=None):
    """
    Opening ``<g>`` for one routed trace: unique ``id``, ``data-harnice-trace-label`` from
    ``instance_name``. Optional ``opacity`` (e.g. ``1`` for fully visible in the file).
    """
    inst_name = str(instance.get("instance_name") or "trace")
    group_id = re.sub(r"[^A-Za-z0-9_.-]", "_", f"harnice_trace_{inst_name}")
    if not group_id:
        group_id = "harnice_trace"
    if group_id[0].isdigit():
        group_id = "_" + group_id
    group_id = group_id[:240]
    esc = _svg_xml_attr_escape(inst_name)
    op_attr = ""
    if group_opacity is not None:
        op_attr = f' opacity="{group_opacity}"'
    return f'<g id="{group_id}" data-harnice-trace-label="{esc}"{op_attr}>'


# Outline of the connector art at trace ends, in diagram px.
CONNECTOR_ART_OUTLINE_PX = 0.5

# A spline span this straight is drawn as the chord (about a 1:5 slope).
# The outermost lane on a junction or waypoint circle sits this far off the
# wire axis: radius = half the bundle width / sin(30°).
_TRACE_CIRCLE_FAN_HALF_ANGLE_DEG = 30.0

# Traces turn on a circle at least this many lane spacings in radius at a node.
_TRACE_MIN_TURN_RADIUS_SPACINGS = 3.0


def _channel_type_default_appearance(item, channel_type, signal):
    """Appearance from channel_types.tsv for a channel trace or a signal trace."""
    from harnice.project_types import chtype

    if item == "circuit":
        return chtype.signal_default_appearances(channel_type).get(signal)
    if item in ("channel", "harness-channel"):
        return chtype.channel_default_appearance(channel_type)
    return None


def _resolved_trace_appearance(instance, cache):
    """Instance appearance, else the channel-type default for this trace.

    A circuit uses ``signal_default_appearances`` for its signal. A channel
    trace uses ``channel_default_appearance``. An instance appearance that
    already has ``base_color`` wins.
    """
    raw = (instance or {}).get("appearance")
    parsed = appearance.parse(raw) if raw else None
    if isinstance(parsed, dict) and parsed.get("base_color"):
        return parsed
    item = str((instance or {}).get("item_type") or "").strip()
    channel_type = (
        (instance or {}).get("this_channel_from_channel_type")
        or (instance or {}).get("this_channel_to_channel_type")
        or ""
    )
    channel_type = str(channel_type).strip()
    if not channel_type:
        return parsed
    signal = str((instance or {}).get("signal_of_channel_type") or "").strip()
    key = (item, channel_type, signal if item == "circuit" else "")
    if key not in cache:
        cache[key] = _channel_type_default_appearance(item, channel_type, signal)
    hit = cache[key]
    if isinstance(hit, dict) and hit.get("base_color"):
        return hit
    return parsed


def _label_square_colors(parsed, text_color, background_color, outline):
    """Paint a trace label square from an appearance, or keep the given defaults."""
    if not isinstance(parsed, dict):
        return text_color, background_color, outline
    fill = parsed.get("base_color") or parsed.get("outline_color")
    if not isinstance(fill, str) or not fill.strip():
        return text_color, background_color, outline
    ink = appearance.black_or_white_to_contrast_with_color(fill)
    stroke = parsed.get("outline_color") or "#000000"
    return ink, fill, stroke


def _drawn_trace_stroke_px(instance, stroke_width_inches, appearance_cache=None):
    """SVG stroke width actually used for this instance (rainbow placeholder is 0.01 in)."""
    parsed = _resolved_trace_appearance(
        instance, appearance_cache if appearance_cache is not None else {}
    )
    if not parsed or not parsed.get("base_color"):
        return 0.01 * 96
    return float(stroke_width_inches) * 96


def _draw_trace_with_widths(points, widths, appearance_dict, local_group, round_ends=True):
    """Draw a trace whose width differs between segments.

    ``widths`` is the stroke width in px at each point. Points of one width are
    one stroke; between two widths the trace tapers along the same curve. The
    tapers are plain: stripes are only drawn on the strokes. ``round_ends`` is
    true for round caps on both ends, false for flat ends, or a pair for the
    start and the end. An appearance that is missing or has no ``base_color``
    draws the rainbow placeholder.
    """
    parsed = appearance.parse(appearance_dict)
    if not parsed or not parsed.get("base_color"):
        appearance_dict = PLACEHOLDER_APPEARANCE
        parsed = appearance.parse(appearance_dict)
    layers = [(parsed["base_color"], 0.0)]
    if parsed.get("outline_color"):
        # draw_styled_path insets the base color by 0.5 px.
        layers = [(parsed["outline_color"], 0.0), (parsed["base_color"], 0.5)]
    points, widths = _even_turns(points, widths)

    # Strokes end square where they meet a taper, so the trace's own two ends
    # get their round caps here.
    if not isinstance(round_ends, (list, tuple)):
        round_ends = (round_ends, round_ends)
    for point, width, rounded in ((points[0], widths[0], round_ends[0]), (points[-1], widths[-1], round_ends[1])):
        if not rounded:
            continue
        for color, inset in layers:
            local_group.append(
                f'<circle cx="{point["x"]:.3f}" cy="{-point["y"]:.3f}" '
                f'r="{(width - inset) / 2:.4f}" fill="{color}"/>'
            )

    steps = 16
    start = 0
    for i in range(1, len(points) + 1):
        if i < len(points) and abs(widths[i] - widths[start]) < 1e-6:
            continue
        if i - start >= 2:
            draw_styled_path(
                points[start:i], widths[start] / 96, appearance_dict, local_group, linecap="butt"
            )
        if i == len(points):
            break
        p0, p1 = points[i - 1], points[i]
        c1x, c1y, c2x, c2y = _cubic_controls(p0, p1)
        centers = []
        for k in range(steps + 1):
            s = k / steps
            m = 1 - s
            centers.append(
                (
                    m**3 * p0["x"] + 3 * m * m * s * c1x + 3 * m * s * s * c2x + s**3 * p1["x"],
                    m**3 * p0["y"] + 3 * m * m * s * c1y + 3 * m * s * s * c2y + s**3 * p1["y"],
                    widths[i - 1] + (widths[i] - widths[i - 1]) * s,
                )
            )
        normals = []
        for k in range(steps + 1):
            if k in (0, steps):
                angle = math.radians((p0 if k == 0 else p1).get("tangent", 0.0) or 0.0)
            else:
                angle = math.atan2(
                    centers[k + 1][1] - centers[k - 1][1], centers[k + 1][0] - centers[k - 1][0]
                )
            normals.append((-math.sin(angle), math.cos(angle)))
        # Run a little into the strokes on both sides, so no seam shows.
        nx, ny = normals[0]
        x, y, width = centers[0]
        centers.insert(0, (x - 0.25 * ny, y + 0.25 * nx, width))
        normals.insert(0, normals[0])
        nx, ny = normals[-1]
        x, y, width = centers[-1]
        centers.append((x + 0.25 * ny, y - 0.25 * nx, width))
        normals.append(normals[-1])
        for color, inset in layers:
            left, right = [], []
            for (x, y, width), (nx, ny) in zip(centers, normals):
                half = (width - inset) / 2
                left.append(f"{x + half * nx:.3f},{-(y + half * ny):.3f}")
                right.append(f"{x - half * nx:.3f},{-(y - half * ny):.3f}")
            local_group.append(
                f'<path class="trace-taper" d="M {" L ".join(left + right[::-1])} Z" fill="{color}"/>'
            )
        start = i


def _trace_span_tangent(p, q):
    """Travel direction in the same degrees ``draw_styled_path`` uses.

    Graph Y grows downward. The stored point chain flips Y, so the angle is negated.
    """
    dx = q["x"] - p["x"]
    dy = q["y"] - p["y"]
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return 0.0
    return (-math.degrees(math.atan2(dy, dx))) % 360.0


def _set_back_trace_ends(point_chain, start_distance, end_distance, keep=0.0, graph=None, route=None, reach=(0.0, 0.0)):
    """The point chain with its ends moved back along it by these distances.

    With ``graph`` and ``route`` (the trace's ``[(segment, from node, to
    node)]`` in travel order), distance is measured along the wire, so every
    lane of a bundle is cut across at the same place: a lane's new end is
    where its straight run on that segment comes level with that place, or
    the nearer end of the run when the place is inside a turn. Without them
    it is measured along the chain, sweeps by the arc they turn through, and
    an end inside a sweep goes to the nearer end of it. Together the two ends
    give up at most 90% of the trace, and leave at least ``keep`` of the
    chain (room for the end labels), shrinking in proportion when they would
    not. ``reach`` is how far the labels stacked at the start and at the end
    run along the trace: an end whose straight run is shorter than that goes
    on to the start of the next straight run long enough to hold them.
    """

    def is_straight(p, q):
        if p.get("seg_uuid") != q.get("seg_uuid"):
            return False
        length = math.hypot(q["x"] - p["x"], q["y"] - p["y"])
        if length < 1e-9:
            return True
        ux, uy = (q["x"] - p["x"]) / length, (q["y"] - p["y"]) / length
        for point in (p, q):
            t = math.radians(point.get("tangent", 0.0))
            if abs(ux * math.sin(t) - uy * math.cos(t)) > 0.02:
                return False
        return True

    def piece_length(p, q):
        chord = math.hypot(q["x"] - p["x"], q["y"] - p["y"])
        if is_straight(p, q):
            return chord
        turn = math.radians((q.get("tangent", 0.0) - p.get("tangent", 0.0) + 180.0) % 360.0 - 180.0)
        half = abs(turn) / 2.0
        return chord * half / math.sin(half) if half > 1e-6 else chord

    def moved_to(p, q, f):
        return dict(p, x=p["x"] + (q["x"] - p["x"]) * f, y=p["y"] + (q["y"] - p["y"]) * f, rim=False)

    def cut_along_chain(chain, distance):
        """``chain`` less ``distance`` from its first point."""
        remaining = distance
        for k in range(len(chain) - 1):
            p, q = chain[k], chain[k + 1]
            length = piece_length(p, q)
            if remaining < length - 1e-9:
                if not is_straight(p, q):
                    j = k if remaining < length / 2 else k + 1
                    return chain[j:] if len(chain) - j >= 2 else chain[-2:]
                return [moved_to(p, q, remaining / length)] + chain[k + 1 :]
            remaining -= length
        return chain[-2:]

    def centerline(seg_uuid, from_node):
        """The segment's wire from ``from_node``, in chain space (Y flipped)."""
        seg = graph["segments"][seg_uuid]
        waypoints = list(seg.get("waypoints") or [])
        if seg["node_at_end_a"] == from_node:
            stations = [graph["nodes"][seg["node_at_end_a"]]] + waypoints + [graph["nodes"][seg["node_at_end_b"]]]
        else:
            stations = [graph["nodes"][seg["node_at_end_b"]]] + list(reversed(waypoints)) + [graph["nodes"][seg["node_at_end_a"]]]
        return [(station["x"], -station["y"]) for station in stations]

    def along(line, point):
        """Distance along ``line`` to where ``point`` comes level with it."""
        best, best_gap, walked = 0.0, math.inf, 0.0
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            length = math.hypot(x1 - x0, y1 - y0)
            if length < 1e-9:
                continue
            t = ((point["x"] - x0) * (x1 - x0) + (point["y"] - y0) * (y1 - y0)) / length
            t_in = min(max(t, 0.0), length)
            gap = math.hypot(point["x"] - (x0 + (x1 - x0) * t_in / length), point["y"] - (y0 + (y1 - y0) * t_in / length))
            if gap < best_gap - 1e-9:
                best, best_gap = walked + t, gap
            walked += length
        return best

    def line_length(line):
        return sum(math.hypot(x1 - x0, y1 - y0) for (x0, y0), (x1, y1) in zip(line, line[1:]))

    def cut_along_wire(chain, legs, distance):
        """``chain`` less ``distance`` along the wire from its first point."""
        remaining = distance
        for seg_uuid, from_node in legs:
            line = centerline(seg_uuid, from_node)
            length = line_length(line)
            if remaining < length - 1e-9:
                break
            remaining -= length
        else:
            return chain[-2:]
        on = [k for k, point in enumerate(chain) if point.get("seg_uuid") == seg_uuid]
        if not on:
            return cut_along_chain(chain, distance)
        level = {k: along(line, chain[k]) for k in on}
        for i, k in enumerate(on):
            if level[k] >= remaining:
                before = on[i - 1] if i > 0 else None
                if before is not None and before == k - 1 and is_straight(chain[before], chain[k]):
                    span = level[k] - level[before]
                    f = (remaining - level[before]) / span if span > 1e-9 else 0.0
                    return [moved_to(chain[before], chain[k], f)] + chain[k:]
                if before is not None and remaining - level[before] < level[k] - remaining:
                    k = before
                return chain[k:] if len(chain) - k >= 2 else chain[-2:]
        k = on[-1]
        return chain[k:] if len(chain) - k >= 2 else chain[-2:]

    def with_room(chain, needed):
        """``chain``, or from the first straight run at least ``needed`` long."""
        if needed <= 1e-9:
            return chain
        for k in range(len(chain) - 1):
            p, q = chain[k], chain[k + 1]
            if is_straight(p, q) and math.hypot(q["x"] - p["x"], q["y"] - p["y"]) >= needed - 1e-6:
                return chain[k:]
        return chain

    start_distance = max(float(start_distance or 0.0), 0.0)
    end_distance = max(float(end_distance or 0.0), 0.0)
    if len(point_chain) < 2 or start_distance + end_distance <= 1e-9:
        return point_chain
    chain_total = sum(piece_length(p, q) for p, q in zip(point_chain, point_chain[1:]))
    by_wire = graph is not None and bool(route)
    total = sum(line_length(centerline(seg, frm)) for seg, frm, _to in route) if by_wire else chain_total
    room = max(min(0.9 * total, total - keep * total / max(chain_total, 1e-9)), 0.0)
    if start_distance + end_distance > room:
        scale = room / (start_distance + end_distance)
        start_distance *= scale
        end_distance *= scale
    chain = list(point_chain)
    if start_distance > 1e-9:
        if by_wire:
            chain = cut_along_wire(chain, [(seg, frm) for seg, frm, _to in route], start_distance)
        else:
            chain = cut_along_chain(chain, start_distance)
        chain = with_room(chain, reach[0])
    if end_distance > 1e-9:
        reverse = list(reversed(chain))
        if by_wire:
            reverse = cut_along_wire(reverse, [(seg, to) for seg, _frm, to in reversed(route)], end_distance)
        else:
            reverse = cut_along_chain(reverse, end_distance)
        chain = list(reversed(with_room(reverse, reach[1])))
    return chain


def _trace_endpoint_contact(point, departs):
    """Path-chain point (Y already flipped) → contact in graph/SVG user units."""
    return {
        "x": point["x"],
        "y": -point["y"],
        "tangent": point.get("tangent", 0.0),
        "departs": departs,
    }


def _is_wire_junction_node(node_id):
    return str(node_id).startswith("wirejunction-")


def _node_is_self_hop_free(node_id, connector_node_ids):
    """A loopback may turn around on a wire junction or a non-connector harness node.

    Block diagrams name the free ends ``wirejunction-``. A harness stub such as
    ``far`` is free when the caller passes the connector-node ids, so the walk
    still stops at the next connector.
    """
    if _is_wire_junction_node(node_id):
        return True
    if connector_node_ids:
        return node_id not in connector_node_ids
    return False


def _free_node_distance(graph, origin_id, node_id):
    """Euclidean distance from ``origin_id`` to ``node_id``, or ``inf`` if unknown."""
    nodes = graph.get("nodes") or {}
    origin = nodes.get(origin_id) or {}
    node = nodes.get(node_id) or {}
    try:
        return math.hypot(
            float(node["x"]) - float(origin["x"]),
            float(node["y"]) - float(origin["y"]),
        )
    except (KeyError, TypeError, ValueError):
        return float("inf")


def _free_end_distance(graph, origin_id, node_id, seg_uuid):
    """How far a loopback travels to turn on ``node_id`` over ``seg_uuid``.

    Uses the segment's model ``length`` when the network carries one, so the
    drawing turns on the same end that conductor lengths are computed from
    (flattened_network.map_instance_to_segments). Falls back to the 2D
    distance between the two nodes.
    """
    info = (graph.get("segments") or {}).get(seg_uuid) or {}
    try:
        length = float(info.get("length"))
        if math.isfinite(length):
            return length
    except (TypeError, ValueError):
        pass
    return _free_node_distance(graph, origin_id, node_id)


def _self_hop_outbound(graph, node_id, connector_node_ids=None, route_segment_ids=None):
    """One segment from a connector to the nearest free wire end.

    The loop turns on the free node reached in the fewest segments. Every
    free neighbor is one hop, so that is the adjacent wire junction (or
    harness node outside ``connector_node_ids``) on the shortest segment
    (model ``length``, else 2D distance from ``node_id``).
    The walk stops before another connector. Returns ``(segments,
    directions)`` toward that end, or ``None`` when the connector has no
    free stub.
    """
    neighbors = []
    for seg_uuid, info in (graph.get("segments") or {}).items():
        if route_segment_ids is not None and seg_uuid not in route_segment_ids:
            continue
        a = info.get("node_at_end_a")
        b = info.get("node_at_end_b")
        if not a or not b or a == b:
            continue
        a_free = _node_is_self_hop_free(a, connector_node_ids)
        b_free = _node_is_self_hop_free(b, connector_node_ids)
        if a == node_id and b_free:
            neighbors.append((b, seg_uuid, "a_to_b"))
        elif b == node_id and a_free:
            neighbors.append((a, seg_uuid, "b_to_a"))
    if not neighbors:
        return None

    def rank(item):
        nxt, seg, _direction = item
        return (_free_end_distance(graph, node_id, nxt, seg), str(nxt), str(seg))

    _nxt, seg, direction = min(neighbors, key=rank)
    return [seg], [direction]


def _self_hop_fallback_direction(graph, node_id):
    """Unit vector into the largest gap between wires already on this node."""
    node = graph["nodes"][node_id]
    angles = []
    for info in (graph.get("segments") or {}).values():
        a = info.get("node_at_end_a")
        b = info.get("node_at_end_b")
        if a == node_id:
            other = b
        elif b == node_id:
            other = a
        else:
            continue
        if not other or other == node_id or other not in graph["nodes"]:
            continue
        other_xy = graph["nodes"][other]
        angles.append(
            math.atan2(other_xy["y"] - node["y"], other_xy["x"] - node["x"])
        )
    if not angles:
        return (1.0, 0.0)
    angles.sort()
    best_gap = -1.0
    best_mid = 0.0
    for i, angle in enumerate(angles):
        nxt = angles[(i + 1) % len(angles)]
        gap = (nxt - angle) % (2.0 * math.pi)
        if gap > best_gap:
            best_gap = gap
            best_mid = angle + gap / 2.0
    return (math.cos(best_mid), math.sin(best_mid))


def _self_hop_local_point_chain(graph, node_id, segment_spacing):
    """Short out-and-back when the connector has no free harness stub.

    Two contacts sit on the connector, ``segment_spacing`` apart, and the U
    leaves them along the open side of the node.
    """
    node = graph["nodes"][node_id]
    ux, uy = _self_hop_fallback_direction(graph, node_id)
    px, py = -uy, ux
    half = float(segment_spacing) / 2.0
    length = max(8.0, 4.0 * float(segment_spacing))
    ox, oy = float(node["x"]), float(node["y"])
    out_tangent = _trace_span_tangent({"x": 0.0, "y": 0.0}, {"x": ux, "y": uy})
    back_tangent = (out_tangent + 180.0) % 360.0

    def pt(gx, gy, tangent):
        return {"x": gx, "y": -gy, "tangent": tangent}

    sx, sy = ox + px * half, oy + py * half
    ex, ey = ox - px * half, oy - py * half
    return [
        pt(sx, sy, out_tangent),
        pt(sx + ux * length, sy + uy * length, out_tangent),
        pt(ex + ux * length, ey + uy * length, back_tangent),
        pt(ex, ey, back_tangent),
    ]


def _reverse_trace_chain(chain):
    """Same points, opposite travel, so a lane can be the outbound leg."""
    flipped = []
    for point in reversed(chain):
        role = {"leave": "arrive", "arrive": "leave"}.get(point.get("role"))
        flipped.append(
            {
                **point,
                "tangent": (point.get("tangent", 0.0) + 180.0) % 360.0,
                "role": role,
            }
        )
    return flipped


def _peer_face_for_self_hop(instances, endpoint_contacts, hop_instance, channel_id, node_id):
    """``(other_node_id, contact)`` where ``channel_id`` already landed on this device's other face."""
    if not endpoint_contacts or not channel_id:
        return None
    group = (hop_instance.get("channel_group") or "").strip()
    refdes = str(node_id).split(".", 1)[0]
    prefix = refdes + "."
    for inst in instances:
        if inst is hop_instance:
            continue
        if group and (inst.get("channel_group") or "").strip() != group:
            continue
        bag = endpoint_contacts.get(inst.get("instance_name")) or {}
        from_conn = (
            f"{(inst.get('this_harness_from_device_refdes') or '').strip()}."
            f"{(inst.get('this_harness_from_device_connector_name') or '').strip()}"
        )
        to_conn = (
            f"{(inst.get('this_harness_to_device_refdes') or '').strip()}."
            f"{(inst.get('this_harness_to_device_connector_name') or '').strip()}"
        )
        for nid, contact in bag.items():
            if nid in ("__self_hop__", node_id):
                continue
            if not isinstance(contact, dict) or "x" not in contact:
                continue
            if not str(nid).startswith(prefix):
                continue
            if nid == from_conn:
                end_channel = (inst.get("this_harness_from_device_channel_id") or "").strip()
            elif nid == to_conn:
                end_channel = (inst.get("this_harness_to_device_channel_id") or "").strip()
            else:
                continue
            if end_channel == channel_id:
                return nid, contact
    return None


def _orient_self_hop_chains(
    out_chain, back_chain, node_xy, other_node_xy, other_contact, other_back_contact=None
):
    """Put the two legs in the same order as the contacts they meet on the other face.

    Without ``other_back_contact``, the outbound leg goes on the same side of
    the disconnect as ``other_contact``.
    """
    if not out_chain or not back_chain or not other_contact or not other_node_xy:
        return out_chain + back_chain
    vx = other_node_xy[0] - node_xy[0]
    vy = other_node_xy[1] - node_xy[1]
    if abs(vx) < 1e-9 and abs(vy) < 1e-9:
        return out_chain + back_chain
    px, py = -vy, vx

    def side(x, y):
        return (x - node_xy[0]) * px + (y - node_xy[1]) * py

    out_pt = out_chain[0]
    out_side = side(out_pt["x"], -out_pt["y"])
    other_side = side(other_contact["x"], other_contact["y"])
    if other_back_contact:
        back_pt = back_chain[-1]
        out_side -= side(back_pt["x"], -back_pt["y"])
        other_side -= side(other_back_contact["x"], other_back_contact["y"])
    if out_side * other_side >= 0:
        return out_chain + back_chain
    return _reverse_trace_chain(back_chain) + _reverse_trace_chain(out_chain)


def _assemble_trace_point_chain(
    graph,
    points_to_pass_through,
    path_segments,
    path_directions,
    inst_name,
    lane_offsets=None,
    waypoint_radius=None,
):
    """Offset point chain for one already-routed path, in ``draw_styled_path`` space.

    A ``leave`` point and the ``arrive`` point after it are the two ends of one
    straight run along the wire. ``rim`` marks a point on a junction or
    waypoint circle rather than a flat connector cap; ``cx``/``cy`` is the
    node or waypoint the point belongs to.
    """
    point_chain = []
    for seg_uuid, direction in zip(path_segments, path_directions):
        seg_info = graph["segments"][seg_uuid]
        node_a_id = seg_info["node_at_end_a"]
        node_b_id = seg_info["node_at_end_b"]
        waypoints = list(seg_info.get("waypoints") or [])
        if direction == "a_to_b":
            ordered_nodes = [node_a_id, node_b_id]
            midpoints = waypoints
        else:
            ordered_nodes = [node_b_id, node_a_id]
            midpoints = list(reversed(waypoints))

        start_id, end_id = ordered_nodes
        geom = [graph["nodes"][start_id]] + midpoints + [graph["nodes"][end_id]]
        tangents = [
            _trace_span_tangent(geom[i], geom[i + 1]) for i in range(len(geom) - 1)
        ] or [0.0]
        tangents.append(tangents[-1])
        offset = 0.0
        if lane_offsets is not None:
            offset = lane_offsets.get(seg_uuid, {}).get(inst_name, 0.0)
            if direction != "a_to_b":
                offset = -offset

        radius = (waypoint_radius or {}).get(seg_uuid, 0.0)
        along = math.sqrt(max(radius * radius - offset * offset, 0.0))

        def append_node_contact(nid, tangent, role):
            try:
                pt = points_to_pass_through[nid][seg_uuid][inst_name]
            except KeyError:
                return
            node = graph["nodes"][nid]
            point_chain.append(
                {
                    "x": pt["x"],
                    "y": pt["y"],
                    "tangent": tangent,
                    "seg_uuid": seg_uuid,
                    "role": role,
                    "rim": pt.get("rim", False),
                    "cx": node["x"],
                    "cy": -node["y"],
                }
            )

        append_node_contact(start_id, tangents[0], "leave")
        for mid_index, waypoint in enumerate(midpoints):
            # A waypoint is a circle like a junction: the lane arrives on the
            # rim facing the previous station and leaves on the rim facing the
            # next, at the same lateral offset as the node contacts.
            for span_i, step, tangent, role in (
                (mid_index, -1.0, tangents[mid_index], "arrive"),
                (mid_index + 1, 1.0, tangents[mid_index + 1], "leave"),
            ):
                p0 = geom[span_i]
                p1 = geom[min(span_i + 1, len(geom) - 1)]
                away = math.atan2(p1["y"] - p0["y"], p1["x"] - p0["x"])
                ox = step * along * math.cos(away) + offset * math.cos(away + math.pi / 2.0)
                oy = step * along * math.sin(away) + offset * math.sin(away + math.pi / 2.0)
                point_chain.append(
                    {
                        "x": waypoint["x"] + ox,
                        "y": -(waypoint["y"] + oy),
                        "tangent": tangent,
                        "seg_uuid": seg_uuid,
                        "role": role,
                        "rim": radius > 1e-12,
                        "cx": waypoint["x"],
                        "cy": -waypoint["y"],
                    }
                )
        append_node_contact(end_id, tangents[len(midpoints)], "arrive")
    return point_chain


def _trace_turn_sharpness(before, after):
    """0 for a lane running straight through a node, 1 for a U-turn."""
    turn = math.radians((after.get("tangent", 0.0) - before.get("tangent", 0.0)) % 360.0)
    return abs(math.sin(turn / 2.0))


def _untangle_trace_circles(chain):
    """Keep one lane moving forward where junction or waypoint circles overlap.

    Each straight run (a ``leave`` point and the ``arrive`` after it) holds the
    lane's offset between two circles. When the circles overlap, the exit from
    the first lies past the entry onto the second, so the two swap and the run
    holds across the overlap instead of doubling back. A swapped run stays
    clear of both nodes, so every node along a row of overlapping circles keeps
    room for its sweep, and a node where the lane turns gets more of that room
    than one it runs straight through. A lane that turns at both ends of the
    run keeps it between its own two corners, so neither sweep runs back past
    the line the lane arrives on. A run that starts or ends at a connector
    cap or at an end of the chain shrinks to that end. If a sweep through a
    node would still double back, the shortened run next to it is dropped and
    the two sweeps merge. The ends of the chain stay where they are.
    """
    chain = [dict(point) for point in chain]

    i = 0
    while i < len(chain) - 1:
        leave = chain[i]
        arrive = chain[i + 1]
        if (
            leave.get("role") != "leave"
            or arrive.get("role") != "arrive"
            or "cx" not in leave
            or "cx" not in arrive
        ):
            i += 1
            continue
        x0, y0 = leave["cx"], leave["cy"]
        length = math.hypot(arrive["cx"] - x0, arrive["cy"] - y0)
        if length < 1e-9:
            i += 2
            continue
        ux = (arrive["cx"] - x0) / length
        uy = (arrive["cy"] - y0) / length
        start = (leave["x"] - x0) * ux + (leave["y"] - y0) * uy
        end = (arrive["x"] - x0) * ux + (arrive["y"] - y0) * uy
        if end >= start - 1e-9:
            i += 2
            continue
        fixed_start = i == 0 or not leave.get("rim")
        fixed_end = i + 1 == len(chain) - 1 or not arrive.get("rim")
        if fixed_start and fixed_end:
            i += 2
            continue
        # Each node gets a quarter of the span for its sweep; where the lane
        # turns at one end and runs straight through the other, the turn takes
        # more of the span so it stays round.
        turn_start = 0.0 if fixed_start else _trace_turn_sharpness(chain[i - 1], leave)
        turn_end = 0.0 if fixed_end else _trace_turn_sharpness(arrive, chain[i + 2])
        shift = turn_end - turn_start
        room_start = 0.25 + 0.5 * max(-shift, 0.0) - 0.15 * max(shift, 0.0)
        room_end = 0.25 + 0.5 * max(shift, 0.0) - 0.15 * max(-shift, 0.0)
        lo = start if fixed_start else length * room_start
        hi = end if fixed_end else length * (1.0 - room_end)

        def corner(other, x0=x0, y0=y0, ux=ux, uy=uy, ox=leave["x"], oy=leave["y"]):
            """``(distance along the run, distance from other)`` to where the
            lane's straight line through ``other`` meets the run, or None."""
            t = math.radians(other.get("tangent", 0.0))
            dx, dy = math.cos(t), math.sin(t)
            across = dx * uy - dy * ux
            if abs(across) < 1e-6:
                return None
            # other + s * d lies on the run's line through (ox, oy) along u.
            s = ((ox - other["x"]) * uy - (oy - other["y"]) * ux) / across
            along = (other["x"] + s * dx - x0) * ux + (other["y"] + s * dy - y0) * uy
            return along, abs(s)

        # Where the lane turns at both ends, its run sits between its own two
        # corners, set back from each as far as the lane next to it is from
        # that corner, so each turn is even and none sweeps back past the line
        # it arrives on.
        corner_start = None if fixed_start else corner(chain[i - 1])
        corner_end = None if fixed_end else corner(chain[i + 2])
        if (
            corner_start is not None
            and corner_end is not None
            and corner_start[0] <= corner_end[0]
        ):
            (c0, back0), (c1, back1) = corner_start, corner_end
            if back0 + back1 > c1 - c0:
                lo = hi = (c0 + c1) / 2.0
            else:
                lo, hi = c0 + back0, c1 - back1
        if hi < lo:
            if fixed_start:
                hi = lo
            else:
                lo = hi

        def clamp(value, lo=lo, hi=hi):
            return min(max(value, lo), hi)

        # Entry onto the next circle comes before exit from this one.
        new_start = clamp(end)
        new_end = clamp(start)
        ox = leave["x"] - x0 - start * ux
        oy = leave["y"] - y0 - start * uy
        if new_end - new_start < 1e-9:
            if fixed_start:
                del chain[i + 1]
                i += 1
            elif fixed_end:
                del chain[i]
                i += 1
            else:
                chain[i + 1] = {
                    **arrive,
                    "x": x0 + new_start * ux + ox,
                    "y": y0 + new_start * uy + oy,
                    "role": "pass",
                    "squeezed": True,
                }
                del chain[i]
                i += 1
            continue
        chain[i] = {
            **leave,
            "x": x0 + new_start * ux + ox,
            "y": y0 + new_start * uy + oy,
            "squeezed": True,
        }
        chain[i + 1] = {
            **arrive,
            "x": x0 + new_end * ux + ox,
            "y": y0 + new_end * uy + oy,
            "squeezed": True,
        }
        i += 2

    def squeezed_run(indices):
        last = len(chain) - 1
        if not all(0 <= k <= last for k in indices):
            return None
        if not all(chain[k].get("squeezed") for k in indices):
            return None
        return [k for k in indices if 0 < k < last] or None

    def run_ending_at(j):
        if chain[j].get("role") == "pass":
            return squeezed_run([j])
        if j >= 1 and chain[j - 1].get("role") == "leave":
            return squeezed_run([j - 1, j])
        return None

    def run_starting_at(j):
        if chain[j].get("role") == "pass":
            return squeezed_run([j])
        if j + 1 < len(chain) and chain[j + 1].get("role") == "arrive":
            return squeezed_run([j, j + 1])
        return None

    changed = True
    while changed:
        changed = False
        for j in range(len(chain) - 1):
            p = chain[j]
            q = chain[j + 1]
            if p.get("role") not in ("arrive", "pass"):
                continue
            if q.get("role") not in ("leave", "pass"):
                continue
            if not (p.get("rim") and q.get("rim")):
                continue
            vx = q["x"] - p["x"]
            vy = q["y"] - p["y"]
            t_in = math.radians(p.get("tangent", 0.0))
            t_out = math.radians(q.get("tangent", 0.0))
            back_in = vx * math.cos(t_in) + vy * math.sin(t_in) < -1e-9
            back_out = vx * math.cos(t_out) + vy * math.sin(t_out) < -1e-9
            if not (back_in or back_out):
                continue
            runs = [run_ending_at(j), run_starting_at(j + 1)]
            if not back_in:
                runs.reverse()
            run = next((r for r in runs if r), None)
            if run is None:
                continue
            for k in sorted(run, reverse=True):
                del chain[k]
            changed = True
            break

    return chain


def _layout_segment_lanes(graph, input_instances, instance_paths, segment_spacing):
    """Lane order and offsets of every traced segment, a -> b, by where its traces go.

    Lane offsets grow toward the right of a -> b travel. Two traces sharing a
    segment are followed past its b end while they share segments; where they
    split, the one turning further right takes the lane further right, so they
    never cross on the way there. If they never split that way, the same is done
    past the a end (mirrored). A multi-ch junction trace that ends where the
    other spans of its junction and signal go on counts as going on along them,
    so a junction's lanes line up with its other spans. Traces that never split
    are ordered by channel, then by the channel type's signal order (names
    compare their numbers as numbers), in the direction the signal flows: a
    channel mapped from an input runs the other way. They keep one order around
    bends, and the same order wherever they run. Signals of one junction (which must cross once at a T)
    are ordered by signal in one screen orientation, so a straight run through
    the junction keeps that order.

    Lanes sit ``segment_spacing`` apart. Each segment's bundle is shifted
    sideways so a lane that runs straight through a node (or a junction signal
    that carries on straight in its next span) keeps its position, with a light
    pull back toward centered on the wire.

    Returns ``{seg_uuid: {trace name: offset}}`` in a -> b order, offsets
    growing toward the right of a -> b travel.
    """
    from functools import cmp_to_key

    segments = graph["segments"]
    nodes = graph["nodes"]
    instance_of = {inst.get("instance_name"): inst for inst in input_instances}

    def info_of(name):
        return instance_of.get(str(name).split("#", 1)[0]) or {}

    # Each trace as steps (segment, from node, to node), in travel order.
    steps_of = {}
    for name, path in instance_paths.items():
        steps = []
        for seg_uuid, direction in zip(
            path.get("path_segments") or [], path.get("path_directions") or []
        ):
            seg = segments[seg_uuid]
            a, b = seg["node_at_end_a"], seg["node_at_end_b"]
            steps.append((seg_uuid, a, b) if direction == "a_to_b" else (seg_uuid, b, a))
        if steps:
            steps_of[name] = steps

    def leave_angle(seg_uuid, node_id):
        """Degrees (graph y grows down) of leaving ``node_id`` along ``seg_uuid``."""
        seg = segments[seg_uuid]
        waypoints = seg.get("waypoints") or []
        if seg["node_at_end_a"] == node_id:
            other = waypoints[0] if waypoints else nodes[seg["node_at_end_b"]]
        else:
            other = waypoints[-1] if waypoints else nodes[seg["node_at_end_a"]]
        here = nodes[node_id]
        return math.degrees(math.atan2(other["y"] - here["y"], other["x"] - here["x"]))

    def turn(in_angle, out_angle):
        """Signed turn in degrees; positive turns right on screen."""
        return (out_angle - in_angle + 180.0) % 360.0 - 180.0

    # Where each junction span starts or ends: (jid, signal, node) -> segments.
    junction_ends = {}
    for name, steps in steps_of.items():
        inst = info_of(name)
        jid = (inst.get("multi_ch_junction_id") or "").strip()
        if not jid:
            continue
        signal = (inst.get("signal_of_channel_type") or "").strip()
        junction_ends.setdefault((jid, signal, steps[0][1]), []).append(steps[0][0])
        junction_ends.setdefault((jid, signal, steps[-1][2]), []).append(steps[-1][0])

    def beyond(name, seg_uuid, toward_b):
        """Steps of ``name`` past ``seg_uuid``'s b end (or a end), outward."""
        steps = steps_of[name]
        i = next(k for k, step in enumerate(steps) if step[0] == seg_uuid)
        travels_a_to_b = steps[i][1] == segments[seg_uuid]["node_at_end_a"]
        if travels_a_to_b == toward_b:
            return steps[i + 1 :]
        return [(seg, to, frm) for seg, frm, to in reversed(steps[:i])]

    def leaving_turn(name, rest, node_id, arrived_on):
        """Turn ``name`` makes leaving ``node_id``, or None where it ends."""
        in_angle = leave_angle(arrived_on, node_id) + 180.0
        if rest:
            return turn(in_angle, leave_angle(rest[0][0], node_id))
        inst = info_of(name)
        jid = (inst.get("multi_ch_junction_id") or "").strip()
        if not jid:
            return None
        signal = (inst.get("signal_of_channel_type") or "").strip()
        onward = [
            seg
            for seg in junction_ends.get((jid, signal, node_id), [])
            if seg != arrived_on
        ]
        if not onward:
            return None
        turns = [turn(in_angle, leave_angle(seg, node_id)) for seg in onward]
        return sum(turns) / len(turns)

    def split_side(seg_uuid, n1, n2, toward_b):
        """+1 when n1 belongs right of n2 (going toward_b), -1 left, 0 unknown."""
        rest1 = beyond(n1, seg_uuid, toward_b)
        rest2 = beyond(n2, seg_uuid, toward_b)
        seg = segments[seg_uuid]
        node_id = seg["node_at_end_b"] if toward_b else seg["node_at_end_a"]
        arrived_on = seg_uuid
        k = 0
        while k < len(rest1) and k < len(rest2) and rest1[k] == rest2[k]:
            arrived_on, node_id = rest1[k][0], rest1[k][2]
            k += 1
        t1 = leaving_turn(n1, rest1[k:], node_id, arrived_on)
        t2 = leaving_turn(n2, rest2[k:], node_id, arrived_on)
        if t1 is None and t2 is None:
            return 0
        t1 = 0.0 if t1 is None else t1
        t2 = 0.0 if t2 is None else t2
        if abs(t1 - t2) < 1e-6:
            return 0
        return 1 if t1 > t2 else -1

    channel_type_facts = {}

    def flow_facts(inst):
        """``(signal names, mapped from an input)`` for the channel type of a trace."""
        channel_type = str(inst.get("this_channel_from_channel_type") or "").strip()
        if channel_type not in channel_type_facts:
            names, against = [], False
            if channel_type:
                from harnice.project_types import chtype

                names = chtype.signals(channel_type)
                against = str(chtype.attribute(channel_type, "direction") or "").strip() == "in"
            channel_type_facts[channel_type] = (names, against)
        return channel_type_facts[channel_type]

    def natural(text):
        """Text with its runs of digits compared as numbers, so circuit-9 comes before circuit-10."""
        return [(0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r"(\d+)", text)]

    def route_key(name):
        """Order of traces that share a route: by channel, then by the channel type's signal order."""
        inst = info_of(name)
        base = str(name).split("#", 1)[0]
        signal = (inst.get("signal_of_channel_type") or "").strip()
        names, _against = flow_facts(inst)
        group = (inst.get("channel_group") or "").strip()
        if group and signal:
            position = names.index(signal) if signal in names else len(names)
            return (natural(group), position, natural(base))
        return (natural(base), 0, natural(base))

    def with_signal_flow(name, seg_uuid):
        """True when the trace crosses the segment a -> b in the direction its signal flows."""
        travels_a_to_b = next(
            frm for seg, frm, _to in steps_of[name] if seg == seg_uuid
        ) == segments[seg_uuid]["node_at_end_a"]
        # A channel mapped from an input runs against its signal.
        return travels_a_to_b != flow_facts(info_of(name))[1]

    def fallback_key(name):
        inst = info_of(name)
        jid = (inst.get("multi_ch_junction_id") or "").strip()
        signal = (inst.get("signal_of_channel_type") or "").strip() if jid else ""
        return (jid or str(name).split("#", 1)[0], signal, str(name))

    order = {}
    names_on = {}
    for name, steps in steps_of.items():
        for seg_uuid, _frm, _to in steps:
            names_on.setdefault(seg_uuid, []).append(name)
    for seg_uuid, names in names_on.items():
        a_angle = math.radians(leave_angle(seg_uuid, segments[seg_uuid]["node_at_end_a"]))
        # One screen orientation for the fallback: rightward, or straight down.
        canonical = math.cos(a_angle) > 1e-9 or (
            abs(math.cos(a_angle)) <= 1e-9 and math.sin(a_angle) > 0
        )

        def compare(n1, n2, seg_uuid=seg_uuid, canonical=canonical):
            side = split_side(seg_uuid, n1, n2, True)
            if not side:
                side = -split_side(seg_uuid, n1, n2, False)
            if side:
                return side
            k1, k2 = fallback_key(n1), fallback_key(n2)
            side = (k1 > k2) - (k1 < k2)
            if k1[0] == k2[0] and k1[1] != k2[1]:
                # Signals of one junction: one screen orientation, so a straight
                # run through the junction keeps them in one order.
                return side if canonical else -side
            # Traces on the same route: by channel and signal, in the direction
            # the signal flows, which keeps them in one order around every bend
            # and the same way round wherever they run. The first of the two
            # sets the direction, so swapping them gives the opposite answer.
            r1, r2 = route_key(n1), route_key(n2)
            side = (r1 > r2) - (r1 < r2)
            first = n1 if r1 <= r2 else n2
            return side if with_signal_flow(first, seg_uuid) else -side

        order[seg_uuid] = sorted(sorted(set(names)), key=cmp_to_key(compare))

    # Straight continuations: a lane leaving node N on segment t right where it
    # arrived on segment s. Its offset right of travel must match:
    # sign_s * (i_s - c_s) == sign_t * (i_t - c_t), c being a segment's center
    # lane index (shift). sign_s is +1 when N is s's b end, sign_t +1 when N is
    # t's a end.
    lane_index = {seg: {n: i for i, n in enumerate(names)} for seg, names in order.items()}

    def straight(node_id, s_in, s_out):
        return abs(turn(leave_angle(s_in, node_id) + 180.0, leave_angle(s_out, node_id))) < 20.0

    links = []

    def link(node_id, s_in, n_in, s_out, n_out):
        if s_in == s_out or not straight(node_id, s_in, s_out):
            return
        links.append(
            (
                s_in,
                lane_index[s_in][n_in],
                1 if segments[s_in]["node_at_end_b"] == node_id else -1,
                s_out,
                lane_index[s_out][n_out],
                1 if segments[s_out]["node_at_end_a"] == node_id else -1,
            )
        )

    junction_lanes = {}
    for name, steps in steps_of.items():
        for (s_in, _frm, node_id), (s_out, _n, _to) in zip(steps, steps[1:]):
            link(node_id, s_in, name, s_out, name)
        inst = info_of(name)
        jid = (inst.get("multi_ch_junction_id") or "").strip()
        if jid:
            signal = (inst.get("signal_of_channel_type") or "").strip()
            for seg_uuid, node_id in ((steps[0][0], steps[0][1]), (steps[-1][0], steps[-1][2])):
                junction_lanes.setdefault((jid, signal, node_id), []).append((seg_uuid, name))
    for (_jid, _signal, node_id), lanes in junction_lanes.items():
        for i, (s_in, n_in) in enumerate(lanes):
            for s_out, n_out in lanes[i + 1 :]:
                link(node_id, s_in, n_in, s_out, n_out)

    centered = {seg: (len(names) - 1) / 2.0 for seg, names in order.items()}
    center = dict(centered)
    pull = 0.05
    # Averaging spreads slowly along chains of segments; 400 rounds settle
    # straight runs to within a few hundredths of a lane.
    for _ in range(400):
        targets = {seg: [] for seg in center}
        for s_in, i_in, sign_in, s_out, i_out, sign_out in links:
            k = sign_in * sign_out
            targets[s_in].append(i_in - k * (i_out - center[s_out]))
            targets[s_out].append(i_out - k * (i_in - center[s_in]))
        for seg_uuid, wanted in targets.items():
            center[seg_uuid] = (pull * centered[seg_uuid] + sum(wanted)) / (pull + len(wanted))

    return {
        seg_uuid: {
            name: (i - center[seg_uuid]) * segment_spacing for i, name in enumerate(names)
        }
        for seg_uuid, names in order.items()
    }


def draw_segments_across_paths(
    input_instances: list,
    input_network_2D: dict,
    stroke_width: float,
    segment_spacing: float,
    min_label_segment_length: float = 30.0,
    label_font_size: float = TRACE_LABEL_SIZE_PX,
    from_node_id_field: str | None = None,
    to_node_id_field: str | None = None,
    trace_group_opacity: float | None = None,
    endpoint_contacts: dict | None = None,
    connector_node_ids: set | None = None,
    min_turn_radius: float | None = None,
    lane_layout: dict | None = None,
    paths_out: dict | None = None,
    end_labels_out: list | None = None,
    mid_labels_out: list | None = None,
    dots_out: list | None = None,
):
    """
    Use this when a build that is writing an SVG needs segment instances drawn along a 2D wire network, with parallel paths offset.

    Maps segment-type instances onto a 2D wire network, offsets parallel paths
    at shared nodes, draws each path and its labels, and returns raw SVG markup.

    Junction geometry:
        - Parallel lanes sit ``segment_spacing`` apart, center to center, at a
          fixed lateral offset from the wire.
        - A wire end (a node with one segment) is a flat cap: the lanes stop on
          the line through the node perpendicular to the wire.
        - Every other node, and every waypoint, is a circle centered there. Its
          radius puts the outermost lane 30° off the wire axis
          (``half the bundle width / sin(30°)``), sized from the widest bundle at
          that point. A lane meets the rim where it is still at its lateral
          offset, and the half-chord spline sweeps through the circle.
        - Circles keep their size where they overlap. When a lane's exit from
          one circle lies past its entry onto the next, the two are swapped so
          the lane runs forward. Along a row of overlapping circles, each
          swapped run stays far enough from both nodes to leave room for their
          sweeps, with more room on the side where the lane turns. A rim point
          past a connector cap is left out, and a short run next to a sweep
          that would still double back is dropped so the two sweeps merge.
        - No spline handle reaches past the corner where its two tangent lines
          meet, so a lopsided sweep does not bulge out past the turn.

    **Args:**
    - `input_instances` (list): Instance dicts, each with:
        ``instance_name`` (str); from/to node fields (see ``from_node_id_field`` /
        ``to_node_id_field``); optional ``appearance`` (dict or str passed to
        ``draw_styled_path``; missing, empty, or without ``base_color`` draws the
        rainbow placeholder); optional ``print_name`` (label at the midpoint of each
        long sub-segment), ``print_name_at_end_a`` (label at the start of the path)
        and ``print_name_at_end_b`` (label at the end). Omit a label field to draw
        no label there.
    - `input_network_2D` (dict): ``{'nodes': {node_id: {'x': float, 'y': float}},
        'segments': {seg_uuid: {'node_at_end_a': node_id, 'node_at_end_b': node_id,
        'waypoints': optional [{'x', 'y'}, ...] interior stations from A to B}}}``.
        A node may set ``half_length``: lanes change sides over that length on
        each side of it, instead of on a turn circle. An instance may set
        ``merges_into``, ``{'node', 'segment', 'trace'}``: the end it has at that
        node runs on to where that trace leaves the node along that segment.
        ``end_setbacks``, ``{node_id: distance}``, starts the trace (and its
        end label) that far back along itself from its end at each of those
        nodes; see ``_set_back_trace_ends``. The end's ``endpoint_contacts``
        entry then gets ``drawn`` with ``set_back`` true.
        ``bom_circle`` is a BOM line number to draw in a circle on its midpoint
        labels. Instances with the same ``label_once`` name get one midpoint
        label between them, on the run with the most room, when none of their
        runs is long enough for one. With a ``lane_layout``, harness and ``trace`` spans that share a
        ``multi_ch_junction_id`` are joined by curves where three or more meet,
        between every two of them or, when they set ``joins`` (pairs of segment
        ids), between those.
    - `stroke_width` (float): Inches, passed to ``draw_styled_path`` as
        ``stroke_width_inches`` (x96 for the SVG stroke-width).
    - `segment_spacing` (float): Lateral spread between parallel wires at shared
        nodes, in input units.
    - `min_label_segment_length` (float): Shortest sub-segment that gets a midpoint
        label, in input units.
    - `label_font_size` (float): SVG user units for ``label_svg`` (same space as node
        x/y). Block diagram callers should pass inches x 96 so text scales like
        stroke (e.g. ``0.5 * 96`` with ``stroke_width=0.5``).
    - `from_node_id_field` (str | None): Instance field whose value is the full
        from-node ID. None falls back to
        ``f"{this_harness_from_device_refdes}.{this_harness_from_device_connector_name}"``.
    - `to_node_id_field` (str | None): Instance field whose value is the full
        to-node ID. None falls back to
        ``f"{this_harness_to_device_refdes}.{this_harness_to_device_connector_name}"``.
    - `trace_group_opacity` (float | None): Opacity for each trace ``<g>`` (e.g.
        ``1`` for fully opaque on save). None writes no ``opacity`` attribute.
    - `endpoint_contacts` (dict | None): Filled with each instance's path-end
        positions in SVG user units (the same point as its end label):
        ``{instance_name: {node_id: {"x", "y", "tangent", "departs"}}}``.
        ``tangent`` is the direction of travel in the same degrees
        ``draw_styled_path`` uses. ``departs`` is true at the path start and false
        at the path end.
    - `connector_node_ids` (set | None): Harness connector-node ids. A same-node
        trace turns around on nodes outside that set (the generated ``far`` stub)
        as well as on ``wirejunction-`` nodes, so two loopbacks on one connector
        take separate lanes. With the set omitted, only ``wirejunction-`` nodes are
        free ends. A trace whose ends are the same node is drawn out one segment to
        the nearest free end (the adjacent free node on the shortest segment, by
        model ``length``, else 2D distance) and back on the next lane (a short
        local U when that connector has no stub). Both contacts are kept: the node
        entry is the outbound contact, and ``__self_hop__`` holds ``start``
        (from-channel) and ``end`` (to-channel).
    - `min_turn_radius` (float | None): Smallest circle traces turn on where they
        pass between two segments, in input units. None uses
        ``_TRACE_MIN_TURN_RADIUS_SPACINGS`` lane spacings.
    - `lane_layout` (dict | None): Lanes worked out by the caller, used instead
        of laying them out here: ``{"offsets": {seg_uuid: {trace name: offset}},
        "widest": {seg_uuid: float}, "widths": {seg_uuid: {trace name: width}},
        }``. ``widths`` is optional: the stroke width, in input units, of a
        trace on a segment where it is not ``stroke_width``. The trace tapers
        between segments of different widths.
        Offsets are in input units, growing toward the right of a -> b travel, and cover every trace of these instances on
        every segment it uses (loopback lanes are ``{name}#loop-out`` and
        ``{name}#loop-back``). ``widest`` sizes the turn circles; give it the
        widest lane offset of everything sharing the segment, drawn or not, so
        several calls turn on the same circles. None lays the lanes out here.
    - `paths_out` (dict | None): When given, filled with ``{trace name:
        {"path_segments": [...], "path_directions": [...]}}`` and nothing is drawn
        (returns ``""``). Use it to work out a ``lane_layout``.
    - `end_labels_out`, `mid_labels_out`, `dots_out` (list | None): When given,
        the end labels, the midpoint labels and the junction dots are added to
        them as groups of their own, so the caller can stack them. Without them
        the call paints its traces, then the junction dots, then the midpoint
        labels, then the end labels.
        A node may set ``device_refdes`` and ``connector_name`` (the block
        diagram gives every device connector both). At each trace end there,
        the trace ends flat on the connector point, and the device side is drawn
        too, by a trace drawn inside nothing there: the device's art, inside the
        device against the trace's end, with the device's name for that end in
        it: ``device_name_at_end_a`` or
        ``_b`` when the instance sets it, else ``connector_name`` for a
        harness, the device channel for a channel and the device contact
        (``device_side_{from|to}_cavity``) for a circuit. The end label is the harness's art; an
        end with no label gets the harness's art without text. The device's signals list
        picks each art (see ``signals_list.COLUMNS``), unless the instance
        gives ``trace_end_styles_at_end_a`` or ``_b``: ``{"device_style",
        "device_color", "harness_style"}``. Styles are ``"round"`` (a
        half-round back), ``"trapezoidal"`` (a back with chamfered corners),
        ``"square"`` (a plain rectangle), ``"input"`` or ``"output"`` (arrows; see ``connector_art_label``)
        or ``"none"``; the color, when
        set, fills the device's art. Each faces the mating line with its flat side. ``kind`` is ``harness``, ``channel`` or
        ``circuit``, from the instance's ``end_style_type``, else its
        ``item_type``. The blocks stay at the connector when the end is set back.

    **Returns:**
    - `str`: Raw SVG markup for all paths and labels (no ``<svg>`` wrapper). Each
      trace is wrapped in ``<g id="..." data-harnice-trace-label="..." [opacity="..."]>``
      using ``instance_name`` for the trace group name attribute.

    **Raises:**
    - `ValueError`: If a required node or path is not found in the network.
    """
    graph = input_network_2D
    appearance_cache = {}

    # --- Phase 1: BFS path finding ---
    instance_paths = {}
    # Same-node hops are drawn as an out-and-back. The two lanes are extra paths
    # so the offsetter spaces them; they are not drawn as their own traces.
    self_hops = {}

    for instance in input_instances:
        inst_name = instance.get("instance_name")

        if from_node_id_field is not None:
            from_node_id = instance.get(from_node_id_field)
        elif instance.get("from_node_id"):
            from_node_id = instance.get("from_node_id")
        else:
            from_node_id = (
                f"{instance.get('this_harness_from_device_refdes')}"
                f".{instance.get('this_harness_from_device_connector_name')}"
            )

        if to_node_id_field is not None:
            to_node_id = instance.get(to_node_id_field)
        elif instance.get("to_node_id"):
            to_node_id = instance.get("to_node_id")
        else:
            to_node_id = (
                f"{instance.get('this_harness_to_device_refdes')}"
                f".{instance.get('this_harness_to_device_connector_name')}"
            )

        if from_node_id not in graph["nodes"]:
            raise ValueError(
                f"From node '{from_node_id}' not found in graph for '{inst_name}'"
            )
        if to_node_id not in graph["nodes"]:
            raise ValueError(
                f"To node '{to_node_id}' not found in graph for '{inst_name}'"
            )

        if from_node_id == to_node_id:
            outbound = _self_hop_outbound(
                graph,
                from_node_id,
                connector_node_ids=connector_node_ids,
                route_segment_ids=instance.get("route_segment_ids"),
            )
            plan = {
                "node": from_node_id,
                "from_channel": (
                    instance.get("this_harness_from_device_channel_id") or ""
                ).strip(),
                "to_channel": (
                    instance.get("this_harness_to_device_channel_id") or ""
                ).strip(),
                "synthetic": outbound is None,
            }
            if outbound:
                out_segs, out_dirs = outbound
                out_name = f"{inst_name}#loop-out"
                back_name = f"{inst_name}#loop-back"
                instance_paths[out_name] = {
                    "path_segments": out_segs,
                    "path_directions": out_dirs,
                }
                instance_paths[back_name] = {
                    "path_segments": list(reversed(out_segs)),
                    "path_directions": [
                        "b_to_a" if direction == "a_to_b" else "a_to_b"
                        for direction in reversed(out_dirs)
                    ],
                }
                plan["out_name"] = out_name
                plan["back_name"] = back_name
            self_hops[inst_name] = plan
            instance_paths[inst_name] = {
                "path_segments": [],
                "path_directions": [],
            }
            continue

        queue = [(from_node_id, [])]
        visited = {from_node_id}
        found_path = False
        path_segments = []
        path_directions = []

        while queue and not found_path:
            current_node, current_path = queue.pop(0)

            if current_node == to_node_id:
                path_segments = [seg for seg, _ in current_path]
                path_directions = [d for _, d in current_path]
                found_path = True
                break

            for seg_uuid, seg_info in graph["segments"].items():
                allowed = instance.get("route_segment_ids")
                if allowed is not None and seg_uuid not in allowed:
                    continue
                node_a = seg_info["node_at_end_a"]
                node_b = seg_info["node_at_end_b"]
                next_node = None
                direction = None

                if node_a == current_node and node_b not in visited:
                    next_node = node_b
                    direction = "a_to_b"
                elif node_b == current_node and node_a not in visited:
                    next_node = node_a
                    direction = "b_to_a"

                if next_node:
                    visited.add(next_node)
                    queue.append((next_node, current_path + [(seg_uuid, direction)]))

        if not found_path:
            raise ValueError(
                f"No path found for '{inst_name}': {from_node_id} → {to_node_id}"
            )

        instance_paths[inst_name] = {
            "path_segments": path_segments,
            "path_directions": path_directions,
        }

    # --- Phase 2: constant lateral offsets at every node ---
    # points_to_pass_through[node_id][seg_uuid][inst_name] = {'x': ..., 'y': ... (Y-flipped)}
    # lane_offsets[seg_uuid][inst_name] = signed offset used for waypoints too.
    if paths_out is not None:
        paths_out.update(instance_paths)
        return ""
    if lane_layout is None:
        seg_lane_offsets = _layout_segment_lanes(
            graph, input_instances, instance_paths, segment_spacing
        )
        widest_offset = {
            seg_uuid: max((abs(o) for o in offsets.values()), default=0.0)
            for seg_uuid, offsets in seg_lane_offsets.items()
        }
    else:
        # Lane order runs a -> b, so each segment's lanes go in offset order.
        seg_lane_offsets = {}
        for seg_uuid, offsets in (lane_layout.get("offsets") or {}).items():
            names = [
                name for name, path in instance_paths.items()
                if seg_uuid in (path.get("path_segments") or [])
            ]
            if names:
                seg_lane_offsets[seg_uuid] = {
                    name: offsets[name] for name in sorted(names, key=lambda n: offsets[n])
                }
        widest_offset = dict(lane_layout.get("widest") or {})

    points_to_pass_through = {}
    lane_offsets = {}
    node_incident = {}
    for node_id, node_coords in graph["nodes"].items():
        node_segments = []
        node_segment_angles = []
        node_segment_lengths = {}
        flip_sort = {}
        other_node_of_seg = {}

        for seg_uuid, seg_info in graph["segments"].items():
            node_a = seg_info["node_at_end_a"]
            node_b = seg_info["node_at_end_b"]

            if node_a == node_id:
                other_id = node_b
                flip_sort[seg_uuid] = False
            elif node_b == node_id:
                other_id = node_a
                flip_sort[seg_uuid] = True
            else:
                continue

            waypoints = seg_info.get("waypoints") or []
            if node_id == node_a and waypoints:
                other = waypoints[0]
            elif node_id == node_b and waypoints:
                other = waypoints[-1]
            else:
                other = graph["nodes"][other_id]
            dx = other["x"] - node_coords["x"]
            dy = other["y"] - node_coords["y"]
            node_segments.append(seg_uuid)
            node_segment_angles.append(math.degrees(math.atan2(dy, dx)))
            node_segment_lengths[seg_uuid] = math.hypot(dx, dy)
            other_node_of_seg[seg_uuid] = other_id

        if not node_segments:
            continue

        seg_instances = {}
        any_trace = False
        for seg_uuid in node_segments:
            # Lane order runs a -> b; the b end sees it reversed.
            instances_using_segment = list(seg_lane_offsets.get(seg_uuid) or {})
            if not instances_using_segment:
                seg_instances[seg_uuid] = []
                continue
            any_trace = True
            if flip_sort.get(seg_uuid):
                instances_using_segment = instances_using_segment[::-1]
            seg_instances[seg_uuid] = instances_using_segment

        if not any_trace:
            continue

        node_incident[node_id] = {
            "x": node_coords["x"],
            "y": node_coords["y"],
            "segments": node_segments,
            "angles": dict(zip(node_segments, node_segment_angles)),
            "lengths": node_segment_lengths,
            "flip_sort": flip_sort,
            "other_node": other_node_of_seg,
            "seg_instances": seg_instances,
            "degree": len(node_segments),
        }

    fan = math.sin(math.radians(_TRACE_CIRCLE_FAN_HALF_ANGLE_DEG))
    seg_radius = {}
    for info in node_incident.values():
        for seg_uuid in info["segments"]:
            seg_radius[seg_uuid] = widest_offset.get(seg_uuid, 0.0) / fan

    min_turn = (
        _TRACE_MIN_TURN_RADIUS_SPACINGS * segment_spacing
        if min_turn_radius is None
        else float(min_turn_radius)
    )
    # Nodes where a multi-ch junction trace ends. Their lanes must stay close
    # enough to the node for the junction dot to join them.
    # Junction lanes that end at a node: (node, trace name).
    junction_ends = {
        (node, inst.get("instance_name"))
        for inst in input_instances
        if (inst.get("multi_ch_junction_id") or "").strip()
        for node in (inst.get("from_node_id"), inst.get("to_node_id"))
    }
    # With a caller's lane_layout, the spans of a harness or combined trace are
    # joined by curves on the same circles other lanes turn on, not by a dot.
    curved_junctions = {
        (inst.get("multi_ch_junction_id") or "").strip()
        for inst in input_instances
        if lane_layout is not None and inst.get("item_type") in ("harness", "trace")
    }
    junction_nodes = {
        node
        for inst in input_instances
        if (inst.get("multi_ch_junction_id") or "").strip()
        and (inst.get("multi_ch_junction_id") or "").strip() not in curved_junctions
        for node in (inst.get("from_node_id"), inst.get("to_node_id"))
    }
    for node_id, info in node_incident.items():
        radius = 0.0
        if info["degree"] >= 2:
            radius = max(seg_radius.get(seg, 0.0) for seg in info["segments"])
            # A circle only as wide as the bundle makes turns between segments
            # too tight to read. Widen it, but keep it well inside the shortest
            # segment here. A U-turn on one segment still reaches the node.
            traced = [seg for seg in info["segments"] if info["seg_instances"].get(seg)]
            if len(traced) >= 2 and node_id not in junction_nodes:
                shortest = min(info["lengths"].get(seg, 0.0) for seg in info["segments"])
                radius = max(
                    radius,
                    min(min_turn, 0.4 * shortest),
                )
        for seg_uuid in info["segments"]:
            instances_using_segment = info["seg_instances"].get(seg_uuid) or []
            if not instances_using_segment:
                continue
            seg_angle = math.radians(info["angles"][seg_uuid])
            ax, ay = math.cos(seg_angle), math.sin(seg_angle)
            px, py = -ay, ax
            for inst_name in instances_using_segment:
                # Offsets are a -> b; seen from the b end they are negated.
                center_offset = seg_lane_offsets[seg_uuid][inst_name]
                if info["flip_sort"].get(seg_uuid):
                    center_offset = -center_offset
                else:
                    lane_offsets.setdefault(seg_uuid, {})[inst_name] = center_offset
                lane_radius = radius
                if (node_id, inst_name) in junction_ends:
                    # A junction lane ends on this circle. Past a short
                    # segment's far end it would hook back to the junction dot.
                    lane_radius = min(radius, 0.45 * info["lengths"].get(seg_uuid, 0.0))
                along = math.sqrt(
                    max(lane_radius * lane_radius - center_offset * center_offset, 0.0)
                )
                if "half_length" in graph["nodes"][node_id]:
                    along = graph["nodes"][node_id]["half_length"]
                x_pt = info["x"] + along * ax + center_offset * px
                y_pt = info["y"] + along * ay + center_offset * py
                points_to_pass_through.setdefault(node_id, {}).setdefault(
                    seg_uuid, {}
                )[inst_name] = {"x": x_pt, "y": -y_pt, "rim": radius > 1e-12}

    inst_by_name = {inst.get("instance_name"): inst for inst in input_instances}
    width_on = (lane_layout or {}).get("widths") or {}

    def trace_width(inst_name, seg_uuid):
        """Stroke width in px of one trace on one segment."""
        instance = inst_by_name.get(inst_name) or {}
        width = _drawn_trace_stroke_px(instance, stroke_width, appearance_cache)
        if not (_resolved_trace_appearance(instance, appearance_cache) or {}).get("base_color"):
            return width
        on_segment = width_on.get(seg_uuid) or {}
        # A loopback has two lanes but is drawn as one trace.
        return max(
            on_segment.get(name, width)
            for name in (inst_name, f"{inst_name}#loop-out", f"{inst_name}#loop-back")
        )

    junction_dots = []
    # (trace name, its end, other trace's end) for each two spans joined by a
    # curve; an end is (x, y, unit vector out along its segment, width).
    junction_curves = []
    seen_dot = set()
    for node_id, info in node_incident.items():
        if info["degree"] < 3:
            continue
        segs_by_jid = {}
        for seg_uuid in info["segments"]:
            for inst_name in info["seg_instances"].get(seg_uuid) or []:
                jid = (
                    (inst_by_name.get(inst_name) or {}).get("multi_ch_junction_id")
                    or ""
                ).strip()
                if not jid:
                    continue
                # A list in node order, so the stubs do not depend on hashing.
                if seg_uuid not in segs_by_jid.setdefault(jid, []):
                    segs_by_jid[jid].append(seg_uuid)
        for jid, segs in segs_by_jid.items():
            if len(segs) < 3:
                continue
            key = (round(info["x"], 5), round(info["y"], 5), jid)
            if key in seen_dot:
                continue
            seen_dot.add(key)
            if jid in curved_junctions:
                arms = []
                for seg_uuid in segs:
                    angle = math.radians(info["angles"][seg_uuid])
                    for inst_name in info["seg_instances"].get(seg_uuid) or []:
                        inst = inst_by_name.get(inst_name) or {}
                        if (inst.get("multi_ch_junction_id") or "").strip() == jid:
                            pt = points_to_pass_through[node_id][seg_uuid][inst_name]
                            end = (pt["x"], pt["y"], math.cos(angle), math.sin(angle), trace_width(inst_name, seg_uuid))
                            arms.append((seg_uuid, inst_name, end))
                for i, (seg1, name1, end1) in enumerate(arms):
                    joins = inst_by_name[name1].get("joins")
                    for seg2, _name2, end2 in arms[i + 1 :]:
                        if joins is None or (seg1, seg2) in joins or (seg2, seg1) in joins:
                            junction_curves.append((name1, end1, end2))
                continue
            # Lanes end on a circle around the node, offset by the other traces
            # sharing each segment. Each signal joins only itself, at its own
            # dot: its lanes meet where they cross when carried on along their
            # own segments (a harness or channel junction has one signal). A
            # stub runs each lane straight along its axis to beside its
            # signal's meeting point, then into it.
            ends_by_signal = {}
            for seg_uuid in segs:
                for inst_name in info["seg_instances"].get(seg_uuid) or []:
                    inst = inst_by_name.get(inst_name) or {}
                    if (inst.get("multi_ch_junction_id") or "").strip() != jid:
                        continue
                    pt = ((points_to_pass_through.get(node_id) or {}).get(seg_uuid) or {}).get(
                        inst_name
                    )
                    if not pt:
                        continue
                    angle = math.radians(info["angles"][seg_uuid])
                    signal = (inst.get("signal_of_channel_type") or "").strip()
                    ends_by_signal.setdefault(signal, []).append(
                        (
                            pt["x"], -pt["y"], inst_name, math.cos(angle), math.sin(angle),
                            trace_width(inst_name, seg_uuid),
                        )
                    )
            for signal in sorted(ends_by_signal):
                ends = ends_by_signal[signal]
                crossings = []
                for i, (x1, y1, _n1, dx1, dy1, _w1) in enumerate(ends):
                    for x2, y2, _n2, dx2, dy2, _w2 in ends[i + 1 :]:
                        cross = dx1 * dy2 - dy1 * dx2
                        if abs(cross) < 1e-6:
                            continue
                        t = ((x2 - x1) * dy2 - (y2 - y1) * dx2) / cross
                        crossings.append((x1 + t * dx1, y1 + t * dy1))
                points = crossings or [(e[0], e[1]) for e in ends]
                mx = sum(x for x, _ in points) / len(points)
                my = sum(y for _, y in points) / len(points)
                stubs = []
                for ex, ey, inst_name, ux, uy, width in ends:
                    along = (mx - ex) * ux + (my - ey) * uy
                    stubs.append(
                        (inst_name, ex, ey, ex + along * ux, ey + along * uy, mx, my, width)
                    )
                junction_dots.append((mx, my, stubs, jid, signal))

    # --- Phase 3: Assemble point chains, draw paths and labels ---
    svg_elements = []
    # Painted after every trace, in this order (see end_labels_out).
    late_dots = []
    late_mid_labels = []
    late_end_labels = []

    def own_group(inst_name, parts):
        """Parts drawn for a trace outside its trace group, still lit and dimmed with it."""
        return (
            f'<g data-harnice-trace-label="{_svg_xml_attr_escape(inst_name)}" opacity="1">\n'
            + "\n".join(parts)
            + "\n</g>"
        )

    # For instances that set label_once: the names that have a midpoint label, and
    # the roomiest run of each, as (room, trace name, label_svg arguments).
    labelled = []
    roomiest = {}

    # Ordinary hops first so a same-connector loop can sit on the same side
    # of the disconnect as the contact already landed on the other face.
    draw_order = [
        inst for inst in input_instances if inst.get("instance_name") not in self_hops
    ] + [
        inst for inst in input_instances if inst.get("instance_name") in self_hops
    ]
    def connector_art_label(face, away, text, style, side, ink, fill, outline, height, clear=False):
        """Connector art at a trace end, with ``text`` inside: the device's
        (``side`` ``"device"``) or the harness's (``"harness"``).

        ``face`` is on the mating line and the art runs ``away`` from it, into
        its own side. It is ``height`` across (the trace's width), never less
        than its text when it has text. Along the trace it is as short as its
        text allows: with ``clear`` it keeps half its height free by the mating
        line, where the other side's point crosses; then the text; then the
        shaped back, which the text may run into as far as the shape is still
        tall enough for it. The back keeps its proportions at any height:

        - ``round``: a half-round back. ``trapezoidal``: a back with chamfered
          corners. ``square``: a plain rectangle.
        - ``input`` on the harness: its back comes to a point, aimed away from
          the device. ``output`` on the harness: its front comes to a point that
          crosses the mating line into the device, and its back is notched.
        - ``input`` on the device: a block arrow pointing into the device.
          ``output`` on the device: a block arrow pointing at the harness, its
          head crossing the mating line. Both heads are twice as tall as the art.
        - Anything else (``none``): nothing, not even the text.

        The text keeps its size and runs away from the mating line.
        """
        ax, ay = away
        font = float(label_font_size)
        half = (max(height, font * 1.64) if text else height) / 2
        margin = 0.32 * font
        # Half the text's height, with a little room.
        text_half = 0.5 * font
        text_width = max(0.0, _label_width(text, font) - 2 * margin) if text else 0.0
        if style == "output" and side == "device":
            # Past its own head, which crosses the mating line.
            text_start = half + margin
        else:
            text_start = (half if clear else 0.0) + margin
        text_end = text_start + text_width
        # body: where the shaped back starts, as near the mating line as the text allows.
        if not text:
            body = half if style == "output" and side == "device" else 0.0
        elif style == "round":
            body = text_end - math.sqrt(max(half * half - text_half * text_half, 0.0))
        elif style == "trapezoidal":
            body = text_end + margin - half
        elif style == "input" and side == "harness":
            body = text_end - max(half - text_half, 0.0)
        elif style == "output" and side == "harness":
            body = text_end + margin / 2
        elif style == "input" and side == "device":
            body = text_end - max(2 * half - text_half, 0.0)
        else:
            body = text_end + margin
        body = max(body, half if style == "output" and side == "device" else 0.0)
        outline_points = []
        if style == "round":
            outline_points = (
                [(0.0, half)]
                + [(body + half * math.sin(math.pi * k / 16), half * math.cos(math.pi * k / 16)) for k in range(17)]
                + [(0.0, -half)]
            )
        elif style == "trapezoidal":
            # Chamfers 2.88/13.44 of the art's height on each back corner.
            chamfer = 2.88 / 13.44 * 2 * half
            end = body + half
            outline_points = [
                (0.0, half), (end - chamfer, half), (end, half - chamfer),
                (end, chamfer - half), (end - chamfer, -half), (0.0, -half),
            ]
        elif style == "square":
            outline_points = [(0.0, half), (body, half), (body, -half), (0.0, -half)]
        elif style == "input" and side == "harness":
            outline_points = [(0.0, half), (body, half), (body + half, 0.0), (body, -half), (0.0, -half)]
        elif style == "output" and side == "harness":
            outline_points = [
                (-half, 0.0), (0.0, half), (body + half, half), (body, 0.0), (body + half, -half), (0.0, -half),
            ]
        elif style == "input" and side == "device":
            outline_points = [
                (0.0, half), (body, half), (body, 2 * half), (body + 2 * half, 0.0),
                (body, -2 * half), (body, -half), (0.0, -half),
            ]
        elif style == "output" and side == "device":
            outline_points = [
                (-half, 0.0), (half, 2 * half), (half, half), (body, half),
                (body, -half), (half, -half), (half, -2 * half),
            ]
        if not outline_points:
            return ""
        parts = []
        if outline_points:
            corners = []
            for along, across in outline_points:
                x = face["x"] + ax * along - ay * across
                y = face["y"] + ay * along + ax * across
                # Point y is up; SVG y is down.
                corners.append(f"{x:.3f},{-y:.3f}")
            fill = appearance.normalize_color_into_rrggbb(fill)
            stroke = appearance.normalize_color_into_rrggbb(outline)
            if appearance.to_rgb(fill) == (0, 0, 0):
                stroke = fill
            parts.append(
                f'<polygon class="trace-end-label" points="{" ".join(corners)}" fill="{fill}" '
                f'stroke="{stroke}" stroke-width="{CONNECTOR_ART_OUTLINE_PX}" stroke-linejoin="miter"/>'
            )
        if text:
            angle = upright_wire_label_angle(math.degrees(math.atan2(ay, ax)))
            # The text starts a margin past the clear stretch by the mating line
            # and runs away from it, whichever way it reads once upright.
            reads_away = math.cos(math.radians(angle)) * ax + math.sin(math.radians(angle)) * ay > 0
            x, y = face["x"] + ax * text_start, face["y"] + ay * text_start
            parts.append(
                f'<text x="0" y="0" text-anchor="{"start" if reads_away else "end"}" font-size="{font:.4f}" '
                f'transform="translate({x:.3f},{-y:.3f}) rotate({-angle:.3f})" '
                f'style="fill:{appearance.normalize_color_into_rrggbb(ink)};dominant-baseline:middle;'
                f'font-weight:normal;font-family:Arial, Helvetica, sans-serif">{escape_svg_text(text)}</text>'
            )
        return "<g>\n" + "\n".join(parts) + "\n</g>"

    for instance in draw_order:
        inst_name = instance.get("instance_name")
        path_info = instance_paths.get(inst_name, {})
        path_segments = path_info.get("path_segments", [])
        path_directions = path_info.get("path_directions", [])

        hop = self_hops.get(inst_name)
        if hop is not None:
            if hop.get("synthetic"):
                point_chain = _self_hop_local_point_chain(
                    graph, hop["node"], segment_spacing
                )
            else:
                out_info = instance_paths.get(hop["out_name"], {})
                back_info = instance_paths.get(hop["back_name"], {})
                out_chain = _assemble_trace_point_chain(
                    graph,
                    points_to_pass_through,
                    out_info.get("path_segments", []),
                    out_info.get("path_directions", []),
                    hop["out_name"],
                    lane_offsets,
                    seg_radius,
                )
                back_chain = _assemble_trace_point_chain(
                    graph,
                    points_to_pass_through,
                    back_info.get("path_segments", []),
                    back_info.get("path_directions", []),
                    hop["back_name"],
                    lane_offsets,
                    seg_radius,
                )
                if out_chain and back_chain:
                    # Joining the lanes with their own tangents is the U at the
                    # free end: outbound keeps going, the return comes back.
                    peer = _peer_face_for_self_hop(
                        input_instances,
                        endpoint_contacts,
                        instance,
                        hop.get("from_channel") or "",
                        hop["node"],
                    )
                    if peer and peer[0] in graph["nodes"]:
                        node_xy = graph["nodes"][hop["node"]]
                        other_xy = graph["nodes"][peer[0]]
                        back_peer = _peer_face_for_self_hop(
                            input_instances,
                            endpoint_contacts,
                            instance,
                            hop.get("to_channel") or "",
                            hop["node"],
                        )
                        point_chain = _orient_self_hop_chains(
                            out_chain,
                            back_chain,
                            (node_xy["x"], node_xy["y"]),
                            (other_xy["x"], other_xy["y"]),
                            peer[1],
                            back_peer[1] if back_peer and back_peer[0] == peer[0] else None,
                        )
                    else:
                        point_chain = out_chain + back_chain
                else:
                    point_chain = _self_hop_local_point_chain(
                        graph, hop["node"], segment_spacing
                    )
        else:
            if not path_segments:
                continue
            point_chain = _assemble_trace_point_chain(
                graph,
                points_to_pass_through,
                path_segments,
                path_directions,
                inst_name,
                lane_offsets,
                seg_radius,
            )

        if not point_chain:
            cli.warn(f"empty chain for '{inst_name}'")
            continue

        point_chain = _untangle_trace_circles(point_chain)

        if endpoint_contacts is not None and hop is not None:
            contacts = endpoint_contacts.setdefault(inst_name, {})
            start = _trace_endpoint_contact(point_chain[0], True)
            end = _trace_endpoint_contact(point_chain[-1], False)
            contacts[hop["node"]] = start
            contacts["__self_hop__"] = {
                "node": hop["node"],
                "from_channel": hop.get("from_channel") or "",
                "to_channel": hop.get("to_channel") or "",
                "start": start,
                "end": end,
            }
        elif endpoint_contacts is not None:
            contacts = endpoint_contacts.setdefault(inst_name, {})
            for which, seg_uuid, direction, point, departs in (
                ("start", path_segments[0], path_directions[0], point_chain[0], True),
                ("end", path_segments[-1], path_directions[-1], point_chain[-1], False),
            ):
                info = graph["segments"][seg_uuid]
                node_a = info["node_at_end_a"]
                node_b = info["node_at_end_b"]
                if direction == "a_to_b":
                    node_id = node_a if which == "start" else node_b
                else:
                    node_id = node_b if which == "start" else node_a
                if which == "start":
                    start_node = node_id
                else:
                    end_node = node_id
                contacts[node_id] = {
                    "x": point["x"],
                    "y": -point["y"],
                    "tangent": point.get("tangent", 0.0),
                    "departs": departs,
                }

        if hop is not None:
            chain_ends = (hop["node"], hop["node"])
        else:
            first = graph["segments"][path_segments[0]]
            last = graph["segments"][path_segments[-1]]
            chain_ends = (
                first["node_at_end_a"] if path_directions[0] == "a_to_b" else first["node_at_end_b"],
                last["node_at_end_b"] if path_directions[-1] == "a_to_b" else last["node_at_end_a"],
            )

        kind = {
            "harness": "harness",
            "harness-channel": "channel",
            "channel": "channel",
            "circuit": "circuit",
        }.get(instance.get("end_style_type") or instance.get("item_type"))
        # How each end at a device connector is drawn: what the caller gives,
        # else from that device's signals list.
        end_styles = {}
        if kind:
            from harnice.utils import system_utils

            for node_id, at_start in zip(chain_ends, (True, False)):
                node = graph["nodes"].get(node_id) or {}
                if not node.get("connector_name"):
                    continue
                field = f"trace_end_styles_at_end_{'a' if at_start else 'b'}"
                side = "from" if at_start else "to"
                end_styles[at_start] = instance.get(field) or system_utils._trace_end_styles(
                    node.get("device_refdes"),
                    node["connector_name"],
                    kind,
                    channel_id=instance.get(f"this_harness_{side}_device_channel_id") or "",
                    cavity=instance.get(f"device_side_{side}_cavity") or "",
                )

        setbacks = instance.get("end_setbacks") or {}
        if setbacks:
            distances = [setbacks.get(node, 0.0) for node in chain_ends]
            if any(distances):
                # Leave the trace's own end labels room along it.
                own_widths = [
                    _label_width(text, label_font_size) if text else 0.0
                    for text in (instance.get("print_name_at_end_a"), instance.get("print_name_at_end_b"))
                ]
                route = None
                if hop is None:
                    route = []
                    for seg_uuid, direction in zip(path_segments, path_directions):
                        info = graph["segments"][seg_uuid]
                        a, b = info["node_at_end_a"], info["node_at_end_b"]
                        route.append((seg_uuid, a, b) if direction == "a_to_b" else (seg_uuid, b, a))
                point_chain = _set_back_trace_ends(
                    point_chain, *distances, keep=sum(own_widths), graph=graph, route=route,
                    reach=(own_widths[0], own_widths[1]),
                )
                if endpoint_contacts is not None:
                    contacts = endpoint_contacts[inst_name]
                    if hop is not None:
                        ends = (contacts["__self_hop__"]["start"], contacts["__self_hop__"]["end"])
                    else:
                        ends = (contacts[chain_ends[0]], contacts[chain_ends[1]])
                    for contact, point, distance in zip(ends, (point_chain[0], point_chain[-1]), distances):
                        if distance:
                            contact["drawn"] = {
                                "x": point["x"], "y": -point["y"],
                                "tangent": point.get("tangent", 0.0), "set_back": True,
                            }

        # Where each end now is, and the wire's direction there away from its
        # node: at_start -> (end point, direction). The direction is along the
        # wire at the end, not toward the next point, which may be partway
        # round a turn that starts there.
        end_at = {}
        for at_start in (True, False):
            tip = point_chain[0] if at_start else point_chain[-1]
            inner = None
            for point in point_chain[1:] if at_start else point_chain[-2::-1]:
                if math.hypot(point["x"] - tip["x"], point["y"] - tip["y"]) > 1e-9:
                    inner = point
                    break
            if inner is None:
                continue
            run = math.hypot(inner["x"] - tip["x"], inner["y"] - tip["y"])
            away = ((inner["x"] - tip["x"]) / run, (inner["y"] - tip["y"]) / run)
            if tip.get("tangent") is not None:
                along = (math.cos(math.radians(tip["tangent"])), math.sin(math.radians(tip["tangent"])))
                sign = 1.0 if along[0] * away[0] + along[1] * away[1] >= 0 else -1.0
                away = (along[0] * sign, along[1] * sign)
            end_at[at_start] = (tip, away)

        merges = instance.get("merges_into")
        if merges:
            # Carry on to where the trace it merges into leaves this node.
            at_start = instance.get("from_node_id") == merges["node"]
            meeting = points_to_pass_through[merges["node"]][merges["segment"]][merges["trace"]]
            near = point_chain[0 if at_start else -1]
            meeting = dict(near, x=meeting["x"], y=meeting["y"], seg_uuid=merges["segment"])
            point_chain = [meeting] + point_chain if at_start else point_chain + [meeting]

        trace_appearance = _resolved_trace_appearance(instance, appearance_cache)
        trace_group = []
        widths = [trace_width(inst_name, point.get("seg_uuid")) for point in point_chain]
        # A trace ends flat wherever it ends at a device connector, so the art
        # there hides the end. Its other ends are round.
        round_ends = [True, True]
        for at_start in end_styles:
            round_ends[0 if at_start else 1] = False
        if max(widths) - min(widths) > 1e-6 or not all(round_ends):
            _draw_trace_with_widths(point_chain, widths, trace_appearance, trace_group, round_ends=round_ends)
        else:
            # The widths are px; the rainbow placeholder sets its own.
            path_width = stroke_width
            if abs(widths[0] - _drawn_trace_stroke_px(instance, stroke_width, appearance_cache)) > 1e-6:
                path_width = widths[0] / 96
            draw_styled_path(point_chain, path_width, trace_appearance, trace_group)

        end_ink, end_fill, end_outline = _label_square_colors(
            trace_appearance, "white", "black", "black"
        )

        mid_ink, mid_fill, mid_outline = _label_square_colors(
            trace_appearance, "black", "white", "black"
        )

        # Each end at a device connector is a mating line where the trace ends:
        # the harness's art runs back over the trace from it, with the end's
        # label inside, and the device's art runs on into the device, with what
        # the device calls that end (its connector for a harness, its channel or
        # contact for a channel or circuit). The side whose point crosses the
        # line is drawn on top: a device output's head over the harness, else
        # the harness over the device. Any other labelled end has the square
        # label over the trace.
        end_labels = []
        block_color = (trace_appearance or {}).get("base_color") or "#808080"
        for at_start, text in (
            (True, instance.get("print_name_at_end_a")),
            (False, instance.get("print_name_at_end_b")),
        ):
            if at_start not in end_at:
                continue
            tip, away = end_at[at_start]
            styles = end_styles.get(at_start)
            if not styles:
                if text:
                    half_length = _label_width(text, label_font_size) / 2
                    end_labels.append(
                        label_svg(
                            tip["x"] + away[0] * half_length,
                            tip["y"] + away[1] * half_length,
                            math.degrees(math.atan2(away[1], away[0])),
                            text,
                            text_color=end_ink,
                            background_color=end_fill,
                            outline=end_outline,
                            font_size=label_font_size,
                        )
                    )
                continue
            width = trace_width(inst_name, tip.get("seg_uuid"))
            # The device's art takes the signals list's color when it gives
            # one, else the trace's.
            device_ink, device_fill, device_outline = end_ink, end_fill, end_outline
            if styles["device_color"]:
                device_fill = styles["device_color"]
                device_ink = appearance.black_or_white_to_contrast_with_color(styles["device_color"])
                device_outline = "#000000"
            # The device's connector, channel or contact: what the caller
            # gives, else from the row.
            field = f"device_name_at_end_{'a' if at_start else 'b'}"
            if field in instance:
                name = instance[field] or ""
            elif kind == "harness":
                node = graph["nodes"].get(chain_ends[0 if at_start else 1]) or {}
                name = node.get("connector_name") or ""
            else:
                name = _device_side_name(instance, "from" if at_start else "to")
            # Each keeps clear by the mating line only where the other's point crosses it.
            device_art = connector_art_label(
                tip, (-away[0], -away[1]), name, styles["device_style"], "device",
                device_ink, device_fill, device_outline, width,
                clear=styles["harness_style"] == "output",
            )
            harness_art = connector_art_label(
                tip, away, text or "", styles["harness_style"], "harness",
                end_ink, end_fill if text else block_color, end_outline if text else "#000000", width,
                clear=styles["device_style"] == "output",
            )
            pieces = [device_art, harness_art] if styles["device_style"] != "output" else [harness_art, device_art]
            end_labels.extend(piece for piece in pieces if piece)

        # End labels go over every trace, so another trace never covers them:
        # to the caller's list, or after all the traces here.
        if end_labels:
            (end_labels_out if end_labels_out is not None else late_end_labels).append(own_group(inst_name, end_labels))

        # Midpoint labels on long sub-segments — skipped if field is absent
        mid_labels = []
        print_name = instance.get("print_name")
        label_once = instance.get("label_once")
        if print_name:
            for i in range(len(point_chain) - 1):
                pt_a = point_chain[i]
                pt_b = point_chain[i + 1]
                if pt_a.get("seg_uuid") != pt_b.get("seg_uuid"):
                    continue
                dx = pt_b["x"] - pt_a["x"]
                dy = pt_b["y"] - pt_a["y"]
                run = math.hypot(dx, dy)
                if label_once and run > 1e-9:
                    # The run less what the trace's end labels cover of it.
                    start, end = 0.0, run
                    if i == 0 and instance.get("print_name_at_end_a"):
                        start = _label_width(instance["print_name_at_end_a"], label_font_size)
                    if i == len(point_chain) - 2 and instance.get("print_name_at_end_b"):
                        end = run - _label_width(instance["print_name_at_end_b"], label_font_size)
                    if label_once not in roomiest or end - start > roomiest[label_once][0] + 1e-6:
                        middle = (start + end) / 2 / run
                        x, y = pt_a["x"] + dx * middle, pt_a["y"] + dy * middle
                        if instance.get("bom_circle"):
                            # Center the box and its circle together.
                            reading = math.radians(upright_wire_label_angle(pt_a["tangent"]))
                            x += label_font_size * math.cos(reading)
                            y += label_font_size * math.sin(reading)
                        roomiest[label_once] = (
                            end - start,
                            inst_name,
                            {
                                "x": x,
                                "y": y,
                                "angle": pt_a["tangent"],
                                "text": print_name,
                                "text_color": mid_ink,
                                "background_color": mid_fill,
                                "outline": mid_outline,
                                "font_size": label_font_size,
                                "bom_line_number": instance.get("bom_circle"),
                            },
                        )
                if run >= min_label_segment_length:
                    labelled.append(label_once)
                    mid_labels.append(
                        label_svg(
                            (pt_a["x"] + pt_b["x"]) / 2,
                            (pt_a["y"] + pt_b["y"]) / 2,
                            pt_a["tangent"],
                            print_name,
                            text_color=mid_ink,
                            background_color=mid_fill,
                            outline=mid_outline,
                            font_size=label_font_size,
                            bom_line_number=instance.get("bom_circle"),
                        )
                    )

        svg_elements.append(
            _trace_group_open_tag(instance, trace_group_opacity)
            + "\n"
            + "\n".join(trace_group)
            + "\n</g>"
        )
        if mid_labels:
            (mid_labels_out if mid_labels_out is not None else late_mid_labels).append(own_group(inst_name, mid_labels))

    for label_once, (_room, owner, label) in roomiest.items():
        if label_once not in labelled:
            (mid_labels_out if mid_labels_out is not None else late_mid_labels).append(
                own_group(owner, [label_svg(**label)])
            )

    for inst_name, (x1, y1, ux1, uy1, width1), (x2, y2, ux2, uy2, width2) in junction_curves:
        # Into the node along the first segment, out along the second.
        curve = []
        _draw_trace_with_widths(
            [
                {"x": x1, "y": y1, "tangent": math.degrees(math.atan2(uy1, -ux1))},
                {"x": x2, "y": y2, "tangent": math.degrees(math.atan2(-uy2, ux2))},
            ],
            [width1, width2],
            _resolved_trace_appearance(inst_by_name[inst_name], appearance_cache),
            curve,
            round_ends=False,
        )
        svg_elements.append(
            f'<g class="junction-curve" data-harnice-trace-label="{_svg_xml_attr_escape(inst_name)}" opacity="1">\n'
            + "\n".join(curve)
            + "\n</g>"
        )

    if junction_dots:
        # Stubs belong to their own traces, so they show, hide and highlight
        # with them. They go before the dots so the dots paint over them.
        for _cx, _cy, stubs, _jid, _signal in junction_dots:
            for inst_name, ex, ey, fx, fy, mx, my, width in stubs:
                if math.hypot(ex - mx, ey - my) < 1e-9:
                    continue
                inst = inst_by_name.get(inst_name) or {}
                color = (
                    _resolved_trace_appearance(inst, appearance_cache) or {}
                ).get("base_color") or "#000000"
                esc_inst = _svg_xml_attr_escape(inst_name)
                svg_elements.append(
                    f'<g data-harnice-trace-label="{esc_inst}" opacity="1">\n'
                    f'<path class="multi-ch-junction-stub" '
                    f'd="M {ex:.4f},{ey:.4f} L {fx:.4f},{fy:.4f} L {mx:.4f},{my:.4f}" '
                    f'fill="none" stroke="{color}" stroke-width="{width:.4f}" '
                    f'stroke-linecap="round" stroke-linejoin="round"/>\n</g>'
                )
        dots_by_key = {}
        for cx, cy, stubs, jid, signal in junction_dots:
            # As wide as the widest harness or combined trace meeting here, or
            # twice as wide as the widest channel or circuit trace.
            r = max(stub[-1] for stub in stubs)
            if any((inst_by_name.get(stub[0]) or {}).get("item_type") in ("harness", "trace") for stub in stubs):
                r /= 2
            dots_by_key.setdefault((jid, signal), []).append((cx, cy, r))
        dot_parts = ['<g id="multi-ch-junction-dots" pointer-events="none">']
        for (jid, signal), dots in dots_by_key.items():
            # One dot per signal, labelled jid.signal, shown with that signal.
            esc_jid = _svg_xml_attr_escape(jid)
            esc_label = _svg_xml_attr_escape(
                f"multi-ch-junction-{jid}-{signal}-dot" if signal else f"multi-ch-junction-{jid}-dot"
            )
            text = f"{jid}.{signal}" if signal else jid
            dot_parts.append(
                f'<g data-harnice-trace-label="{esc_label}" '
                f'data-harnice-junction="{esc_jid}" opacity="1">'
            )
            # A plain circle in its traces' base color when they share one,
            # else blue with white text. No outline.
            colored = [
                _resolved_trace_appearance(inst, appearance_cache)
                for inst in input_instances
                if (inst.get("multi_ch_junction_id") or "").strip() == jid
                and (inst.get("signal_of_channel_type") or "").strip() == signal
            ]
            colors = {(a or {}).get("base_color") for a in colored}
            dot_appearance = colored[0] if len(colors) == 1 and None not in colors else None
            dot_ink, dot_fill, _outline = _label_square_colors(
                dot_appearance, "#ffffff", "#3a6ea5", "black"
            )
            for cx, cy, r in dots:
                nchar = max(len(text), 1)
                font = min(r * 1.05, (r * 1.7) / (nchar * 0.55))
                text_escaped = escape_svg_text(text)
                dot_parts.append(
                    f'<circle class="multi-ch-junction-dot" '
                    f'data-harnice-junction="{esc_jid}" '
                    f'cx="{cx}" cy="{cy}" r="{r:.4f}" fill="{dot_fill}"/>'
                )
                dot_parts.append(
                    f'<text class="multi-ch-junction-dot-label" '
                    f'data-harnice-junction="{esc_jid}" '
                    f'x="{cx}" y="{cy}" text-anchor="middle" font-size="{font:.4f}" '
                    f'style="fill:{dot_ink};dominant-baseline:middle;font-weight:normal;'
                    f'font-family:Arial, Helvetica, sans-serif">{text_escaped}</text>'
                )
            dot_parts.append("</g>")
        dot_parts.append("</g>")
        (dots_out if dots_out is not None else late_dots).append("\n".join(dot_parts))

    svg_elements.extend(late_dots + late_mid_labels + late_end_labels)
    return "\n".join(svg_elements)


def draw_clean_line(
    from_coords,
    to_coords,
    scale=1,
    from_arrowhead=False,
    to_arrowhead=True,
    stroke="black",
    thickness=1,
):
    """
    Use this when a build that is writing an SVG needs a line between two instance locations.

    Generates SVG markup for a line connecting two instance locations, with optional arrowheads.

    Coordinates are given in inches and converted to pixels (96 dpi) with Y-axis
    flipped for the SVG coordinate system.

    Args:
        from_coords (tuple): Starting (x, y) in inches.
        to_coords (tuple): Ending (x, y) in inches.
        scale (float): Scale factor for arrowhead size and line thickness. Defaults to 1.
        from_arrowhead (bool): If True, draw an arrowhead at the start. Defaults to False.
        to_arrowhead (bool): If True, draw an arrowhead at the end. Defaults to True.
        stroke (str): Style color token for the line. Defaults to "black".
        thickness (float): Line thickness in pixels before scaling. Defaults to 1.

    Returns:
        str: SVG markup string, or empty string if coordinates are identical.
    """
    stroke = appearance.normalize_color_into_rrggbb(stroke)
    fx, fy = from_coords[0] * 96, from_coords[1] * -96
    tx, ty = to_coords[0] * 96, to_coords[1] * -96

    dx = tx - fx
    dy = ty - fy
    line_len = math.hypot(dx, dy)

    if line_len == 0:
        return ""

    ux = dx / line_len
    uy = dy / line_len

    arrow_len = 8 / scale
    arrow_wid = 6 / scale

    svg_parts = [
        f'<line x1="{fx}" y1="{fy}" x2="{tx}" y2="{ty}" '
        f'stroke="{stroke}" stroke-width="{thickness / scale}"/>'
    ]

    def arrowhead(px, py, ux, uy):
        perp_x = -uy
        perp_y = ux
        p1x = px - ux * arrow_len + perp_x * (arrow_wid / 2)
        p1y = py - uy * arrow_len + perp_y * (arrow_wid / 2)
        p2x = px - ux * arrow_len - perp_x * (arrow_wid / 2)
        p2y = py - uy * arrow_len - perp_y * (arrow_wid / 2)
        return f'<polygon points="{px},{py} {p1x},{p1y} {p2x},{p2y}" fill="{stroke}"/>'

    if from_arrowhead:
        svg_parts.append(arrowhead(tx, ty, ux, uy))

    if to_arrowhead:
        svg_parts.append(arrowhead(fx, fy, -ux, -uy))

    return "".join(svg_parts)
