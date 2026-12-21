"""Orthographic line drawing of a system physical assembly.

OpenCascade hidden-line removal projects each device body to its visible
edges and silhouettes. Every face of every body is painted from farthest
to nearest, whether or not it is turned toward the camera or covered: an
#EEEEEE surface, then its photo if it has one. A face turned away is
mirrored by its projection, and the nearer faces paint over it. A face with
a hole in it, such as the open front of a rack frame, gets no surface, so
nothing stretches across the opening. It is drawn only when it has a
picture, and then only the picture, which should leave the opening clear.
A decal, a picture on its own rectangle, has no surface under it and is
never left out for a hole. One seen from behind is turned so it still reads
the right way. Each device gets its name at the body
center, just over its own nearest face. A photo is stretched onto the rectangle of
its face. A rectangular body uses that
side of its bounding box. A face that is not a rectangle, such as a rack
chassis back, uses the rectangle of the solid on that side: the 17 inch
panel between the ears. The PDF export embeds those links; this module
leaves them as paths.

With ``bom_bubbles``, a device's BOM line number is drawn in a circle just
left of its name, in the same layer as the name. Nearer faces paint over both.

``orientation`` is a face name or a viewport rotation. ``(0, 0, 0)`` is the
front view: look along +Y, +X to the right, +Z up. A dict or a 3-number
sequence is ``alpha``, ``beta``, ``gamma`` in degrees,
``R = Rx(α) · Ry(β) · Rz(γ)`` applied to that front camera. Named views
look straight at that face of the bounding box, with the picture upright
the way the viewer shows it.
"""

import math
import os

from harnice.utils import svg_utils
from harnice.utils.bundle_network_utils import _rotate3, _zyx_rotation_matrix

PX_PER_INCH = 96.0
PX_PER_MM = PX_PER_INCH / 25.4
_FACE_NAMES = ("front", "back", "left", "right", "top", "bottom")

# (view direction into the scene, screen right, screen up)
_NAMED_VIEWS = {
    "front": ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "back": ((0.0, -1.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "left": ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "right": ((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "top": ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    "bottom": ((0.0, 0.0, 1.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
}

# Faces closer than this are treated as flush. The smaller face is eased
# toward the camera so a rack rail does not draw through the gear in front of it.
_FLUSH_MM = 0.05
_FLUSH_STEP_MM = 0.05

# Each face is sampled on a _SAMPLES x _SAMPLES grid of rays into its own
# body. A ray that misses, or lands deeper than _HOLE_DEPTH of the body's
# thickness (at least _HOLE_MIN_MM) behind the face, found a hole.
_SAMPLES = 10
_HOLE_DEPTH = 0.25
_HOLE_MIN_MM = 1.0

# Size on the sheet, in px. The bubble matches the one in the BOM table.
_LABEL_FONT = svg_utils.TEXT_SIZE_PX
_BUBBLE_RADIUS = 8.5
_BUBBLE_FONT = svg_utils.TEXT_SIZE_PX
_BUBBLE_GAP = 3.0

# Every surface is filled with this before its photo is drawn.
_SURFACE_FILL = "#EEEEEE"


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _number(label, value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{label} must be a number")
    try:
        got = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a number") from exc
    if got != got or got == float("inf") or got == float("-inf"):
        raise ValueError(f"{label} must be a finite number")
    return got


def _bounds_mm(shape):
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box

    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    if box.IsVoid():
        return None
    return box.Get()


def _require_opencascade():
    from harnice.utils import step_utils

    failure = step_utils.ocp_import_error()
    if failure is not None:
        raise ValueError(step_utils.ocp_unavailable_message(failure))


def _decal_toward(photo, view):
    """A decal turned to face the camera, so it reads the right way from behind too."""
    if _dot(photo["normal"], view) <= 0:
        return photo
    tl, tr, bl = photo["tl"], photo["tr"], photo["bl"]
    return dict(
        photo,
        normal=tuple(-value for value in photo["normal"]),
        tl=tr,
        tr=tl,
        bl=tuple(bl[i] + tr[i] - tl[i] for i in range(3)),
    )


def view_basis(orientation):
    """Return ``(view_direction, screen_right, screen_up)`` unit vectors.

    ``view_direction`` points from the camera into the scene.
    """

    def _unit(vector):
        length = math.sqrt(_dot(vector, vector))
        if length < 1e-12:
            raise ValueError("orientation produced a zero axis")
        return (vector[0] / length, vector[1] / length, vector[2] / length)

    if orientation is None or orientation == "":
        orientation = "front"
    if isinstance(orientation, str):
        key = orientation.strip().lower()
        if key not in _NAMED_VIEWS:
            names = ", ".join(_FACE_NAMES)
            raise ValueError(
                f"orientation must be {names}, or alpha, beta, gamma"
            )
        view, right, up = _NAMED_VIEWS[key]
        return view, right, up
    if isinstance(orientation, dict):
        angles = (
            orientation.get("alpha", 0),
            orientation.get("beta", 0),
            orientation.get("gamma", 0),
        )
    elif isinstance(orientation, (list, tuple)) and len(orientation) == 3:
        angles = tuple(orientation)
    else:
        raise ValueError(
            "orientation must be a face name or alpha, beta, gamma"
        )
    alpha, beta, gamma = (_number("orientation", item) for item in angles)
    rotation = _zyx_rotation_matrix(alpha, beta, gamma)
    right = _unit(_rotate3(rotation, (1.0, 0.0, 0.0)))
    view = _unit(_rotate3(rotation, (0.0, 1.0, 0.0)))
    up = _unit(_rotate3(rotation, (0.0, 0.0, 1.0)))
    return view, right, up


def _face_corners(bounds, face, angle, points=None):
    """Local millimetre corners of one face, picture upright.

    ``points`` are vertices in the same millimetre frame as ``bounds``. With
    none, the rectangle is that side of the bounding box. With vertices, it
    shrinks to the panel that lies on that side.
    """

    def _cross(a, b):
        return (
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        )

    def _rotate_about(vector, axis, degrees):
        theta = math.radians(degrees)
        cosine, sine = math.cos(theta), math.sin(theta)
        crossed = _cross(axis, vector)
        along = _dot(axis, vector)
        return tuple(
            vector[i] * cosine + crossed[i] * sine + axis[i] * along * (1.0 - cosine)
            for i in range(3)
        )

    from harnice.utils import physical_body

    scale = 1.0 / 25.4
    frame = physical_body.face_frame(
        tuple(value * scale for value in bounds),
        [
            (point[0] * scale, point[1] * scale, point[2] * scale)
            for point in (points or ())
        ],
        face,
    )
    if frame is None:
        return None
    center = tuple(value * 25.4 for value in frame["pos"])
    normal = tuple(frame["normal"])
    up = tuple(frame["up"])
    width = frame["w"] * 25.4
    height = frame["h"] * 25.4
    x_axis = _cross(up, normal)
    y_axis = _cross(normal, x_axis)
    if angle:
        x_axis = _rotate_about(x_axis, normal, angle)
        y_axis = _rotate_about(y_axis, normal, angle)

    def at(su, sv):
        return tuple(
            center[i] + su * (width / 2.0) * x_axis[i] + sv * (height / 2.0) * y_axis[i]
            for i in range(3)
        )

    return {
        "normal": normal,
        "width": width,
        "height": height,
        "tl": at(-1.0, 1.0),
        "tr": at(1.0, 1.0),
        "bl": at(-1.0, -1.0),
    }


def render_svg(artifact_id, devices, scale=1, orientation="front", lineweight=1):
    """SVG text for devices that are already posed in the system frame.

    Each device is ``{"refdes", "shape", "photos"}``. ``shape`` is an
    OpenCascade solid in millimetres. Each photo is ``href``, ``normal``,
    ``tl``, ``tr``, ``bl``, and ``width`` / ``height`` in millimetres. When a
    device is made of several bodies, ``body`` and ``shape`` are the number
    and the posed solid of the one the photo is on.
    A device with a non-empty ``bom_line_number`` gets a BOM bubble beside its
    refdes.
    """

    def _xml_text(value):
        return (
            str(value)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    def _xml_attr(value):
        return _xml_text(value).replace('"', "&quot;")

    def _num(value):
        text = f"{float(value):.4f}".rstrip("0").rstrip(".")
        if text in ("", "-0", "-"):
            return "0"
        return text

    def _compound(shapes):
        from OCP.BRep import BRep_Builder
        from OCP.TopoDS import TopoDS_Compound

        compound = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(compound)
        for shape in shapes:
            builder.Add(compound, shape)
        return compound

    def _project(point, right, up):
        return (
            _dot(point, right) * PX_PER_MM,
            -_dot(point, up) * PX_PER_MM,
        )

    def _unify(shape):
        """Merge coplanar faces so a triangle mesh does not draw its diagonals."""
        try:
            from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
        except ImportError:
            return shape
        try:
            tool = ShapeUpgrade_UnifySameDomain(shape, True, True, False)
            tool.Build()
            unified = tool.Shape()
        except Exception:
            return shape
        if unified is None or unified.IsNull():
            return shape
        return unified

    def _edge_polylines(shape, flip_y=False):
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.GCPnts import GCPnts_QuasiUniformDeflection
        from OCP.TopAbs import TopAbs_EDGE
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS

        if shape is None or shape.IsNull():
            return []
        lines = []
        explorer = TopExp_Explorer(shape, TopAbs_EDGE)
        while explorer.More():
            edge = TopoDS.Edge_s(explorer.Current())
            explorer.Next()
            try:
                curve = BRepAdaptor_Curve(edge)
                sampled = GCPnts_QuasiUniformDeflection(curve, 0.15)
            except Exception:
                continue
            if not sampled.IsDone() or sampled.NbPoints() < 2:
                continue
            points = []
            for index in range(1, sampled.NbPoints() + 1):
                point = sampled.Value(index)
                y = -point.Y() if flip_y else point.Y()
                points.append((point.X() * PX_PER_MM, y * PX_PER_MM))
            length = 0.0
            for start, end in zip(points, points[1:]):
                length += math.hypot(end[0] - start[0], end[1] - start[1])
            if length < 0.05:
                continue
            lines.append(points)
        return lines

    def _separate_flush_fronts(shapes, view):
        """Copies for hidden-line removal.

        Flush fronts have no depth order, so both outlines are drawn and a rail
        cuts through the device in front of it. The smaller face is moved a
        fraction of a millimetre toward the camera. The originals are unchanged.
        """

        def _front_depth(shape, view):
            bounds = _bounds_mm(shape)
            if bounds is None:
                return 0.0
            xmin, ymin, zmin, xmax, ymax, zmax = bounds
            depth = None
            for x in (xmin, xmax):
                for y in (ymin, ymax):
                    for z in (zmin, zmax):
                        got = x * view[0] + y * view[1] + z * view[2]
                        depth = got if depth is None else min(depth, got)
            return depth

        def _section_area(shape, view):
            """Bounding-box area of the face turned toward the camera."""
            bounds = _bounds_mm(shape)
            if bounds is None:
                return 0.0
            extents = (
                max(bounds[3] - bounds[0], 0.0),
                max(bounds[4] - bounds[1], 0.0),
                max(bounds[5] - bounds[2], 0.0),
            )
            axis = max(range(3), key=lambda index: abs(view[index]))
            area = 1.0
            for index, extent in enumerate(extents):
                if index != axis:
                    area *= extent
            return area

        def _translate_shape(shape, vector):
            from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
            from OCP.gp import gp_Trsf, gp_Vec

            trsf = gp_Trsf()
            trsf.SetTranslation(gp_Vec(vector[0], vector[1], vector[2]))
            return BRepBuilderAPI_Transform(shape, trsf, True).Shape()

        if len(shapes) < 2:
            return list(shapes)
        depths = [_front_depth(shape, view) for shape in shapes]
        areas = [_section_area(shape, view) for shape in shapes]
        buckets = {}
        for index, depth in enumerate(depths):
            buckets.setdefault(round(depth / _FLUSH_MM), []).append(index)
        ordered = list(shapes)
        for members in buckets.values():
            if len(members) < 2:
                continue
            members.sort(key=lambda index: (areas[index], index))
            for rank, index in enumerate(members):
                steps = len(members) - 1 - rank
                if steps <= 0:
                    continue
                distance = steps * _FLUSH_STEP_MM
                ordered[index] = _translate_shape(
                    shapes[index],
                    (-view[0] * distance, -view[1] * distance, -view[2] * distance),
                )
        return ordered

    def _visible_polylines(shapes, view, right):
        from OCP.HLRAlgo import HLRAlgo_Projector
        from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
        from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

        if not shapes:
            return []
        shapes = _separate_flush_fronts(shapes, view)
        algo = HLRBRep_Algo()
        algo.Add(_compound(shapes))
        # The projector Z axis points toward the camera. ``view`` points the
        # other way, from the camera into the scene.
        axis = gp_Ax2(
            gp_Pnt(0.0, 0.0, 0.0),
            gp_Dir(-view[0], -view[1], -view[2]),
            gp_Dir(*right),
        )
        algo.Projector(HLRAlgo_Projector(axis))
        algo.Update()
        algo.Hide()
        drawn = HLRBRep_HLRToShape(algo)
        lines = []
        for compound in (drawn.VCompound(), drawn.OutLineVCompound()):
            lines.extend(_edge_polylines(compound, flip_y=True))
        return lines

    def _label_point(shape, right, up):
        bounds = _bounds_mm(shape)
        if bounds is None:
            return None
        xmin, ymin, zmin, xmax, ymax, zmax = bounds
        center = ((xmin + xmax) / 2.0, (ymin + ymax) / 2.0, (zmin + zmax) / 2.0)
        return _project(center, right, up)

    def _hole_finder(shape):
        """``has_hole(photo)`` is True when the face is open, like a rack front.

        Rays run into the body along the face's inward normal, against that
        body alone. The face is solid when every ray lands on the body no
        deeper than ``_HOLE_DEPTH`` of the body's thickness behind the face
        plane. A ray that misses or runs deeper went through an opening, and
        no surface or photo is drawn across it. Returns None when OpenCascade
        cannot cast rays; then every face is drawn.
        """
        try:
            from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
            from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
        except ImportError:
            return None
        bounds = _bounds_mm(shape)
        if bounds is None:
            return None
        try:
            intersector = IntCurvesFace_ShapeIntersector()
            intersector.Load(shape, 1e-7)
        except Exception:
            return None
        xmin, ymin, zmin, xmax, ymax, zmax = bounds
        corners = [
            (x, y, z) for x in (xmin, xmax) for y in (ymin, ymax) for z in (zmin, zmax)
        ]
        reach = 1.0e5

        def has_hole(photo):
            normal = photo.get("normal") or (0.0, 0.0, 0.0)
            length = math.sqrt(_dot(normal, normal))
            if length < 1e-12:
                return False
            normal = tuple(value / length for value in normal)
            heights = [_dot(corner, normal) for corner in corners]
            limit = max(_HOLE_DEPTH * (max(heights) - min(heights)), _HOLE_MIN_MM)
            inward = gp_Dir(-normal[0], -normal[1], -normal[2])
            tl, tr, bl = photo["tl"], photo["tr"], photo["bl"]
            for i in range(_SAMPLES):
                for j in range(_SAMPLES):
                    u = (i + 0.5) / _SAMPLES
                    v = (j + 0.5) / _SAMPLES
                    point = tuple(
                        tl[k] + u * (tr[k] - tl[k]) + v * (bl[k] - tl[k])
                        for k in range(3)
                    )
                    origin = gp_Pnt(*(point[k] + normal[k] * reach for k in range(3)))
                    try:
                        intersector.Perform(gp_Lin(origin, inward), 0.0, reach * 2.0)
                        count = intersector.NbPnt()
                        if count < 1:
                            return True
                        nearest = min(
                            intersector.WParameter(index) for index in range(1, count + 1)
                        )
                    except Exception:
                        return False
                    if nearest - reach > limit:
                        return True
            return False

        return has_hole

    def _paint_order(prepared, view, right, up):
        """Surfaces, photos and refdes in the order they are written to the SVG.

        Every face is painted, whichever way it is turned and however much
        of it is covered, from farthest to nearest. A face turned away from
        the camera is painted too, mirrored by its own projection, so the
        nearer faces cover it. Flush faces paint largest first. A face seen
        edge-on is left out. A face with a hole in it is left out unless it
        has a picture; then only the picture is drawn, and the refdes does
        not count it as the body's nearest face. A refdes is painted
        just over the nearest face of its own body, or under everything when
        its body has no face drawn.
        """

        def flat(point):
            return (_dot(point, right), _dot(point, up))

        def front_depth(bounds):
            xmin, ymin, zmin, xmax, ymax, zmax = bounds
            return min(
                x * view[0] + y * view[1] + z * view[2]
                for x in (xmin, xmax)
                for y in (ymin, ymax)
                for z in (zmin, zmax)
            )

        def bucket(depth):
            return -round(depth / _FLUSH_MM)

        nodes = []
        for index, device in enumerate(prepared):
            hole_finders = {}
            nearest = None
            for photo in device["photos"]:
                origin = flat(photo["tl"])
                tr = flat(photo["tr"])
                bl = flat(photo["bl"])
                a = (tr[0] - origin[0], tr[1] - origin[1])
                b = (bl[0] - origin[0], bl[1] - origin[1])
                if abs(a[0] * b[1] - a[1] * b[0]) < 1e-9:
                    continue
                open_face = False
                if not photo.get("decal"):
                    # A subsystem's face is checked against the one body it is on.
                    body = photo.get("body", 0)
                    if body not in hole_finders:
                        hole_finders[body] = _hole_finder(
                            photo.get("shape", device["shape"])
                        ) or (lambda _photo: False)
                    if hole_finders[body](photo):
                        # An open face is drawn only by its picture, which
                        # should leave the opening clear.
                        if not photo.get("href"):
                            continue
                        photo = dict(photo, open=True)
                        open_face = True
                center = tuple((photo["tr"][i] + photo["bl"][i]) / 2.0 for i in range(3))
                depth = _dot(center, view)
                area = float(photo.get("width") or 0.0) * float(photo.get("height") or 0.0)
                key = (bucket(depth), -area, 0, len(nodes))
                nodes.append((key, ("photo", photo)))
                if open_face:
                    continue
                if nearest is None or key[:2] > nearest:
                    nearest = key[:2]
            if not device["refdes"]:
                continue
            if nearest is None:
                # No surface is drawn for this body, such as an open frame,
                # so its name goes under every surface. Such names still
                # paint back to front among themselves.
                bounds = _bounds_mm(device["shape"])
                if bounds is None:
                    continue
                key = (float("-inf"), bucket(front_depth(bounds)), 1, len(nodes))
            else:
                key = (nearest[0], nearest[1], 1, len(nodes))
            nodes.append((key, ("label", index)))
        nodes.sort(key=lambda node: node[0])
        return [item for _key, item in nodes]

    _require_opencascade()
    factor = _number("scale", 1 if scale is None else scale)
    if factor <= 0:
        raise ValueError("scale must be greater than zero")
    weight = _number("lineweight", 1 if lineweight is None else lineweight)
    if weight < 0:
        raise ValueError("lineweight must be zero or greater")
    view, right, up = view_basis(orientation)
    prepared = []
    for device in devices:
        shape = device.get("shape")
        if shape is None:
            continue
        prepared.append({
            "refdes": device.get("refdes") or "",
            "bom_line_number": str(device.get("bom_line_number") or ""),
            "shape": _unify(shape),
            "photos": [
                _decal_toward(photo, view) if photo.get("decal") else photo
                for photo in device.get("photos") or []
            ],
        })
    shapes = [device["shape"] for device in prepared]
    polylines = _visible_polylines(shapes, view, right)
    paint = []
    for kind, item in _paint_order(prepared, view, right, up):
        if kind == "photo":
            paint.append(("photo", item))
            continue
        device = prepared[item]
        label_at = _label_point(device["shape"], right, up)
        if label_at is not None:
            paint.append(("label", (device["refdes"], label_at)))
            if device["bom_line_number"]:
                # 0.7 em is a wide average for capitals and digits in Helvetica.
                half_name = 0.7 * _LABEL_FONT * len(device["refdes"]) / 2.0
                offset = (half_name + _BUBBLE_GAP + _BUBBLE_RADIUS) / factor
                bubble_at = (label_at[0] - offset, label_at[1])
                paint.append((
                    "bubble", (device["refdes"], device["bom_line_number"], bubble_at)
                ))

    points = [point for line in polylines for point in line]
    for kind, item in paint:
        if kind == "label":
            points.append(item[1])
            continue
        if kind == "bubble":
            # Keep the whole circle on the page.
            x, y = item[2]
            reach = (_BUBBLE_RADIUS + 0.5) / factor
            points.append((x - reach, y - reach))
            points.append((x + reach, y + reach))
            continue
        for key in ("tl", "tr", "bl"):
            points.append(_project(item[key], right, up))
    if points:
        min_x = min(point[0] for point in points)
        min_y = min(point[1] for point in points)
    else:
        min_x = min_y = 0.0

    def shift(point):
        return (point[0] - min_x, point[1] - min_y)

    polylines = [[shift(point) for point in line] for line in polylines]
    shifted = []
    for kind, item in paint:
        if kind == "label":
            name, point = item
            shifted.append(("label", name, shift(point)))
            continue
        if kind == "bubble":
            name, number, point = item
            shifted.append(("bubble", name, number, shift(point)))
            continue
        shifted.append((
            "photo",
            item,
            shift(_project(item["tl"], right, up)),
            shift(_project(item["tr"], right, up)),
            shift(_project(item["bl"], right, up)),
        ))

    content_w = 0.0
    content_h = 0.0
    if points:
        content_w = max(point[0] for point in points) - min_x
        content_h = max(point[1] for point in points) - min_y
    page_w = max(content_w * factor, 1.0)
    page_h = max(content_h * factor, 1.0)
    if not points:
        page_w = page_h = 1000.0

    stroke = weight / factor
    font = _LABEL_FONT / factor
    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
        (
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'xmlns:xlink="http://www.w3.org/1999/xlink" '
            'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
            f'version="1.1" width="{_num(page_w)}" height="{_num(page_h)}">'
        ),
        f'  <g id="{_xml_attr(artifact_id)}-contents-start">',
        f'    <g id="{_xml_attr(artifact_id)}-scale_group" transform="scale({_num(factor)})">',
        '      <g id="bodies">',
    ]
    for entry in shifted:
        if entry[0] == "photo":
            _kind, photo, tl, tr, bl = entry
            width = max(float(photo.get("width") or 0.0), 1e-6) * PX_PER_MM
            height = max(float(photo.get("height") or 0.0), 1e-6) * PX_PER_MM
            a = (tr[0] - tl[0]) / width
            b = (tr[1] - tl[1]) / width
            c = (bl[0] - tl[0]) / height
            d = (bl[1] - tl[1]) / height
            corner = (tr[0] + bl[0] - tl[0], tr[1] + bl[1] - tl[1])
            outline = " ".join(
                f"{_num(point[0])} {_num(point[1])}"
                for point in (tl, tr, corner, bl)
            )
            if not photo.get("decal") and not photo.get("open"):
                lines.append(
                    f'        <path d="M {outline} Z" fill="{_SURFACE_FILL}" stroke="none"/>'
                )
            href = photo.get("href") or ""
            if not href:
                continue
            href = _xml_attr(href)
            matrix = " ".join(_num(value) for value in (a, b, c, d, tl[0], tl[1]))
            lines.append(
                f'        <image href="{href}" xlink:href="{href}" '
                f'x="0" y="0" width="{_num(width)}" height="{_num(height)}" '
                f'transform="matrix({matrix})" preserveAspectRatio="none"/>'
            )
            continue
        if entry[0] == "bubble":
            _kind, name, number, point = entry
            lines.append(f'        <g id="{_xml_attr(name)}-bom-bubble">')
            lines.append(
                f'          <circle cx="{_num(point[0])}" cy="{_num(point[1])}" '
                f'r="{_num(_BUBBLE_RADIUS / factor)}" fill="#FFFFFF" stroke="#000000" '
                f'stroke-width="{_num(1.0 / factor)}"/>'
            )
            lines.append(
                f'          <text x="{_num(point[0])}" y="{_num(point[1])}" '
                f'font-size="{_num(_BUBBLE_FONT / factor)}px" '
                f'font-family="Helvetica, Arial, sans-serif" '
                f'fill="#000000" text-anchor="middle" dominant-baseline="middle">'
                f"{_xml_text(number)}</text>"
            )
            lines.append("        </g>")
            continue
        _kind, name, point = entry
        lines.append(
            f'        <text id="{_xml_attr(name)}-label" x="{_num(point[0])}" y="{_num(point[1])}" '
            f'font-size="{_num(font)}px" font-family="Helvetica, Arial, sans-serif" '
            f'fill="#000000" text-anchor="middle" dominant-baseline="middle">'
            f"{_xml_text(name)}</text>"
        )
    lines.append("      </g>")
    lines.append('      <g id="edges">')
    for line in polylines:
        rendered = " ".join(f"{_num(x)},{_num(y)}" for x, y in line)
        lines.append(
            f'        <polyline points="{rendered}" fill="none" stroke="#000000" '
            f'stroke-width="{_num(stroke)}" stroke-linejoin="round" stroke-linecap="round"/>'
        )
    lines.append("      </g>")
    lines.append("    </g>")
    lines.append("  </g>")
    lines.append(f'  <g id="{_xml_attr(artifact_id)}-contents-end"></g>')
    lines.append("</svg>")
    lines.append("")
    return "\n".join(lines)


def render_system_drawing(
    artifact_id,
    scale=1,
    orientation="front",
    hidden_instances=None,
    lineweight=1,
    bom_bubbles=True,
):
    """Master SVG of the open system's physical model.

    ``bom_bubbles=True`` draws each device's ``bom_line_number`` from the
    instances file beside its name. A device without a number gets no bubble.
    When no instance has a number, it prints a warning and draws no bubbles.
    """

    def load_devices(hidden_instances=None):
        """Posed device solids and face photos from the open system's physical model."""
        _require_opencascade()
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
        from OCP.gp import gp_Pnt, gp_Vec

        from harnice import fileio
        from harnice.utils import physical_assembly, physical_body, step_utils

        def _apply_point(trsf, point):

            moved = gp_Pnt(*point)
            moved.Transform(trsf)
            return (moved.X(), moved.Y(), moved.Z())

        if hidden_instances is None:
            hidden = set()
        elif isinstance(hidden_instances, str):
            name = hidden_instances.strip()
            hidden = {name} if name else set()
        elif isinstance(hidden_instances, (list, tuple, set)):
            hidden = {str(item).strip() for item in hidden_instances if str(item).strip()}
        else:
            raise ValueError("hidden_instances must be a list of device names")
        discovered = physical_assembly.discover()
        json_path = fileio.path("physical assembly")
        model = physical_assembly.load_assembly(json_path)
        placements = physical_assembly.locked_placements(discovered, model)
        body_names = [
            device["refdes"] for device in discovered
            if device["has_body"] and device["refdes"] not in hidden
        ]
        placements = physical_assembly.place_new_devices(placements, body_names)
        devices = []
        for device in discovered:
            refdes = device["refdes"]
            if not device["has_body"] or refdes in hidden:
                continue
            shape = step_utils.read_step_shape(device["step_path"])
            if shape is None:
                raise ValueError(f"could not read {refdes} body")
            pose = placements[refdes]
            world = step_utils.transform_shape(
                shape,
                pose["x"] * physical_assembly.INCH_TO_MM,
                pose["y"] * physical_assembly.INCH_TO_MM,
                pose["z"] * physical_assembly.INCH_TO_MM,
                pose["alpha"],
                pose["beta"],
                pose["gamma"],
            )
            photos = []
            # A subsystem is painted from the device bodies inside it, so its
            # faces cover what is behind them and keep their pictures.
            for number, body in enumerate(device["bodies"]):
                step_path = body["step_path"]
                trsf = step_utils.pose_trsf(0, 0, 0)
                for part_pose in [pose] + body["poses"]:
                    trsf = trsf * step_utils.pose_trsf(
                        part_pose["x"] * physical_assembly.INCH_TO_MM,
                        part_pose["y"] * physical_assembly.INCH_TO_MM,
                        part_pose["z"] * physical_assembly.INCH_TO_MM,
                        part_pose["alpha"],
                        part_pose["beta"],
                        part_pose["gamma"],
                    )
                if body["poses"]:
                    shape = step_utils.read_step_shape(step_path)
                    if shape is None:
                        raise ValueError(f"could not read a body of {refdes}: {step_path}")
                    solid = BRepBuilderAPI_Transform(shape, trsf, True).Shape()
                else:
                    solid = world
                bounds = _bounds_mm(shape)
                if bounds is not None:
                    records = physical_body.read_image_records(step_path)
                    vertices = step_utils.shape_vertices(shape)
                    for face in physical_body.FACE_NAMES:
                        record = records.get(face) or {}
                        image = ""
                        if record:
                            image = physical_body.face_image_path(step_path, face)
                        corners = _face_corners(
                            bounds, face, record.get("orientation") or 0.0, vertices
                        )
                        if corners is None:
                            continue
                        href = ""
                        if image:
                            absolute = os.path.realpath(image)
                            try:
                                rev = os.path.realpath(fileio.rev_directory())
                                inside = os.path.commonpath([absolute, rev]) == rev
                            except ValueError:
                                inside = False
                            if inside:
                                href = os.path.relpath(absolute, rev).replace(os.sep, "/")
                            else:
                                href = absolute.replace(os.sep, "/")
                        moved = gp_Vec(*corners["normal"])
                        moved.Transform(trsf)
                        photos.append({
                            "href": href,
                            "body": number,
                            "shape": solid,
                            "normal": (moved.X(), moved.Y(), moved.Z()),
                            "tl": _apply_point(trsf, corners["tl"]),
                            "tr": _apply_point(trsf, corners["tr"]),
                            "bl": _apply_point(trsf, corners["bl"]),
                            "width": corners["width"],
                            "height": corners["height"],
                        })
                    for decal in physical_body.read_decals(step_path):
                        image = physical_body.decal_image_path(step_path, decal["id"])
                        if not image:
                            continue
                        absolute = os.path.realpath(image)
                        try:
                            rev = os.path.realpath(fileio.rev_directory())
                            inside = os.path.commonpath([absolute, rev]) == rev
                        except ValueError:
                            inside = False
                        if inside:
                            href = os.path.relpath(absolute, rev).replace(os.sep, "/")
                        else:
                            href = absolute.replace(os.sep, "/")
                        normal = decal["normal"]
                        up = decal["up"]
                        x_axis = (
                            up[1] * normal[2] - up[2] * normal[1],
                            up[2] * normal[0] - up[0] * normal[2],
                            up[0] * normal[1] - up[1] * normal[0],
                        )
                        width = decal["w"] * 25.4
                        height = decal["h"] * 25.4

                        def decal_corner(su, sv):
                            return _apply_point(trsf, tuple(
                                decal["pos"][i] * 25.4
                                + su * (width / 2.0) * x_axis[i]
                                + sv * (height / 2.0) * up[i]
                                for i in range(3)
                            ))

                        moved = gp_Vec(*normal)
                        moved.Transform(trsf)
                        photos.append({
                            "href": href,
                            "decal": True,
                            "normal": (moved.X(), moved.Y(), moved.Z()),
                            "tl": decal_corner(-1.0, 1.0),
                            "tr": decal_corner(1.0, 1.0),
                            "bl": decal_corner(-1.0, -1.0),
                            "width": width,
                            "height": height,
                        })
            devices.append({"refdes": refdes, "shape": world, "photos": photos})
        return devices

    if not str(artifact_id or "").strip():
        raise ValueError("artifact_id is required")
    if not isinstance(bom_bubbles, bool):
        raise ValueError("bom_bubbles must be True or False")
    line_numbers = {}
    if bom_bubbles:
        from harnice import cli
        from harnice.lists import instances

        for instance in instances.read():
            number = str(instance.get("bom_line_number") or "").strip()
            if not number:
                continue
            if not number.isdigit():
                raise ValueError(
                    f"Instance {instance.get('instance_name')} has bom_line_number "
                    f"'{number}'. Call instances.assign_bom_line_numbers() before "
                    "drawing BOM bubbles."
                )
            line_numbers[instance.get("instance_name")] = number
        if not line_numbers:
            cli.warn(
                f"{artifact_id} has no BOM bubbles because no "
                "instance has a bom_line_number yet. Call "
                "instances.assign_bom_line_numbers() before this drawing, or set "
                "bom_bubbles=False."
            )
    devices = load_devices(hidden_instances)
    for device in devices:
        device["bom_line_number"] = line_numbers.get(device["refdes"], "")
    return render_svg(
        artifact_id,
        devices,
        scale=scale,
        orientation=orientation,
        lineweight=lineweight,
    )
