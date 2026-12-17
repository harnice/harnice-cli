"""Trace overlays drawn over the system block diagram.

A build script builds a tree of what is drawn on each segment of the block
diagram and passes it to ``draw``::

    {segment id: {instance name: {instance drawn inside it: {...}}}}

The traces listed straight under a segment sit side by side on it, and what is
listed under a trace is drawn inside that trace on that segment. A trace is
drawn over every segment it is listed on. ``segments`` lists the segment ids
and ``on_segment`` lists the instances routed over one, so a build can file
each instance under its segments.

``draw`` writes ``trace_overlays/{name}.svg``. Each trace group in it carries
``data-harnice-sources``, the instances it stands for, and the ``<svg>`` tag
carries ``data-harnice-block-diagram-sha256``, the block diagram it was drawn on.

Formatting is given on each call, for the whole overlay and for each item type.
Nothing global is read or changed. Every length is in points as printed at
``print_scale``.

The three ``skinny-`` overlays (``skinny-channels``, ``skinny-circuits``,
``skinny-harnesses``) draw every harness-channel, circuit or harness in thin
traces; ``skinny_channels``, ``skinny_circuits`` and ``skinny_harnesses`` draw
them, and the console's Analyze mode opens on ``skinny-channels``. Analyze can
show any overlay a build draws.
"""

import copy
import hashlib
import html
import math
import os
import re
import time
import types
from typing import Any

from harnice import fileio

# Block-diagram units (96 per inch) in one point.
POINT = 96 / 72

DEFAULTS = types.MappingProxyType(
    {
        "line_width": 0.375,
        "lane_width": 1.125,
        "font_size": 4.0,
        # None sizes the shortest labelled span from the diagram's size.
        "min_label_length": None,
        "min_turn_radius": 3.375,
    }
)

SKINNY_NAMES = ("skinny-channels", "skinny-circuits", "skinny-harnesses")

# Style of the skinny_ functions: labels twice as tall as the trace is wide, on
# segments at least 125 diagram px long.
SKINNY_STYLE = types.MappingProxyType(
    {
        "line_width": 1.5,
        "lane_width": 2.25,
        "font_size": 3,
        "min_label_length": 125 * 72 / 96,
        "min_turn_radius": 2.25,
    }
)

# Item types a tree may list. ``formats`` may also set "junction", for the
# traces ``draw(..., junctions=True)`` adds.
ROUTABLE_ITEM_TYPES = ("harness", "harness-channel", "circuit", "channel")

_FOLDER = "trace_overlays"
_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_CONTENTS_OPEN = '<g id="trace-overlay-contents">'
# The routing of the block diagram as it was last read; see ``_network``.
_NETWORK = {}


def _format(line_width=None, lane_width=None, font_size=None, min_label_length=None, min_turn_radius=None):
    """The formatting a call sets, checked. Arguments left as None are not set."""
    given = {
        "line_width": line_width,
        "lane_width": lane_width,
        "font_size": font_size,
        "min_label_length": min_label_length,
        "min_turn_radius": min_turn_radius,
    }
    out = {}
    for key, value in given.items():
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"{key} must be a number; got {value!r}")
        if not math.isfinite(value):
            raise ValueError(f"{key} must be a finite number; got {value!r}")
        if value < 0 or (value == 0 and key != "min_label_length"):
            raise ValueError(f"{key} must be greater than 0; got {value!r}")
        out[key] = float(value)
    return out


def _drawing(fmt, print_scale, extra=None):
    """Formatting in points as the drawing's numbers, in diagram units."""
    min_label = fmt["min_label_length"]
    out = {
        "stroke_width": fmt["line_width"] / 72 / print_scale,
        "segment_spacing": fmt["lane_width"] * POINT / print_scale,
        "label_font_size": fmt["font_size"] * POINT / print_scale,
        "min_label_segment_length": None if min_label is None else min_label * POINT / print_scale,
        "min_turn_radius": fmt["min_turn_radius"] * POINT / print_scale,
    }
    out.update(extra or {})
    return out


def _harness_channels_of(channel_row, rows):
    group_name = channel_row.get("channel_group")
    return [
        row
        for row in rows
        if row.get("item_type") == "harness-channel"
        and group_name
        and row.get("channel_group") == group_name
    ]


def _network():
    """``(graph, rows, routes)`` of the block diagram and instances as they are now.

    ``routes`` maps each instance the drawing can route to its segment ids, in
    path order: a harness-channel or circuit as it is drawn on its own, a
    harness over its own runs, a channel over its harness-channels. Kept until
    the block diagram, the instances file or the system connector list changes.
    """
    from harnice.lists import instances
    from harnice.utils import block_diagram_utils, system_utils

    files = [fileio.path(n) for n in ("block diagram", "instances", "system connector list")]
    key = []
    for file_path in files:
        try:
            stat = os.stat(file_path)
            key.append((file_path, stat.st_mtime_ns, stat.st_size))
        except OSError:
            key.append((file_path, None, None))
    if _NETWORK.get("key") == key:
        return _NETWORK["graph"], _NETWORK["rows"], _NETWORK["routes"]

    with open(files[0], "r", encoding="utf-8") as f:
        tree = block_diagram_utils._parse_block_diagram_svg_string(f.read())
    root = tree.getroot()
    graph = block_diagram_utils._build_harness_network_graph_from_block_diagram(
        root, block_diagram_utils._svg_build_parent_map(root)
    )
    rows = instances.read()
    routes = {}

    def add(owner, segment_ids):
        route = routes.setdefault(owner, [])
        for segment_id in segment_ids:
            if segment_id not in route:
                route.append(segment_id)

    for harnesses_only in (False, True):
        out = {}
        try:
            system_utils.block_diagram_harness_overlay_markup(
                [] if harnesses_only else [
                    dict(row) for row in rows
                    if row.get("item_type") in ("harness-channel", "circuit")
                ],
                harnesses_only=harnesses_only,
                drawing=_drawing(DEFAULTS, 1, {"paths_out": out}),
            )
        except ValueError as exc:
            # A system with no harness wires drawn yet has nothing to route.
            if "No harness wire segments" not in str(exc):
                raise
        # Harness traces are named harness-{n}:{refdes}; loopbacks add #loop-out.
        owner_of = {
            inst.get("instance_name"): inst.get("harness") if harnesses_only else inst.get("instance_name")
            for inst in out.get("instances") or []
        }
        for trace_name, trace_path in (out.get("paths") or {}).items():
            owner = owner_of.get(trace_name.split("#", 1)[0])
            if owner:
                add(owner, trace_path.get("path_segments") or [])
    for row in rows:
        if row.get("item_type") == "channel":
            for harness_channel in _harness_channels_of(row, rows):
                add(row.get("instance_name"), routes.get(harness_channel.get("instance_name")) or [])
    _NETWORK.clear()
    _NETWORK.update(key=key, graph=graph, rows=rows, routes=routes)
    return graph, rows, routes


def _matching(rows, item_type, where, columns):
    wanted = {}
    for column, value in columns.items():
        values = value if isinstance(value, (list, tuple)) else [value]
        wanted[column] = [str(v) for v in values]
    out = []
    for row in rows:
        if item_type is not None and row.get("item_type") != item_type:
            continue
        if any(str(row.get(column, "")) not in values for column, values in wanted.items()):
            continue
        if where is not None and not where(row):
            continue
        out.append(row.get("instance_name"))
    return out


def select(item_type: str | None = None, where: Any = None, **columns: str | list):
    """
    Use this when a trace overlay needs the names of the instances that match some rules.

    **Args:**
    - `item_type` (str): Keep only this item type. None keeps every type.
    - `where` (callable): Keep only rows for which ``where(row)`` is true.
    - `columns` (str or list): Keep only rows whose column equals the value, or
      one of the values in a list. For example ``this_channel_from_channel_type=[a, b]``.

    **Returns:**
    - `list`: Instance names, in instances-file order.
    """
    from harnice.lists import instances

    return _matching(instances.read(), item_type, where, columns)


def segments():
    """
    Use this when a trace overlay tree needs every segment of the block diagram.

    **Returns:**
    - `list`: Segment ids (harness wire and bus ids), in the same order every build.
    """
    graph, _rows, _routes = _network()
    return list(graph["segments"])


def on_segment(segment: str, item_type: str | None = None, where: Any = None, **columns: str | list):
    """
    Use this when a trace overlay tree needs the instances routed over one segment.

    An instance is on a segment when it is drawn over it on its own: a
    harness-channel or circuit along its path, a harness over its own runs, a
    channel over its harness-channels. Filters work as in ``select``.

    **Args:**
    - `segment` (str): Segment id, from ``segments``.
    - `item_type` (str): Keep only this item type. None keeps every type.
    - `where` (callable): Keep only rows for which ``where(row)`` is true.
    - `columns` (str or list): Keep only rows whose column equals the value, or
      one of the values in a list.

    **Returns:**
    - `list`: Instance names, in instances-file order.

    **Raises:**
    - `ValueError`: For a segment that is not on the block diagram.
    """
    graph, rows, routes = _network()
    if segment not in graph["segments"]:
        raise ValueError(f"No segment {segment!r} on the block diagram.")
    return [
        name for name in _matching(rows, item_type, where, columns)
        if segment in (routes.get(name) or ())
    ]


def _tree_of(item_type):
    tree = {}
    for segment in segments():
        names = on_segment(segment, item_type=item_type)
        if names:
            tree[segment] = {name: {} for name in names}
    return tree


def channels_tree():
    """
    Use this when a build should draw every channel trace, as ``skinny_channels`` does.

    Draw it with ``junctions=True`` to add the multi-channel junctions.

    **Returns:**
    - `dict`: Every harness-channel, on each segment it is routed over.
    """
    return _tree_of("harness-channel")


def circuits_tree():
    """
    Use this when a build should draw every circuit trace, as ``skinny_circuits`` does.

    **Returns:**
    - `dict`: Every circuit, on each segment it is routed over.
    """
    return _tree_of("circuit")


def harnesses_tree():
    """
    Use this when a build should draw every harness trace, as ``skinny_harnesses`` does.

    **Returns:**
    - `dict`: Every harness, on each segment of its runs.
    """
    return _tree_of("harness")


def path(name: str):
    """
    Use this when code needs the file a trace overlay is written to.

    **Args:**
    - `name` (str): Overlay name.

    **Returns:**
    - `str`: Path of ``trace_overlays/{name}.svg``.
    """
    return os.path.join(fileio.dirpath(_FOLDER), f"{name}.svg")


_HASH_ATTRIBUTE = "data-harnice-block-diagram-sha256"


def _diagram_hash():
    try:
        with open(fileio.path("block diagram"), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except FileNotFoundError:
        return ""


def clear():
    """Delete every overlay file. The system build calls this before the build instructions.

    Also deletes the ``.json`` files older builds wrote next to each overlay.
    """
    folder = fileio.dirpath(_FOLDER)
    if not os.path.isdir(folder):
        return
    for filename in sorted(os.listdir(folder)):
        if filename.endswith(".svg") or filename.endswith(".json"):
            os.remove(os.path.join(folder, filename))


def drawn():
    """Every overlay the last build drew: ``[{"name", "stale"}]``, sorted by name.

    ``stale`` is True when the block diagram changed after the overlay was drawn.
    """
    folder = fileio.dirpath(_FOLDER)
    if not os.path.isdir(folder):
        return []
    diagram_hash = _diagram_hash()
    out = []
    for filename in sorted(os.listdir(folder)):
        if not filename.endswith(".svg"):
            continue
        with open(os.path.join(folder, filename), "r", encoding="utf-8") as f:
            opening = re.match(r"<svg\b[^>]*>", f.read())
        if opening is None or "data-harnice-trace-overlay=" not in opening.group(0):
            continue
        drawn_hash = re.search(rf'{_HASH_ATTRIBUTE}="([^"]*)"', opening.group(0))
        out.append({
            "name": filename[: -len(".svg")],
            "stale": drawn_hash is None or drawn_hash.group(1) != diagram_hash,
        })
    return out


def mark_current():
    """Stamp every overlay with the block diagram as it is now.

    The system build calls this after it writes the block diagram, which it
    changes after the build instructions drew the overlays.
    """
    folder = fileio.dirpath(_FOLDER)
    if not os.path.isdir(folder):
        return
    diagram_hash = _diagram_hash()
    for filename in sorted(os.listdir(folder)):
        if not filename.endswith(".svg"):
            continue
        svg_file = os.path.join(folder, filename)
        with open(svg_file, "r", encoding="utf-8") as f:
            text = f.read()
        stamped = re.sub(rf'{_HASH_ATTRIBUTE}="[^"]*"', f'{_HASH_ATTRIBUTE}="{diagram_hash}"', text, count=1)
        if stamped != text:
            with open(svg_file, "w", encoding="utf-8") as f:
                f.write(stamped)


def read_markup(name):
    """Trace markup of a written overlay, or None when it was not drawn."""
    try:
        with open(path(name), "r", encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return None
    start = text.find(_CONTENTS_OPEN)
    end = text.rfind("</g>")
    if start < 0 or end < start:
        return None
    return text[start + len(_CONTENTS_OPEN) : end].strip("\n")


def combine(into: str, appearance: dict | None = None):
    """
    Use this when a trace overlay should draw several instances as one trace.

    Returns a marker. Give it to an instance in the tree passed to ``draw``, in
    place of what is drawn inside that instance::

        tree[segment][harness][harness_channel] = trace_overlays.combine("type 2 signals")

    On that segment the instance is not drawn. One trace named ``into`` is drawn
    for every instance marked with that name under the same parent. The same
    name under two harnesses is one trace in each. An instance can be combined
    on some segments and drawn on its own on others. Instances added to the
    marker, as to any other instance's dict, are drawn inside the combined trace;
    use a copy of the marker on each segment then.

    The instances of one trace must share one item type, and the trace uses that
    type's formatting. Passthrough crossings are not drawn for it.

    **Args:**
    - `into` (str): Name of the combined trace, shown as its label.
    - `appearance` (dict): Appearance of the combined trace, for example
      ``{"base_color": "#E24B4A"}``. None uses the color its first instance (in
      instances-file order) has on its own. Markers of one trace that give an
      appearance must give the same one.

    **Returns:**
    - `dict`: The marker.
    """
    from harnice.utils import appearance as appearance_utils

    if not isinstance(into, str) or not into.strip():
        raise ValueError(f"combine needs the name of the combined trace; got {into!r}")
    if appearance is not None:
        parsed = appearance_utils.parse(appearance) if isinstance(appearance, dict) else None
        if not (parsed or {}).get("base_color"):
            raise ValueError(f"combine: appearance must be a dict with a base_color; got {appearance!r}")
    # A tree's other values are dicts of dicts, so a str here marks the marker.
    return {"combined_into": into, "appearance": appearance}


def _setback_levels(name, setbacks):
    """``setbacks`` checked: ``{level: points}``, levels from 1."""
    if setbacks is None:
        return {}
    if not isinstance(setbacks, dict):
        raise TypeError(
            f"Trace overlay {name!r}: setbacks must be a dict of level to distance in points, "
            f"for example {{1: 20, 2: 10}}; got {setbacks!r}"
        )
    out = {}
    for level, distance in setbacks.items():
        if isinstance(level, bool) or not isinstance(level, int):
            raise TypeError(f"Trace overlay {name!r}: setback level must be a whole number; got {level!r}")
        if level < 1:
            raise ValueError(f"Trace overlay {name!r}: setback level starts at 1; got {level!r}")
        if isinstance(distance, bool) or not isinstance(distance, (int, float)):
            raise TypeError(f"Trace overlay {name!r}: setback for level {level} must be a distance in points; got {distance!r}")
        if not math.isfinite(distance) or distance < 0:
            raise ValueError(f"Trace overlay {name!r}: setback distance must be 0 or more; got {distance!r}")
        out[level] = float(distance)
    return out


def draw(
    name: str,
    tree: dict,
    formats: dict | None = None,
    junctions: bool = False,
    line_width: float | None = None,
    lane_width: float | None = None,
    font_size: float | None = None,
    min_label_length: float | None = None,
    min_turn_radius: float | None = None,
    print_scale: float = 1,
    setbacks: dict | None = None,
):
    """
    Use this when a system build should draw a trace overlay.

    ``tree`` says what is drawn on each segment and what is drawn inside what::

        {segment id: {instance name: {instance drawn inside it: {...}}}}

    On each segment, the traces listed straight under it sit side by side, and
    the traces listed under a trace are packed side by side inside its lane. On
    each segment a trace is drawn wide enough to hold what it carries there, and
    it tapers where that changes from one segment to the next. At a connector,
    a trace and its label start just past the label of the trace it is drawn
    inside, closer together where the segment is too short. A trace is
    drawn over exactly the segments it is listed on, and may sit under a
    different trace (or none) on each. Listed over its whole route, it is drawn
    as it would be on its own: a harness with its junction dots, a
    harness-channel with its passthrough crossings, a channel as its
    harness-channels. Listed over part of it, it is drawn over those segments
    only, split at every branch. An instance whose value is ``combine(...)`` is
    not drawn on that segment; the combined trace is drawn in its place. Where
    two or more of the instances it stands for end at one connector, or one that
    carries on through the device to its other connector, each is drawn on its
    own there, with its own label, up to where it joins the combined trace
    (harnesses, which have no end names, are not).

    When nothing is drawn inside anything, a harness whose design exists and that
    has a ``bom_line_number`` gets that number in a circle on its refdes labels.
    Call ``instances.assign_bom_line_numbers()`` first. A harness with no segment
    as long as ``min_label_length`` then gets one refdes label, where it has the
    most room.

    ``setbacks`` end traces back from the device connectors they end at, along
    the trace, one distance for each level of hierarchy. Every end of a level
    is set back that far from its connector, so traces of one level end on one
    line::

        setbacks={1: 20, 2: 30}   # traces listed straight under a segment end
                                  # 20 pt back from the connector; those inside
                                  # them 30 pt back

    A level not listed ends at the connector. The distance is measured along the trace through its
    turns; an end that would land partway round a turn goes to the nearer end
    of the turn. The two ends of a trace give up at most 90% of it between them.
    A passthrough crossing runs to where its traces now start. A breakout grows
    to hold its set-back labels where the segment has room.

    At a device connector, each trace ends flat on the connector point, with
    connector art on each side of that mating line: the device's and the
    harness's. This holds for every overlay, the ``skinny-`` ones too. The
    device's signals list sets the art for harness, channel and circuit traces
    (see ``signals_list.COLUMNS``): ``round`` (a half-round back),
    ``trapezoidal`` (a back with chamfered corners), ``square`` (a plain
    rectangle), ``input``, ``output`` or
    ``none`` (nothing drawn, not even the end label), and a fill for the
    device's art. Left blank, the device and harness sides are ``trapezoidal`` and
    ``round`` for a harness, ``input`` and ``none`` for a channel, and
    ``none`` and ``round`` for a circuit, and the fill is the trace's color.

    Where a trace ends is its mating line. The harness's art runs back over
    the trace from it, with the end label inside; the device's art runs on
    toward the device from it, with what the device calls that end: its
    connector for a harness, its channel for a channel, its contact for a
    circuit. The two meet on a line square to the wire, and each text starts
    against that line and runs away from it.
    ``input`` and ``output`` say which way the signal goes: on the device, a
    block arrow into the device or out of it, its head crossing the mating
    line for an output; on the harness, a tag pointed away from the device
    (input) or a chevron pointed into it, crossing the mating line, with a
    notched back (output). The side whose point crosses the line is drawn on
    top. A style of ``none`` draws nothing there, not even the text. The art is as wide as its
    trace, but never narrower than its text, and as long as its text; its
    round, chamfered or pointed back keeps its shape at any width. Every trace
    draws its own art at its own end; traces drawn inside others end at the
    same line unless their level is set back further, and are drawn on top. A
    labelled end that is not at a device connector has a square label over the
    trace.

    The overlay paints, bottom to top: traces by level, highest in the
    hierarchy first so the levels below are drawn over them; passthrough
    crossings; junction dots; midpoint labels, highest level first; end art,
    highest level first. It is shown over the block diagram's devices only,
    with no wires, buses, mating connectors or harness labels.

    Writes ``trace_overlays/{name}.svg``, stamped with the block diagram it was
    drawn on so the console can tell when it is out of date. Each
    trace group carries ``data-harnice-sources``: the instance names it stands
    for. When nothing is drawn inside anything, traces at the same formatting
    share lanes and traces at different formatting may sit on top of each other.
    When something is, every segment's lanes are laid out as one tree and every
    trace turns on the same circles (the largest ``min_turn_radius``).

    **Args:**
    - `name` (str): Overlay name: letters, digits, ``_``, ``.`` and ``-``. Names
      starting ``skinny-`` are kept for ``skinny-channels``, ``skinny-circuits`` and ``skinny-harnesses``.
    - `tree` (dict): ``{segment id: {instance name: {...}}}``. Instances must be
      harnesses, harness-channels, circuits or channels. The inner value is what
      is drawn inside the instance, or ``combine(...)``.
    - `formats` (dict): Formatting by item type, ``{item type: {"line_width": ...}}``,
      with the same keys as the arguments below. ``"junction"`` sets the
      junction traces. What a type leaves out comes from the arguments below.
    - `junctions` (bool): Also draw the channel-level multi-channel junctions,
      as ``skinny_channels`` does, side by side with the top-level traces.
    - `line_width` (float): Trace thickness, points. Default ``DEFAULTS["line_width"]``.
    - `lane_width` (float): Distance between neighbouring lanes, center to center, points.
    - `font_size` (float): Label size, points.
    - `min_label_length` (float): Shortest span that gets a midpoint label, points.
    - `min_turn_radius` (float): Smallest circle a trace turns on at a node, points.
    - `print_scale` (float): Scale of the sheet the overlay is printed on. Sizes
      are divided by it so they print at the size given.
    - `setbacks` (dict): ``{level: points}`` back from the connector. Level 1
      is the traces listed straight under a segment, 2 those inside them, and so on.

    **Returns:**
    - `dict`: ``{"svg": path}``.

    **Raises:**
    - `ValueError`: For a bad name, an overlay already drawn this build, an
      unknown segment or instance, an item type that cannot be drawn, an
      instance listed twice on one segment, traces drawn inside each other, or
      a setback level below 1 or distance that is negative.
    - `TypeError`: For setbacks that are not a dict of whole-number levels to
      distances.
    """
    from harnice.gui import app_log
    from harnice.utils import svg_utils, system_utils

    started = time.perf_counter()
    if not isinstance(name, str) or not _NAME_PATTERN.match(name):
        raise ValueError(
            f"Trace overlay name {name!r} must be letters, digits, '_', '.' and '-'."
        )
    if name.startswith("skinny-") and name not in SKINNY_NAMES:
        raise ValueError(
            f"Trace overlay names starting 'skinny-' are kept for {', '.join(SKINNY_NAMES)}; got {name!r}."
        )
    if isinstance(print_scale, bool) or not isinstance(print_scale, (int, float)):
        raise TypeError(f"print_scale must be a number; got {print_scale!r}")
    if not math.isfinite(print_scale) or print_scale <= 0:
        raise ValueError(f"print_scale must be greater than 0; got {print_scale!r}")
    svg_path = path(name)
    if os.path.exists(svg_path):
        raise ValueError(f"Trace overlay {name!r} was already drawn in this build.")

    root_format = dict(DEFAULTS)
    root_format.update(
        _format(line_width, lane_width, font_size, min_label_length, min_turn_radius)
    )
    if formats is None:
        formats = {}
    if not isinstance(formats, dict):
        raise TypeError(f"formats must be a dict of item type to formatting; got {formats!r}")
    format_of_type = {}
    for item_type, given in formats.items():
        if item_type not in ROUTABLE_ITEM_TYPES + ("junction",):
            raise ValueError(
                f"Trace overlay {name!r}: formats has {item_type!r}; "
                f"use one of {', '.join(ROUTABLE_ITEM_TYPES + ('junction',))}."
            )
        if not isinstance(given, dict):
            raise TypeError(f"formats[{item_type!r}] must be a dict; got {given!r}")
        unknown = sorted(key for key in given if key not in DEFAULTS)
        if unknown:
            raise TypeError(f"formats[{item_type!r}] has unknown keys {unknown}.")
        format_of_type[item_type] = dict(root_format)
        format_of_type[item_type].update(_format(**given))

    def format_of(item_type):
        return format_of_type.get(item_type, root_format)

    graph, rows, routes = _network()
    row_of = {row.get("instance_name"): row for row in rows}
    # listed: instance -> the segments it is listed on.
    # parent_on: (segment, instance) -> the instance it is drawn inside, or None.
    if not isinstance(tree, dict):
        raise TypeError(f"Trace overlay {name!r}: tree must be a dict of segment id to traces; got {tree!r}")
    listed = {}
    parent_on = {}
    # combined: trace -> {"members", "appearance"}. Each also gets a row, so it is
    # listed, formatted and laid out like an instance of its members' type.
    combined = {}
    file_order = {instance: i for i, instance in enumerate(row_of)}
    combined_on = []
    # members_on: (segment, combined trace) -> the instances it stands for there.
    # member_of: (segment, instance) -> the combined instance it was listed inside.
    members_on = {}
    member_of = {}

    def add_combined(segment, member, marker, parent):
        into, given = marker["combined_into"], marker["appearance"]
        trace = into if parent is None else f"{parent}:{into}"
        item_type = row_of[member].get("item_type")
        if into in file_order or trace in file_order:
            raise ValueError(f"Trace overlay {name!r}: combined trace {into!r} is also an instance name.")
        if trace not in combined:
            combined[trace] = {"members": [], "appearance": None}
            row_of[trace] = {"instance_name": trace, "item_type": item_type, "print_name": into}
        if item_type != row_of[trace]["item_type"]:
            raise ValueError(
                f"Trace overlay {name!r}: combined trace {into!r} mixes item types "
                f"{row_of[trace]['item_type']!r} and {item_type!r}."
            )
        if given is not None:
            if combined[trace]["appearance"] not in (None, given):
                raise ValueError(f"Trace overlay {name!r}: combined trace {into!r} is given two appearances.")
            combined[trace]["appearance"] = given
        if member not in combined[trace]["members"]:
            combined[trace]["members"].append(member)
        members_on.setdefault((segment, trace), []).append(member)
        if (segment, trace) not in parent_on:
            parent_on[(segment, trace)] = parent
            listed.setdefault(trace, []).append(segment)
        return trace

    def walk(segment, children, parent):
        if not isinstance(children, dict):
            raise TypeError(
                f"Trace overlay {name!r}: what is drawn inside {parent or segment!r} must be a dict; got {children!r}"
            )
        for child, grandchildren in children.items():
            row = row_of.get(child)
            if row is None:
                raise ValueError(f"Trace overlay {name!r}: no instance named {child!r}.")
            if row.get("item_type") not in ROUTABLE_ITEM_TYPES:
                raise ValueError(
                    f"Trace overlay {name!r}: cannot draw {child!r} (item type {row.get('item_type')!r}). "
                    f"Drawable item types are {', '.join(ROUTABLE_ITEM_TYPES)}."
                )
            if (segment, child) in parent_on or (segment, child) in combined_on:
                raise ValueError(f"Trace overlay {name!r}: {child!r} is listed twice on segment {segment!r}.")
            if isinstance(grandchildren, dict) and isinstance(grandchildren.get("combined_into"), str):
                combined_on.append((segment, child))
                trace = add_combined(segment, child, grandchildren, parent)
                inside = {k: v for k, v in grandchildren.items() if k not in ("combined_into", "appearance")}
                walk(segment, inside, trace)
                for grandchild in inside:
                    member_of[(segment, grandchild)] = child
                continue
            parent_on[(segment, child)] = parent
            listed.setdefault(child, []).append(segment)
            walk(segment, grandchildren, child)

    for segment, children in tree.items():
        if segment not in graph["segments"]:
            raise ValueError(f"Trace overlay {name!r}: no segment {segment!r} on the block diagram.")
        walk(segment, children, None)
    for trace in combined:
        combined[trace]["members"].sort(key=file_order.get)
        # Combined traces come after every instance.
        file_order[trace] = len(file_order)

    # Level: how deep a trace is drawn, so parents paint before what they carry.
    parents_of = {}
    for (segment, child), parent in parent_on.items():
        if parent is not None and parent not in parents_of.setdefault(child, []):
            parents_of[child].append(parent)
    level = {}

    def level_of(instance, inside=()):
        if instance not in level:
            if instance in inside:
                raise ValueError(f"Trace overlay {name!r}: {instance!r} is drawn inside itself.")
            level[instance] = max(
                (level_of(parent, inside + (instance,)) + 1 for parent in parents_of.get(instance, [])),
                default=0,
            )
        return level[instance]

    for instance in listed:
        level_of(instance)

    # Device connector nodes: where a trace end can be set back.
    connector_nodes = sorted(node for node in graph["nodes"] if not node.startswith("wirejunction-"))
    setback_of_level = _setback_levels(name, setbacks)

    def end_rows(member):
        """``[(drawn row, "from" or "to", "a" or "b", node)]`` for an instance's ends."""
        row = row_of[member]
        if row.get("item_type") == "harness":
            return []
        out = []
        for drawn_row in _harness_channels_of(row, rows) if row.get("item_type") == "channel" else [row]:
            for side, end in (("from", "a"), ("to", "b")):
                node = (
                    f"{drawn_row.get(f'this_harness_{side}_device_refdes')}."
                    f"{drawn_row.get(f'this_harness_{side}_device_connector_name')}"
                )
                out.append((drawn_row, side, end, node))
        return out

    # (channel group, device, channel) -> the connectors harness-channels end on.
    # Two of them are the faces of a passthrough.
    faces = {}
    for row in rows:
        if row.get("item_type") == "harness-channel" and row.get("channel_group"):
            for side in ("from", "to"):
                key = (
                    row["channel_group"],
                    row.get(f"this_harness_{side}_device_refdes"),
                    row.get(f"this_harness_{side}_device_channel_id"),
                )
                connector = row.get(f"this_harness_{side}_device_connector_name")
                if connector not in faces.setdefault(key, []):
                    faces[key].append(connector)

    def passes_through(drawn_row, side):
        key = (
            drawn_row.get("channel_group"),
            drawn_row.get(f"this_harness_{side}_device_refdes"),
            drawn_row.get(f"this_harness_{side}_device_channel_id"),
        )
        return drawn_row.get("item_type") == "harness-channel" and len(faces.get(key, [])) == 2

    # Breakouts: where two or more instances of a combined trace end at a
    # connector, or one that carries on through the device, the last stretch of the segment becomes a segment of its own
    # on which each has its own trace.
    # breakouts: (segment, connector node) -> {"segment", "node", "traces"}, the
    # ids of the last stretch and of the node it starts at, and
    # {combined trace: [(member, drawn row, side, end)]}.
    breakouts = {}
    for (segment, trace), members in members_on.items():
        for node in (graph["segments"][segment]["node_at_end_a"], graph["segments"][segment]["node_at_end_b"]):
            ending = []
            for member in sorted(members, key=file_order.get):
                for drawn_row, side, end, end_node in end_rows(member):
                    if end_node == node:
                        ending.append((member, drawn_row, side, end))
            if len(ending) >= 2 or any(passes_through(row, side) for _member, row, side, _end in ending):
                breakouts.setdefault(
                    (segment, node),
                    {"segment": f"{segment}@{node}", "node": f"breakout-{segment}@{node}", "traces": {}},
                )["traces"][trace] = ending
    # on: every segment a trace is drawn on, the breakouts' included.
    on = {instance: list(segs) for instance, segs in listed.items()}
    # broken_out: [(name, member, drawn row, side, end, connector node, breakout, combined trace)]
    broken_out = []
    if breakouts:
        graph = copy.deepcopy(graph)
    for (segment, node), breakout in breakouts.items():
        seg = graph["segments"][segment]
        near, far = ("a", "b") if seg["node_at_end_a"] == node else ("b", "a")
        graph["segments"][breakout["segment"]] = {**seg, f"node_at_end_{far}": breakout["node"]}
        seg[f"node_at_end_{near}"] = breakout["node"]
        # Moved to where the labels end once the lanes are laid out.
        here, there = graph["nodes"][node], graph["nodes"][seg[f"node_at_end_{far}"]]
        graph["nodes"][breakout["node"]] = {k: (here[k] + there[k]) / 2 for k in ("x", "y")}
        name_of = {}
        for trace, ending in breakout["traces"].items():
            for member, drawn_row, side, end in ending:
                broken = f"{trace}-{drawn_row.get('instance_name')}-{side}"
                name_of[(trace, member)] = broken
                row_of[broken] = {"instance_name": broken, "item_type": row_of[trace]["item_type"]}
                parent_on[(breakout["segment"], broken)] = parent_on[(segment, trace)]
                level[broken] = level[trace]
                broken_out.append((broken, member, drawn_row, side, end, node, breakout, trace))
        for instance, segs in listed.items():
            if segment not in segs:
                continue
            parent = parent_on[(segment, instance)]
            if instance in breakout["traces"]:
                ended = [member for member, _row, _side, _end in breakout["traces"][instance]]
                if all(member in ended for member in members_on[(segment, instance)]):
                    continue
            parent = name_of.get((parent, member_of.get((segment, instance))), parent)
            on[instance].append(breakout["segment"])
            parent_on[(breakout["segment"], instance)] = parent

    def spans_of(covered, ends):
        """Covered segments, split at every branch and end: ``[(from, to, segment ids)]``."""
        segs = graph["segments"]
        incident = {}
        for seg_id, seg in segs.items():
            if seg_id in covered:
                incident.setdefault(seg["node_at_end_a"], []).append(seg_id)
                incident.setdefault(seg["node_at_end_b"], []).append(seg_id)
        stops = [node for node in incident if len(incident[node]) != 2 or node in ends]
        used = []
        walks = []

        def walk_from(start, first_seg):
            nodes, span = [start], [first_seg]
            used.append(first_seg)
            seg = segs[first_seg]
            node = seg["node_at_end_b"] if seg["node_at_end_a"] == start else seg["node_at_end_a"]
            nodes.append(node)
            while node not in stops:
                onward = [s for s in incident[node] if s not in used]
                if not onward:
                    break
                used.append(onward[0])
                span.append(onward[0])
                seg = segs[onward[0]]
                node = seg["node_at_end_b"] if seg["node_at_end_a"] == node else seg["node_at_end_a"]
                nodes.append(node)
            walks.append((nodes, span))

        for stop in stops:
            for seg_id in incident[stop]:
                if seg_id not in used:
                    walk_from(stop, seg_id)
        # Loops with no branch or end on them.
        for seg_id in segs:
            if seg_id in covered and seg_id not in used:
                stops.append(segs[seg_id]["node_at_end_a"])
                walk_from(segs[seg_id]["node_at_end_a"], seg_id)
        spans = []
        for nodes, span in walks:
            if nodes[0] != nodes[-1]:
                spans.append((nodes[0], nodes[-1], span))
            elif len(span) >= 2:
                # A span that returns to its start would draw as a loopback; split it.
                k = len(span) // 2
                spans.append((nodes[0], nodes[k], span[:k]))
                spans.append((nodes[k], nodes[-1], span[k:]))
        return spans

    nested = bool(breakouts) or any(parent is not None for parent in parent_on.values())
    bom_circles = {}
    if any(row_of[instance].get("item_type") == "harness" for instance in listed):
        bom_circles = system_utils._harness_bom_circles()

    def build_passes():
        """``(passes, sources by trace label, instance by trace label)``.

        A pass is one call to the drawing: one kind, level and formatting.
        """
        passes = {}
        traces = {}
        instance_of = {}
        # (segment, instance) -> the label of its span there.
        label_on = {}
        labelled_apart = [(trace, member, node) for _b, member, _r, _s, _e, node, _o, trace in broken_out]

        def pass_of(kind, fmt, depth):
            key = (kind, depth, tuple(sorted(fmt.items())))
            if key not in passes:
                passes[key] = {
                    "kind": kind, "format": fmt, "depth": depth,
                    "rows": [], "harnesses": [], "junctions": False,
                }
            return passes[key]

        def unique(label):
            out = label
            n = 2
            while out in traces:
                out = f"{label}-{n}"
                n += 1
            return out

        # Instances-file order, so the drawing does not depend on the tree's order.
        for instance in sorted(listed, key=file_order.get):
            segs = listed[instance]
            row = row_of[instance]
            item_type = row.get("item_type")
            fmt = format_of(item_type)
            whole = sorted(segs) == sorted(routes.get(instance) or [])
            if item_type == "harness" and whole:
                pass_of("harnesses", fmt, level[instance])["harnesses"].append(instance)
                continue
            if item_type in ("harness-channel", "circuit", "channel") and whole:
                # A channel is drawn as its harness-channels.
                for drawn_row in _harness_channels_of(row, rows) if item_type == "channel" else [row]:
                    label = unique(drawn_row.get("instance_name"))
                    traces[label] = [drawn_row.get("instance_name")]
                    if item_type == "channel":
                        traces[label].append(instance)
                    instance_of[label] = instance
                    pass_of("rows", fmt, level[instance])["rows"].append(dict(drawn_row, instance_name=label))
                continue
            sources = []
            # End node -> the names the instances have at that end, on the
            # harness and on the device.
            ends = {}
            device_ends = {}
            # End node -> how the first instance ending there is drawn there.
            style_ends = {}
            # Given to combine(), else the color the first instance has on its own.
            appearance = combined[instance]["appearance"] if instance in combined else None
            for member in combined[instance]["members"] if instance in combined else [instance]:
                sources.append(member)
                drawn_rows = [row_of[member]]
                if item_type == "channel":
                    drawn_rows = _harness_channels_of(row_of[member], rows)
                    sources += [r.get("instance_name") for r in drawn_rows]
                for drawn_row in drawn_rows:
                    if appearance is None:
                        appearance = svg_utils._resolved_trace_appearance(drawn_row, {})
                for drawn_row, side, end, node in end_rows(member):
                    if (instance, member, node) in labelled_apart:
                        continue
                    end_name = drawn_row.get(f"print_name_at_end_{end}")
                    names = ends.setdefault(node, [])
                    if end_name and end_name not in names:
                        names.append(end_name)
                    device_name = svg_utils._device_side_name(drawn_row, side)
                    names = device_ends.setdefault(node, [])
                    if device_name and device_name not in names:
                        names.append(device_name)
                    if node not in style_ends:
                        style_ends[node] = system_utils._trace_end_styles(
                            drawn_row.get(f"this_harness_{side}_device_refdes"),
                            drawn_row.get(f"this_harness_{side}_device_connector_name"),
                            "circuit" if drawn_row.get("item_type") == "circuit" else "channel",
                            channel_id=drawn_row.get(f"this_harness_{side}_device_channel_id") or "",
                            cavity=drawn_row.get(f"device_side_{side}_cavity") or "",
                        )
            if not (appearance or {}).get("base_color"):
                appearance = {"base_color": system_utils.DEFAULT_HARNESS_COLOR}
            # The segments the combined instances go between at a branch.
            joins = None
            if instance in combined:
                joins = [
                    (seg1, seg2) for seg1 in segs for seg2 in segs
                    if seg1 < seg2 and any(m in members_on[(seg2, instance)] for m in members_on[(seg1, instance)])
                ]
            for i, (start, goal, span) in enumerate(spans_of(set(on[instance]), ends)):
                label = unique(f"{instance}-span-{i}")
                for seg in span:
                    label_on[(seg, instance)] = label
                traces[label] = sources
                instance_of[label] = instance
                # A harness's device side is named from its connector.
                device_names = {}
                if item_type != "harness":
                    device_names = {
                        "device_name_at_end_a": ", ".join(device_ends.get(start, [])),
                        "device_name_at_end_b": ", ".join(device_ends.get(goal, [])),
                    }
                    for end_key, node in (("a", start), ("b", goal)):
                        if node in style_ends:
                            device_names[f"trace_end_styles_at_end_{end_key}"] = style_ends[node]
                pass_of("rows", fmt, level[instance])["rows"].append(
                    {
                        **device_names,
                        "instance_name": label,
                        "item_type": "trace",
                        # Picks the connector styles its ends are drawn with.
                        "end_style_type": item_type,
                        "from_node_id": start,
                        "to_node_id": goal,
                        "route_segment_ids": set(span),
                        "print_name": row.get("print_name") or instance,
                        "bom_circle": None if nested else bom_circles.get(instance),
                        "label_once": instance if item_type == "harness" and not nested else None,
                        "print_name_at_end_a": ", ".join(ends.get(start, [])),
                        "print_name_at_end_b": ", ".join(ends.get(goal, [])),
                        # Joins the spans at each branch.
                        "multi_ch_junction_id": instance,
                        "joins": joins,
                        "appearance": appearance,
                    }
                )
        for broken, member, drawn_row, side, end, node, breakout, trace in broken_out:
            label = unique(broken)
            traces[label] = [member]
            if drawn_row.get("instance_name") != member:
                traces[label].append(drawn_row.get("instance_name"))
            instance_of[label] = broken
            segment = breakout["segment"].removesuffix(f"@{node}")
            other_side, other_end = ("to", "b") if side == "from" else ("from", "a")
            row = dict(drawn_row)
            row.update(
                {
                    "instance_name": label,
                    "multi_ch_junction_id": "",
                    f"{side}_node_id": node,
                    f"{other_side}_node_id": breakout["node"],
                    "route_segment_ids": {breakout["segment"]},
                    "print_name": "",
                    f"print_name_at_end_{other_end}": "",
                    # The other end is not drawn here.
                    f"this_harness_{other_side}_device_refdes": "",
                    "merges_into": {
                        "node": breakout["node"],
                        "segment": segment,
                        "trace": label_on[(segment, trace)],
                    },
                }
            )
            if combined[trace]["appearance"] is not None:
                row["appearance"] = combined[trace]["appearance"]
            pass_of("rows", format_of(row_of[trace]["item_type"]), level[trace])["rows"].append(row)
        if junctions:
            pass_of("rows", format_of("junction"), 0)["junctions"] = True
        return passes, traces, instance_of

    def run_pass(drawn, drawing):
        drawing = dict(drawing, graph=graph, end_setbacks=pass_setbacks)
        try:
            if drawn["kind"] == "harnesses":
                return system_utils.block_diagram_harness_overlay_markup(
                    [],
                    harnesses_only=True,
                    harness_refdes=drawn["harnesses"],
                    drawing=drawing,
                )
            if drawn["rows"] or drawn["junctions"]:
                return system_utils.block_diagram_harness_overlay_markup(
                    drawn["rows"],
                    include_multi_ch_junction_overlays=drawn["junctions"],
                    drawing=drawing,
                )
        except ValueError as exc:
            # A system with no harness wires drawn yet has nothing to trace.
            if "No harness wire segments" not in str(exc):
                raise
        return ""

    def nested_lanes(passes, instance_of):
        """``(lane_layout, turn radius)``."""
        all_instances, all_paths, owner = [], {}, {}
        between_parent = {}
        for drawn in passes.values():
            out = {}
            run_pass(drawn, _drawing(drawn["format"], print_scale, {"paths_out": out}))
            for inst in out.get("instances") or []:
                all_instances.append(inst)
                label = inst.get("instance_name")
                if drawn["kind"] == "harnesses":
                    owner[label] = inst.get("harness")
                else:
                    # Junction traces belong to no instance: top level.
                    owner[label] = instance_of.get(label)
                    if owner[label] is None and inst.get("item_type") == "circuit":
                        # The drawing adds the circuit traces between a junction's
                        # branches. They go where the circuits they join go.
                        for row in drawn["rows"]:
                            if (
                                row.get("multi_ch_junction_id") == inst.get("multi_ch_junction_id")
                                and row.get("signal_of_channel_type") == inst.get("signal_of_channel_type")
                            ):
                                owner[label] = instance_of[row["instance_name"]]
                                between_parent[label] = parent_on[(listed[owner[label]][0], owner[label])]
                                break
            all_paths.update(out.get("paths") or {})
        def lane_ends(label):
            """``[("start" or "end", segment, lane label, node)]``; a loopback has a lane for each."""
            out = []
            for end, lane_name, i in (("start", f"{label}#loop-out", 0), ("end", f"{label}#loop-back", -1)):
                if lane_name not in all_paths:
                    lane_name = label
                segs = all_paths[lane_name]["path_segments"]
                if segs:
                    forward = all_paths[lane_name]["path_directions"][i] == "a_to_b"
                    node_end = "node_at_end_a" if forward == (end == "start") else "node_at_end_b"
                    out.append((end, segs[i], lane_name, graph["segments"][segs[i]][node_end]))
            return out

        def match_other_faces(order):
            """Reorder broken-out lanes, and the two lanes of a loopback, to line up with a device's other face."""
            # (channel group, device, channel) -> [(segment, lane label, node)], one for each face.
            lanes_of = {}
            # (segment, label of the combined trace or the loopback) ->
            # [(lane label, node, key into lanes_of)], lanes that may change places.
            fans = {}
            for inst in all_instances:
                if inst.get("item_type") != "harness-channel":
                    continue
                for end, seg, lane_name, node in lane_ends(inst["instance_name"]):
                    side = "from" if end == "start" else "to"
                    key = (
                        inst.get("channel_group"),
                        inst.get(f"this_harness_{side}_device_refdes"),
                        inst.get(f"this_harness_{side}_device_channel_id"),
                    )
                    if not all(key):
                        continue
                    lanes_of.setdefault(key, []).append((seg, lane_name, node))
                    if inst.get("merges_into"):
                        fans.setdefault((seg, inst["merges_into"]["trace"]), []).append((lane_name, node, key))
                    elif lane_name != inst["instance_name"]:
                        fans.setdefault((seg, inst["instance_name"]), []).append((lane_name, node, key))

            def rightward(seg, node):
                """1 when lane order grows to the right of travel into ``node``, else -1."""
                return 1 if graph["segments"][seg]["node_at_end_b"] == node else -1

            # Where both faces are broken out, the first keeps its order and the
            # second follows it.
            waiting = [(seg, lane_name) for (seg, _trace), lanes in fans.items() for lane_name, _node, _key in lanes]
            for (seg, _trace), lanes in fans.items():
                wanted = {}
                for lane_name, node, key in lanes:
                    for other_seg, other_lane, other_node in lanes_of[key]:
                        if other_node != node and (other_seg, other_lane) not in waiting:
                            # Right of travel into one face is left of travel into the other.
                            across = -order[other_seg][other_lane] * rightward(other_seg, other_node)
                            wanted[lane_name] = across * rightward(seg, node)
                places = sorted(order[seg][lane_name] for lane_name in wanted)
                for lane_name, place in zip(sorted(wanted, key=wanted.get), places):
                    order[seg][lane_name] = place
                for lane_name, _node, _key in lanes:
                    waiting.remove((seg, lane_name))

        order = svg_utils._layout_segment_lanes(graph, all_instances, all_paths, 1.0)
        if broken_out:
            # A breakout keeps the order of its segment, with the instances in
            # the combined trace's place, in the order they would have uncombined.
            out = {}
            member_rows = {drawn_row.get("instance_name"): dict(drawn_row) for _b, _m, drawn_row, *_ in broken_out}
            run_pass(
                {"kind": "rows", "rows": list(member_rows.values()), "junctions": False},
                _drawing(root_format, print_scale, {"paths_out": out}),
            )
            apart = svg_utils._layout_segment_lanes(graph, out["instances"], out["paths"], 1.0)
            for (segment, _node), breakout in breakouts.items():
                order[breakout["segment"]].update(
                    {
                        label: position for label, position in order[segment].items()
                        if label in order[breakout["segment"]]
                    }
                )
            for drawn in passes.values():
                for row in drawn["rows"]:
                    if row.get("merges_into"):
                        merges = row["merges_into"]
                        stretch = next(iter(row["route_segment_ids"]))
                        own = next(b for b in broken_out if b[0] == instance_of[row["instance_name"]])
                        position = apart[stretch].get(own[2].get("instance_name"), 0.0)
                        # Within half a lane of the combined trace's place.
                        order[stretch][row["instance_name"]] = (
                            order[merges["segment"]][merges["trace"]] + math.atan(position) / math.pi
                        )
        match_other_faces(order)

        def owner_of(label):
            return owner.get(label.split("#", 1)[0])

        on_seg = {}
        for label, trace_path in all_paths.items():
            for seg in trace_path.get("path_segments") or []:
                on_seg.setdefault(seg, []).append(label)
        # holder_on[seg][label]: the trace label it is drawn inside there, or None.
        holder_on = {}
        for seg, labels in on_seg.items():
            ranked = sorted(labels, key=lambda label: (order[seg][label], label))
            first = {}
            for label in ranked:
                first.setdefault(owner_of(label), label)
                # Each leg of a loopback goes inside the same leg of its parent.
                first.setdefault((owner_of(label), label.partition("#")[2]), label)
            holder_on[seg] = {}
            for label in ranked:
                parent = between_parent.get(label, parent_on.get((seg, owner_of(label))))
                holder_on[seg][label] = None
                if parent is not None:
                    holder_on[seg][label] = first.get((parent, label.partition("#")[2]), first.get(parent))
        carried = {}
        for seg, holders in holder_on.items():
            for label, holder in holders.items():
                if holder is not None:
                    carried.setdefault((seg, holder), []).append(label)

        unit = POINT / print_scale
        junction_lane = format_of("junction")["lane_width"] * unit
        # Each trace is as wide on a segment as what it carries there.
        line, lane = {}, {}

        def lane_of(seg, label):
            instance = owner_of(label)
            if instance is None:
                return junction_lane
            if (seg, label) not in lane:
                fmt = format_of(row_of[instance].get("item_type"))
                needed = sum(lane_of(seg, child) for child in carried.get((seg, label), []))
                gap = max(fmt["lane_width"] - fmt["line_width"], 0.0) * unit
                line[(seg, label)] = max(fmt["line_width"] * unit, needed)
                lane[(seg, label)] = max(fmt["lane_width"] * unit, line[(seg, label)] + gap)
            return lane[(seg, label)]

        offsets, widest, widths = {}, {}, {}
        for seg, holders in holder_on.items():
            ranked = sorted(holders, key=lambda label: (order[seg][label], label))
            placed = {}

            def place(members, center):
                cursor = center - sum(lane_of(seg, m) for m in members) / 2
                for m in members:
                    placed[m] = cursor + lane_of(seg, m) / 2
                    cursor += lane_of(seg, m)
                    place([c for c in ranked if holders[c] == m], placed[m])

            place([label for label in ranked if holders[label] is None], 0.0)
            offsets[seg] = placed
            widest[seg] = max((abs(o) for o in placed.values()), default=0.0)
            widths[seg] = {
                label: line[(seg, label)] for label in ranked if (seg, label) in carried
            }
        for drawn in passes.values():
            for row in drawn["rows"]:
                merges = row.get("merges_into")
                if merges and merges["trace"] in widths[merges["segment"]]:
                    # As wide as the combined trace where it joins it.
                    widths[merges["segment"]][row["instance_name"]] = widths[merges["segment"]][merges["trace"]]

        # How far each end's labels run back over its trace from where it ends:
        # (segment, lane label, node) -> length. At a device connector the
        # harness's art holds the label: half the art's height clear by the
        # mating line, the text, and half that height of shaped back; the art
        # is as tall as its trace is wide, never less than its text.
        label_length = {}
        for inst in all_instances:
            label = inst.get("instance_name")
            instance = owner_of(label)
            fmt = format_of("junction" if instance is None else row_of[instance].get("item_type"))
            for end, seg, lane_name, node in lane_ends(label):
                text = inst.get("print_name_at_end_a" if end == "start" else "print_name_at_end_b")
                font = fmt["font_size"] * unit
                length = svg_utils._label_width(text, font) if text else 0.0
                if text and (graph["nodes"].get(node) or {}).get("connector_name"):
                    trace_width = line.get((seg, lane_name), fmt["line_width"] * unit)
                    length += max(trace_width, font * 1.64)
                label_length[(seg, lane_name, node)] = length

        # (segment, lane label, node) -> how far that end is set back from its connector.
        instance_by_label = {inst.get("instance_name"): inst for inst in all_instances}
        set_back = {}
        for seg, lane_name, node in label_length:
            inst = instance_by_label.get(lane_name.split("#", 1)[0]) or {}
            set_back[(seg, lane_name, node)] = (inst.get("end_setbacks") or {}).get(node, 0.0)

        # Each breakout is as long as its labels, plus the stretch the lanes
        # come together over, and leaves some of the segment.
        for (segment, node), breakout in breakouts.items():
            stretch = breakout["segment"]
            half_length = 0.75 * widest[stretch]
            reach = half_length
            for (seg, lane_name, node_id), length in label_length.items():
                if seg == stretch:
                    reach = max(reach, set_back[(seg, lane_name, node_id)] + length)
            seg = graph["segments"][segment]
            far_node = seg["node_at_end_b" if seg["node_at_end_a"] == breakout["node"] else "node_at_end_a"]
            most = 0.75
            for other in breakouts:
                if other[0] == segment and other[1] != node:
                    far_node = other[1]
                    most = 0.4
            here, there = graph["nodes"][node], graph["nodes"][far_node]
            length = math.hypot(there["x"] - here["x"], there["y"] - here["y"])
            part = min((reach + half_length) / length, most)
            graph["nodes"][breakout["node"]] = {
                "x": here["x"] + (there["x"] - here["x"]) * part,
                "y": here["y"] + (there["y"] - here["y"]) * part,
                "half_length": min(half_length, length * part / 3, length * (1 - part) / 3),
            }

        fmts = [format_of(row_of[instance].get("item_type")) for instance in listed]
        if junctions:
            fmts.append(format_of("junction"))
        turn = max(fmt["min_turn_radius"] for fmt in fmts) * unit
        layout = {"offsets": offsets, "widest": widest, "widths": widths}
        return layout, turn

    passes, traces, instance_of = build_passes()

    def setbacks_at(depth, nodes):
        """``{node: distance}`` for the ends of a level ``depth`` trace at these nodes."""
        distance = setback_of_level.get(depth, 0.0) * POINT / print_scale
        return {node: distance for node in nodes} if distance > 0 else {}

    # Harness traces and junction traces are made by the drawing; the rest
    # carry their own.
    pass_setbacks = {"harness": {}, "junction": {}}
    if setback_of_level:
        for drawn in passes.values():
            for refdes in drawn["harnesses"]:
                pass_setbacks["harness"][refdes] = setbacks_at(level[refdes] + 1, connector_nodes)
            if drawn["junctions"]:
                pass_setbacks["junction"] = setbacks_at(1, connector_nodes)
            for row in drawn["rows"]:
                ends = []
                for side in ("from", "to"):
                    node = row.get(f"{side}_node_id") or (
                        f"{row.get(f'this_harness_{side}_device_refdes')}."
                        f"{row.get(f'this_harness_{side}_device_connector_name')}"
                    )
                    if node in graph["nodes"] and not node.startswith(("wirejunction-", "breakout-")):
                        ends.append(node)
                found = setbacks_at(level[instance_of[row["instance_name"]]] + 1, ends)
                if found:
                    row["end_setbacks"] = found

    extra = {}
    if nested:
        lane_layout, turn = nested_lanes(passes, instance_of)
        extra = {"lane_layout": lane_layout, "min_turn_radius": turn}

    # Paint order, bottom to top: traces by level, highest in the hierarchy
    # first so the levels below are drawn over them; every passthrough
    # crossing; every junction dot; midpoint labels, highest level first; end
    # art, highest level first. (The block diagram under it shows only its
    # devices.)
    chunks = []
    stacked = {"crossings": [], "dots": [], "mid_labels": [], "end_labels": []}
    for drawn in sorted(passes.values(), key=lambda drawn: drawn["depth"]):
        extra["layers"] = {key: [] for key in stacked}
        markup = run_pass(drawn, _drawing(drawn["format"], print_scale, extra))
        for key in stacked:
            stacked[key] += extra["layers"][key]
        if drawn["kind"] == "harnesses":
            # Harness traces are named harness-{n}:{refdes} by the drawing.
            for label, refdes in re.findall(
                r'data-harnice-trace-label="(harness-\d+:([^"]*))"', markup
            ):
                traces[html.unescape(label)] = [html.unescape(refdes)]
        if markup.strip():
            chunks.append(markup.strip("\n"))
    for key in ("crossings", "dots", "mid_labels", "end_labels"):
        chunks += stacked[key]

    # A passthrough crossing, passthrough-{refdes}.{channel}:{channel group},
    # stands for the harness-channels and channel of its channel group.
    channel_group_members = {}
    for row in rows:
        if row.get("item_type") in ("harness-channel", "channel") and row.get("channel_group"):
            channel_group_members.setdefault(row["channel_group"], []).append(row.get("instance_name"))

    def add_sources(match):
        label = html.unescape(match.group(1))
        sources = traces.get(label)
        if not sources and label.startswith("passthrough-") and ":" in label:
            sources = channel_group_members.get(label.split(":", 1)[1])
        if not sources:
            return match.group(0)
        joined = svg_utils._svg_xml_attr_escape(" ".join(sources))
        return f'{match.group(0)} data-harnice-sources="{joined}"'

    markup = re.sub(r'data-harnice-trace-label="([^"]*)"', add_sources, "\n".join(chunks))

    os.makedirs(fileio.dirpath(_FOLDER), exist_ok=True)
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(
            '<svg xmlns="http://www.w3.org/2000/svg" '
            f'data-harnice-trace-overlay="{svg_utils._svg_xml_attr_escape(name)}" '
            f'{_HASH_ATTRIBUTE}="{_diagram_hash()}">\n'
            f"{_CONTENTS_OPEN}\n{markup}\n</g>\n</svg>\n"
        )
    app_log.build_line(
        "trace_overlay", name, (("ms", (time.perf_counter() - started) * 1000),)
    )
    return {"svg": svg_path}


def _draw_skinny(name, tree, junctions, style):
    if style is None:
        style = {}
    if not isinstance(style, dict):
        raise TypeError(f"style must be a dict; got {style!r}")
    unknown = sorted(key for key in style if key not in SKINNY_STYLE)
    if unknown:
        raise TypeError(f"style has unknown keys {unknown}; use {', '.join(SKINNY_STYLE)}.")
    return draw(name, tree, junctions=junctions, **{**SKINNY_STYLE, **style})


def skinny_channels(style: dict | None = None):
    """
    Use this when a system build should draw every channel in thin traces.

    Draws the ``skinny-channels`` overlay: every harness-channel and the multi-channel junctions.

    **Args:**
    - `style` (dict): ``line_width``, ``lane_width``, ``font_size``,
      ``min_label_length`` and ``min_turn_radius``, in points, as in ``draw``.
      A key left out comes from ``SKINNY_STYLE``.

    **Returns:**
    - `dict`: ``{"svg": path}``.
    """
    return _draw_skinny("skinny-channels", channels_tree(), True, style)


def skinny_circuits(style: dict | None = None):
    """
    Use this when a system build should draw every circuit in thin traces.

    Draws the ``skinny-circuits`` overlay: every circuit.

    **Args:**
    - `style` (dict): ``line_width``, ``lane_width``, ``font_size``,
      ``min_label_length`` and ``min_turn_radius``, in points, as in ``draw``.
      A key left out comes from ``SKINNY_STYLE``.

    **Returns:**
    - `dict`: ``{"svg": path}``.
    """
    return _draw_skinny("skinny-circuits", circuits_tree(), False, style)


def skinny_harnesses(style: dict | None = None):
    """
    Use this when a system build should draw every harness in thin traces.

    Draws the ``skinny-harnesses`` overlay: every harness.

    **Args:**
    - `style` (dict): ``line_width``, ``lane_width``, ``font_size``,
      ``min_label_length`` and ``min_turn_radius``, in points, as in ``draw``.
      A key left out comes from ``SKINNY_STYLE``.

    **Returns:**
    - `dict`: ``{"svg": path}``.
    """
    return _draw_skinny("skinny-harnesses", harnesses_tree(), False, style)
