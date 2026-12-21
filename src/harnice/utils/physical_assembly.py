"""System physical assembly.

Each device that still has ``instance_data/device/{refdes}/body.step`` is one
solid in the system's ``assembly.step``. A device whose instance folder is
gone is not a solid, and the STEP file is rewritten so it cannot keep that
model. A fasten that names a missing device, or a node that is
gone, stays in ``physical.json``. It is not solved. The pose of each device
the fasten names is kept. When that refdes and node are both back,
the next sync solves the fasten and the moving device takes that pose.
Poses and fasten mates live in ``physical.json``, which is the file the
console edits.

A placed subsystem is one rigid solid too: the ``assembly.step`` of the
revision imported under ``instance_data/system/{refdes}/lib``. Its nodes are
every node of that system, named as that system names them (``MIC1.J1``, or
``N1`` for a node drawn in Route mode), and its routed segments come with it.
It is posed, fastened, and grounded the way a device is. Its insides are
arranged only in its own project.

A pose is inches and ZYX Euler degrees, the same frame as a device node
connector and a harness 3D node: ``R = Rx(alpha) · Ry(beta) · Rz(gamma)``.

A fasten mate locks all six degrees of freedom of device ``b``. Its node
is placed on device ``a``'s with no offset: the two node
frames coincide, origin and orientation. ``flip`` is still a full lock. It
turns that target 180° about the connector's Z axis, so the two X axes
point opposite ways and the parts sit face to face. A device node's +X
points out of its device face. There is no residual
translation or rotation, and no degree of freedom is left free. An offset
along a mate, or a mate that unlocks a degree of freedom, is not part of
this model.

The pose stored for ``b`` is the result of that lock, not an input to it.
Solving the mate replaces whatever placement was saved for the moving
device. A device can be the moving side of only one mate. Mates are solved
dependency-first: a device is moved only after the device it fastens to has
been placed, so a chain follows the root.

``fixed`` names devices whose pose is grounded. A grounded device is never
the moving side of a mate, and its placement is left as stored.
"""

import json
from pathlib import Path
import os
import re

from harnice.utils.bundle_network_utils import (
    _euler_zyx_from_matrix,
    _matmul3,
    _rotate3,
    _zyx_rotation_matrix,
)

INCH_TO_MM = 25.4
NEW_DEVICE_GAP_IN = 24.0
_POSE_KEYS = ("x", "y", "z", "alpha", "beta", "gamma")
_ANGLE_KEYS = ("alpha", "beta", "gamma")


def _safe_refdes(name):
    if not isinstance(name, str) or not name.strip() or name.strip() != name:
        return False
    if name in (".", "..") or "/" in name or "\\" in name or "\0" in name:
        return False
    return True


def _round_pose(pose):
    return {key: round(float(pose[key]), 6) for key in _POSE_KEYS}


def _identity_pose():
    return {key: 0.0 for key in _POSE_KEYS}


def normalize_assembly(data):
    """Return placements and fasten mates, or raise ValueError."""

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

    def _pose(value):
        if not isinstance(value, dict):
            raise ValueError("a placement must be an object")
        pose = {}
        for key in _POSE_KEYS:
            raw = value.get(key, 0)
            pose[key] = _number(key, 0 if raw in (None, "") else raw)
        return pose

    def _endpoint(value, label):
        if not isinstance(value, dict):
            raise ValueError(f"{label} must be an object")
        device = str(value.get("device") or "").strip()
        mate = str(value.get("mate") or "").strip()
        if not device or not mate:
            raise ValueError(f"{label} needs a device and a node")
        if not _safe_refdes(device):
            raise ValueError(f"{label} device is not a refdes")
        return {"device": device, "mate": mate}

    def _fixed_names(raw):
        if raw is None:
            return []
        if not isinstance(raw, list):
            raise ValueError("fixed must be a list")
        names = []
        seen = set()
        for item in raw:
            if not isinstance(item, str):
                raise ValueError("fixed needs a device refdes")
            name = item.strip()
            if name != item or not _safe_refdes(name):
                raise ValueError("fixed needs a device refdes")
            if name in seen:
                continue
            seen.add(name)
            names.append(name)
        return names

    if not isinstance(data, dict):
        raise ValueError("physical assembly must be a JSON object")
    raw_placements = data.get("placements")
    if raw_placements is None:
        raw_placements = {}
    if not isinstance(raw_placements, dict):
        raise ValueError("placements must be an object")
    placements = {}
    for refdes, pose in raw_placements.items():
        name = str(refdes).strip()
        if not _safe_refdes(name):
            raise ValueError("a placement needs a device refdes")
        placements[name] = _pose(pose)

    raw_mates = data.get("mates")
    if raw_mates is None:
        raw_mates = []
    if not isinstance(raw_mates, list):
        raise ValueError("mates must be a list")
    mates = []
    for mate in raw_mates:
        if not isinstance(mate, dict):
            raise ValueError("each mate must be an object")
        flip = mate.get("flip", False)
        if not isinstance(flip, bool):
            raise ValueError("flip must be true or false")
        a = _endpoint(mate.get("a"), "mate a")
        b = _endpoint(mate.get("b"), "mate b")
        if a["device"] == b["device"] and a["mate"] == b["mate"]:
            raise ValueError("a mate cannot fasten a connector to itself")
        if a["device"] == b["device"]:
            raise ValueError("a mate has to join two devices")
        mates.append({"a": a, "b": b, "flip": flip})
    return {"placements": placements, "mates": mates, "fixed": _fixed_names(data.get("fixed"))}


def _snap_to_nodes(segments, nodes):
    """Put each segment end exactly on the node it already touches.

    Both are rounded to 0.001, not always the same way, and a harness build
    only joins a segment to a node at the same point.
    """
    for segment in segments:
        for key in ("location_at_end_a", "location_at_end_b"):
            for node in nodes:
                if all(
                    abs(a - b) <= 0.002 for a, b in zip(node["location"], segment[key])
                ):
                    segment[key] = list(node["location"])
                    break


def discover(revision=None):
    """Devices and subsystems under ``instance_data`` of one system revision.

    ``revision`` is the revision folder, or the open system when omitted. A
    device's body is ``instance_data/device/{refdes}/body.step``. A
    subsystem's is the ``assembly.step`` in its imported library revision.
    ``kind`` is ``"device"`` or ``"system"``. ``segments`` are a subsystem's
    routed segments, in its own frame. ``bodies`` are the device bodies that
    make up the solid, each with the poses that place it, outermost first.
    """
    from harnice import fileio
    from harnice.utils import physical_body

    def _contained_dir(root, name):
        root_real = os.path.realpath(root)
        path = os.path.realpath(os.path.join(root_real, name))
        if path != root_real and not path.startswith(root_real + os.sep):
            return None
        if not os.path.isdir(path):
            return None
        return path

    def _imported_revision(folder, refdes):
        """``lib/revN`` of an imported subsystem, or ``""``.

        More than one can be left there. The BOM says which one is used.
        """
        found = fileio.list_revision_folders(
            os.path.join(folder, fileio.LIBRARY_USED_DIR)
        )
        if not found:
            return ""
        bom = os.path.join(instance_data, "..", "lists", "bom.tsv")
        if os.path.isfile(bom):
            for row in fileio.read_tsv(bom):
                rev = (row.get("rev") or "").strip()
                if rev.lower().startswith("rev"):
                    rev = rev[3:]
                if row.get("device_refdes") == refdes and rev in found:
                    return found[rev]
        return found[max(found, key=lambda rev: (rev.isdigit(), int(rev) if rev.isdigit() else 0, rev))]

    def _subsystem(refdes, folder):
        source = _imported_revision(folder, refdes)
        step_path = os.path.join(source, "assembly.step") if source else ""
        item = {
            "refdes": refdes,
            "kind": "system",
            "has_body": os.path.isfile(step_path),
            "step_path": "",
            "nodes": [],
            "nodes_error": "",
            "segments": [],
            "bodies": [],
        }
        if not item["has_body"]:
            return item
        item["step_path"] = step_path
        try:
            inside = discover(source)
            placements = locked_placements(
                inside, load_assembly(os.path.join(source, "physical.json"))
            )
            network = _read_network(source)
        except (OSError, ValueError) as exc:
            item["nodes_error"] = str(exc)
            return item
        for part in inside:
            if not part["has_body"] or part["refdes"] not in placements:
                continue
            for body in part["bodies"]:
                item["bodies"].append({
                    "step_path": body["step_path"],
                    "poses": [placements[part["refdes"]]] + body["poses"],
                })
        for node in _placed_nodes(inside, placements) + _own_nodes(network):
            if not node.get("node_id") or not node.get("location"):
                continue
            item["nodes"].append({
                "id": node["node_id"],
                "location": [float(value) for value in node["location"]],
                "alpha": float(node.get("alpha") or 0),
                "beta": float(node.get("beta") or 0),
                "gamma": float(node.get("gamma") or 0),
            })
        for segment in _own_segments(network) + subsystem_segments(inside, placements):
            if (
                segment.get("segment_id")
                and segment.get("location_at_end_a")
                and segment.get("location_at_end_b")
            ):
                item["segments"].append(dict(segment))
        _snap_to_nodes(item["segments"], item["nodes"])
        return item

    if revision is None:
        instance_data = fileio.dirpath("instance_data")
    else:
        instance_data = os.path.join(revision, "instance_data")
    found = []
    for kind in ("device", "system"):
        root = os.path.join(instance_data, kind)
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            if not _safe_refdes(name):
                continue
            if any(item["refdes"] == name for item in found):
                continue
            folder = _contained_dir(root, name)
            if folder is None:
                continue
            if kind == "system":
                found.append(_subsystem(name, folder))
                continue
            step_path = os.path.join(folder, "body.step")
            has_body = os.path.isfile(step_path)
            nodes = []
            nodes_error = ""
            if has_body:
                try:
                    body = physical_body.load_body(os.path.join(folder, "attributes.json"))
                except ValueError as exc:
                    nodes_error = str(exc)
                else:
                    if body is not None:
                        nodes = body["nodes"]
            found.append({
                "refdes": name,
                "kind": "device",
                "has_body": has_body,
                "step_path": step_path if has_body else "",
                "nodes": nodes,
                "nodes_error": nodes_error,
                "segments": [],
                "bodies": [{"step_path": step_path, "poses": []}] if has_body else [],
            })
    return found


def _read_network(revision):
    """``available_network.json`` of a system revision. Missing file is empty."""
    path = os.path.join(revision, "available_network.json")
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, dict) else {}


def _own_nodes(network):
    """Nodes drawn by hand in this system, not the ones that follow a device node."""
    from harnice.utils.bundle_network_utils import _has_mates

    return [
        node for node in network.get("nodes") or []
        if isinstance(node, dict) and not _has_mates(node)
    ]


def _own_segments(network):
    """Segments routed in this system, not the ones that came with a subsystem."""
    return [
        segment for segment in network.get("segments") or []
        if isinstance(segment, dict) and not segment.get("subsystem")
    ]


def subsystem_segments(discovered, placements):
    """Segments of each placed subsystem, in this system's frame.

    Each is named ``{refdes}.{segment_id}`` and carries ``subsystem``, the
    refdes it came with, so the next sync replaces it.
    """
    placed = []
    for device in discovered:
        pose = placements.get(device["refdes"])
        if not device.get("has_body") or not pose:
            continue
        for segment in device.get("segments") or []:
            moved = dict(segment)
            moved["segment_id"] = f"{device['refdes']}.{segment['segment_id']}"
            moved["subsystem"] = device["refdes"]
            for key in ("location_at_end_a", "location_at_end_b"):
                _rotation, origin = frame_of(
                    pose, {"location": segment[key], "alpha": 0, "beta": 0, "gamma": 0}
                )
                moved[key] = [round(float(value), 3) for value in origin]
            # Control points are offsets from end A, so they turn but do not shift.
            rotation = _zyx_rotation_matrix(pose["alpha"], pose["beta"], pose["gamma"])
            moved["spline_control_points"] = [
                [round(float(value), 3) for value in _rotate3(rotation, tuple(point))]
                for point in segment.get("spline_control_points") or []
            ]
            placed.append(moved)
    _snap_to_nodes(placed, device_nodes(discovered, placements))
    return placed


def _node_index(discovered):
    index = {}
    for device in discovered:
        if not device["has_body"] or device.get("nodes_error"):
            continue
        index[device["refdes"]] = {node["id"]: node for node in device["nodes"]}
    return index


def mate_solve_error(mate, discovered):
    """Why this fasten cannot be solved yet, or ``""`` when it can.

    A missing device or node does not delete the fasten. The record
    stays, and this is the flag the console shows until both ends exist again.
    """
    by_name = {device["refdes"]: device for device in discovered}
    index = _node_index(discovered)
    problems = []
    absent = []
    nobody = []
    unread = []
    for side in (mate["a"], mate["b"]):
        device = by_name.get(side["device"])
        if device is None:
            absent.append(side["device"])
        elif not device.get("has_body"):
            nobody.append(side["device"])
        elif device.get("nodes_error"):
            unread.append(side["device"])
    if len(absent) == 1:
        problems.append(f"could not solve, device {absent[0]} not found")
    elif len(absent) > 1:
        problems.append("could not solve, devices " + " and ".join(absent) + " not found")
    for name in nobody:
        problems.append(f"could not solve, device {name} has no body")
    for name in unread:
        problems.append(f"could not solve, nodes of device {name} could not be read")
    for side in (mate["a"], mate["b"]):
        nodes = index.get(side["device"])
        if nodes is None:
            continue
        if side["mate"] not in nodes:
            problems.append(f"node {side['mate']} of device {side['device']} not found")
    return "; ".join(problems)


def _devices_named_by(mates):
    names = []
    for mate in mates:
        for side in (mate["a"], mate["b"]):
            if side["device"] not in names:
                names.append(side["device"])
    return names


def sanitize_mates(mates, discovered, strict=False, fixed=()):
    """Keep fastens that are well formed. ``strict`` raises instead of dropping.

    A fasten whose device or node is missing is kept. It is not a
    reason to drop the record or to reject a save. A cycle, a second fasten
    on the same moving device, a duplicate, or a grounded moving device is
    still dropped, or raised when ``strict`` is set.
    """

    def _closes_cycle(kept, mate):
        def _reaches(graph, start, goal):
            stack = [start]
            seen = set()
            while stack:
                node = stack.pop()
                if node == goal:
                    return True
                if node in seen:
                    continue
                seen.add(node)
                stack.extend(graph.get(node, ()))
            return False

        graph = {}
        for item in kept:
            graph.setdefault(item["b"]["device"], []).append(item["a"]["device"])
        return _reaches(graph, mate["a"]["device"], mate["b"]["device"])

    fixed_names = set(fixed or ())
    kept = []
    seen_b = set()
    seen_pair = set()
    for mate in mates:
        a = mate["a"]
        b = mate["b"]
        pair = (a["device"], a["mate"], b["device"], b["mate"])
        problem = ""
        if b["device"] in fixed_names:
            problem = f"{b['device']} is fixed"
        elif b["device"] in seen_b:
            problem = f"{b['device']} is already held by a mate"
        elif pair in seen_pair:
            problem = "duplicate mate"
        elif _closes_cycle(kept, mate):
            problem = f"mate cycle includes {b['device']}"
        if problem:
            if strict:
                raise ValueError(problem)
            continue
        seen_b.add(b["device"])
        seen_pair.add(pair)
        kept.append(mate)
    return kept


def place_new_devices(placements, refdes_list):
    """Copy ``placements`` and give each missing refdes an open spot on +X."""
    placed = {name: _round_pose(placements[name]) for name in placements}
    for refdes in refdes_list:
        if refdes in placed:
            continue
        pose = _identity_pose()
        if placed:
            pose["x"] = max(item["x"] for item in placed.values()) + NEW_DEVICE_GAP_IN
        placed[refdes] = pose
    return placed


def frame_of(pose, node, flip=False):
    """Device node frame in the system, as ``(rotation, origin)``."""
    device_r = _zyx_rotation_matrix(pose["alpha"], pose["beta"], pose["gamma"])
    node_r = _zyx_rotation_matrix(node["alpha"], node["beta"], node["gamma"])
    rotation = _matmul3(device_r, node_r)
    if flip:
        rotation = _matmul3(rotation, _zyx_rotation_matrix(0.0, 0.0, 180.0))
    offset = _rotate3(device_r, tuple(node["location"]))
    origin = (
        pose["x"] + offset[0],
        pose["y"] + offset[1],
        pose["z"] + offset[2],
    )
    return rotation, origin


def solve_moving_pose(fixed_pose, fixed_node, moving_node, flip=False):
    """Pose of the moving device that puts its node on the fixed one."""
    target_r, target_t = frame_of(fixed_pose, fixed_node, flip=False)
    if flip:
        target_r = _matmul3(target_r, _zyx_rotation_matrix(0.0, 0.0, 180.0))
    moving_r = _zyx_rotation_matrix(
        moving_node["alpha"], moving_node["beta"], moving_node["gamma"]
    )
    device_r = _matmul3(target_r, [[moving_r[row][col] for row in range(3)] for col in range(3)])
    offset = _rotate3(device_r, tuple(moving_node["location"]))
    alpha, beta, gamma = _euler_zyx_from_matrix(device_r)
    return _round_pose({
        "x": target_t[0] - offset[0],
        "y": target_t[1] - offset[1],
        "z": target_t[2] - offset[2],
        "alpha": alpha,
        "beta": beta,
        "gamma": gamma,
    })


def _ordered_mates(mates):
    """Solve a holding device before any device fastened to it."""
    pending = list(mates)
    ordered = []
    while pending:
        rest = []
        for mate in pending:
            holder = mate["a"]["device"]
            if any(item["b"]["device"] == holder for item in pending):
                rest.append(mate)
                continue
            ordered.append(mate)
        if len(rest) == len(pending):
            ordered.extend(rest)
            break
        pending = rest
    return ordered


def apply_mates(placements, mates, discovered):
    """Replace each moving device's pose with the six-degree lock.

    The stored pose of a moving device is discarded. Its node frame
    becomes the holding node's frame, with no offset. ``flip`` turns
    the target 180° about Z and still leaves nothing free. A fasten that
    cannot be solved yet is left alone, and the stored pose stays.
    """
    index = _node_index(discovered)
    result = {name: _round_pose(placements[name]) for name in placements}
    for mate in _ordered_mates(mates):
        if mate_solve_error(mate, discovered):
            continue
        holder = mate["a"]["device"]
        if holder not in result:
            continue
        fixed = index[mate["a"]["device"]][mate["a"]["mate"]]
        moving = index[mate["b"]["device"]][mate["b"]["mate"]]
        result[mate["b"]["device"]] = solve_moving_pose(
            result[holder],
            fixed,
            moving,
            mate["flip"],
        )
    return result


def locked_placements(discovered, model):
    """Placements after every mate has locked the moving device.

    A moving device whose holder is not placed is left out of the solve.
    One further down a chain is solved once its holder has been.
    """
    placements = {
        name: _round_pose(pose) for name, pose in model["placements"].items()
    }
    mates = sanitize_mates(
        model["mates"], discovered, strict=False, fixed=model.get("fixed") or []
    )
    solvable = []
    placed = set(placements)
    for mate in _ordered_mates(mates):
        if mate_solve_error(mate, discovered):
            continue
        if mate["a"]["device"] not in placed:
            continue
        solvable.append(mate)
        placed.add(mate["b"]["device"])
    return apply_mates(placements, solvable, discovered)


def reconcile(discovered, saved, strict_mates=False):
    """Place new bodies, keep fastens that cannot be solved yet, and solve the rest."""

    def _models_close(a, b):
        def _poses_close(a, b):
            for key in _POSE_KEYS:
                delta = a[key] - b[key]
                if key in _ANGLE_KEYS:
                    delta = (delta + 180.0) % 360.0 - 180.0
                if abs(delta) > 1e-4:
                    return False
            return True

        if list(a.get("fixed") or []) != list(b.get("fixed") or []):
            return False
        if list(a["mates"]) != list(b["mates"]):
            return False
        if set(a["placements"]) != set(b["placements"]):
            return False
        for name in a["placements"]:
            if not _poses_close(a["placements"][name], b["placements"][name]):
                return False
        return True

    body_ids = [device["refdes"] for device in discovered if device["has_body"]]
    body_set = set(body_ids)
    fixed_present = [name for name in saved["fixed"] if name in body_set]
    mates = sanitize_mates(
        saved["mates"], discovered, strict=strict_mates, fixed=fixed_present
    )
    named = set(_devices_named_by(mates))
    placements = {
        name: pose
        for name, pose in saved["placements"].items()
        if name in body_set or name in named
    }
    placements = place_new_devices(placements, body_ids)
    fixed = [name for name in saved["fixed"] if name in body_set or name in named]
    solvable = [mate for mate in mates if not mate_solve_error(mate, discovered)]
    placements = apply_mates(placements, solvable, discovered)
    model = {"placements": placements, "mates": mates, "fixed": fixed}
    return model, not _models_close(model, saved)


def load_assembly(path):
    """Read ``physical.json``. Missing file is an empty assembly."""
    if not path or not os.path.isfile(path):
        return {"placements": {}, "mates": [], "fixed": []}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        raise ValueError(f"physical.json could not be read: {exc}") from exc
    return normalize_assembly(data)


def save_assembly(model, path):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(model, handle, indent=4)
        handle.write("\n")
    os.replace(temporary, path)


def _assembly_paths():
    from harnice import fileio

    return fileio.path("physical assembly"), fileio.path("assembly")


def _library_by_refdes():
    """Part identity of each placed device, from the block diagram."""
    from harnice import fileio

    try:
        path = fileio.path("block diagram")
    except Exception:
        return {}
    if not path or not os.path.isfile(path):
        return {}
    from harnice.utils import block_diagram_utils

    try:
        root = block_diagram_utils._parse_block_diagram_svg_file(path).getroot()
    except Exception:
        return {}
    parent_map = block_diagram_utils._svg_build_parent_map(root)
    found = {}
    for el in root.iter():
        if block_diagram_utils._svg_local_tag(el.tag) != "g":
            continue
        parent = parent_map.get(el)
        if parent is None or (parent.get("id") or "") not in block_diagram_utils._SVG_DEVICES_PARENT_GROUP_IDS:
            continue
        refdes = block_diagram_utils._refdes_from_device_group(el)
        if not refdes:
            continue
        found[refdes] = {
            "mpn": (el.get("mpn") or "").strip(),
            "lib_repo": (el.get("lib_repo") or "").strip(),
            "lib_subpath": (el.get("lib_subpath") or "").strip(),
            "rev": (el.get("rev") or "").strip(),
        }
    return found


def system_available_network_path():
    """Absolute ``available_network.json`` for the open system."""
    from harnice import fileio

    return fileio.path("available network")


def _placed_nodes(discovered, placements):
    """One network node per device or subsystem node, at its solved location."""
    placed = []
    for device in discovered:
        if not device.get("has_body") or device.get("nodes_error"):
            continue
        pose = placements.get(device["refdes"])
        if not pose:
            continue
        for node in device.get("nodes") or []:
            if not node.get("id") or not node.get("location"):
                continue
            rotation, origin = frame_of(pose, node)
            alpha, beta, gamma = _euler_zyx_from_matrix(rotation)
            placed.append({
                "node_id": f"{device['refdes']}.{node['id']}",
                "location": [round(float(origin[index]), 3) for index in range(3)],
                "alpha": round(float(alpha), 3),
                "beta": round(float(beta), 3),
                "gamma": round(float(gamma), 3),
                "mate": {"device": device["refdes"], "mate": node["id"]},
            })
    return placed


def device_nodes(discovered, placements):
    """Available-network nodes for device and subsystem nodes at their solved locations.

    Nodes that share a point become one node, ``{nodea+nodeb}``. A fasten
    record is not read here: only the world location of each node is.
    """
    from harnice.utils.bundle_network_utils import _coalesce_coincident_device_nodes

    def near(a, b):
        return all(abs(x - y) <= 0.001 for x, y in zip(a, b))

    return _coalesce_coincident_device_nodes(_placed_nodes(discovered, placements), near)


def _source_folder(source):
    """A system revision folder from a folder path or a ``rev_history.info()`` row."""
    if isinstance(source, dict):
        return source_system_revision_folder(source)
    return source or None


def list_device_nodes(source):
    """
    Use this when a harness build needs one available-network node per device node in its source system's physical model.

    ``source`` is this harness's ``rev_history.info()``, whose ``source_*``
    fields name the system, or that system's revision folder. Every fasten
    mate is solved first,
    the same way the physical model page places devices. Each node is named
    ``<device_refdes>.<node_id>``, sits at that device node's location
    and orientation, and carries a ``mate`` tag.
    Device nodes that share a point become one node, ``{a+b}``.

    Every node of a placed subsystem is included the same way, named
    ``<subsystem_refdes>.<node_id in that system>``, such as ``AMP.MIC1.J1``
    for a device node or ``AMP.N1`` for a node drawn in Route mode.

    **Returns:**
    - ``list``: Node dicts. Empty when there is no source system or it has
      no placed device or subsystem with a body.
    """
    from harnice.lists.available_network import (
        SOURCE_PART,
        tag_source_of_truth,
    )

    revision = _source_folder(source)
    if not revision:
        return []
    revision = os.path.abspath(revision)
    discovered = discover(revision)
    model = load_assembly(os.path.join(revision, "physical.json"))
    placements = locked_placements(discovered, model)
    return tag_source_of_truth(
        device_nodes(discovered, placements), SOURCE_PART
    )


def list_segments(source):
    """
    Use this when a harness build needs the segments routed in its source system.

    ``source`` is this harness's ``rev_history.info()``, whose ``source_*``
    fields name the system, or that system's revision folder. Reads the
    segments drawn on the
    system's physical model page in Route mode (the system's
    ``available_network.json``), in the same frame as
    ``list_device_nodes``.

    Segments routed inside a placed subsystem are included, moved to where
    that subsystem is placed and named ``<subsystem_refdes>.<segment_id>``.
    Those also carry ``subsystem``, the refdes they came with.

    **Returns:**
    - ``list``: Segment dicts, as stored. Empty when there is no source
      system or it has no routed segments.
    """
    revision = _source_folder(source)
    if not revision:
        return []
    revision = os.path.abspath(revision)
    own = _own_segments(_read_network(revision))
    discovered = discover(revision)
    placements = locked_placements(
        discovered, load_assembly(os.path.join(revision, "physical.json"))
    )
    from harnice.lists.available_network import (
        SOURCE_PART,
        tag_source_of_truth,
    )

    return tag_source_of_truth(
        own + subsystem_segments(discovered, placements), SOURCE_PART
    )


def source_system_revision_folder(rev_history_row=None):
    """
    Use this when a harness build needs the folder of the system revision this harness was made from.

    Reads ``source_part_number``, ``source_lib_repo``, ``source_subpath`` and
    ``source_revision`` from ``rev_history_row``, or from this harness's
    ``rev_history.info()`` when it is omitted.

    **Returns:**
    - ``str`` or ``None``: The source revision folder, or ``None`` when the
      harness has no source, the source cannot be found, or the source is
      not a system.
    """
    from harnice.lists import rev_history
    from harnice.utils import library_utils

    row = rev_history_row
    if row is None:
        try:
            row = rev_history.info()
        except Exception:
            return None
    part_number = (row.get("source_part_number") or "").strip()
    repo = (row.get("source_lib_repo") or "").strip()
    if not part_number or not repo:
        return None
    try:
        folder, _rev = library_utils.resolve_source_library_revision_folder(
            {
                "mpn": part_number,
                "lib_repo": repo,
                "lib_subpath": (row.get("source_subpath") or "").strip(),
                "lib_rev_used_here": (row.get("source_revision") or "").strip(),
            }
        )
    except Exception:
        return None
    folder = Path(folder)
    history = folder.parent / f"{folder.parent.name}-revision_history.tsv"
    project_type = ""
    if history.is_file():
        import csv

        with open(history, newline="", encoding="utf-8") as handle:
            for history_row in csv.DictReader(handle, delimiter="\t"):
                project_type = (history_row.get("project_type") or "").strip()
                if project_type:
                    break
    if project_type != "system":
        return None
    return str(folder)


def sync_device_nodes():
    """Write device nodes, and each subsystem's nodes and segments, into the open system's available network.

    A system build calls this. Nodes placed by hand, and segments routed in
    this system, stay.
    """
    from harnice import fileio

    path = system_available_network_path()
    discovered = discover()
    placements = locked_placements(
        discovered, load_assembly(fileio.path("physical assembly"))
    )
    generated = device_nodes(discovered, placements)
    segments = subsystem_segments(discovered, placements)
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as handle:
            network = json.load(handle)
        if not isinstance(network, dict):
            network = {}
    elif not generated and not segments:
        return
    else:
        network = {}
    network["nodes"] = _own_nodes(network) + generated
    network["segments"] = _own_segments(network) + segments
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(network, handle, indent=4)
        handle.write("\n")
    os.replace(temporary, path)


def _decals(step_path):
    """Decals on a body whose linked image file is still present, without the link."""
    from harnice.utils import physical_body

    return [
        {key: value for key, value in item.items() if key != "path"}
        for item in physical_body.read_decals(step_path)
        if physical_body.decal_image_path(step_path, item["id"])
    ]


def _face_images(step_path):
    """Face names on a body whose linked image file is still present."""
    from harnice.utils import physical_body

    return [
        face for face in physical_body.FACE_NAMES
        if physical_body.face_image_path(step_path, face)
    ]


def _public_mate(mate, discovered):
    item = {"a": mate["a"], "b": mate["b"], "flip": mate["flip"]}
    error = mate_solve_error(mate, discovered)
    if error:
        item["error"] = error
    return item


def _public(discovered, model, step_path, step_error=""):
    held = {}
    for mate in model["mates"]:
        if mate_solve_error(mate, discovered):
            continue
        held[mate["b"]["device"]] = {
            "device": mate["a"]["device"],
            "mate": mate["a"]["mate"],
            "flip": mate["flip"],
        }
    fixed = set(model.get("fixed") or [])
    library = _library_by_refdes()
    devices = []
    for device in discovered:
        part = library.get(device["refdes"]) or {}
        item = {
            "refdes": device["refdes"],
            "kind": device["kind"],
            "has_body": device["has_body"],
            "nodes": device["nodes"],
            "segments": device["segments"],
            "nodes_error": device["nodes_error"],
            "fixed": device["refdes"] in fixed,
            "mpn": part.get("mpn") or "",
            "lib_repo": part.get("lib_repo") or "",
            "lib_subpath": part.get("lib_subpath") or "",
            "rev": part.get("rev") or "",
            "images": _face_images(device["step_path"]) if device["has_body"] else [],
            "decals": _decals(device["step_path"]) if device["has_body"] else [],
        }
        if device["has_body"] and device["refdes"] in model["placements"]:
            item["placement"] = model["placements"][device["refdes"]]
            item["held_by"] = held.get(device["refdes"])
        devices.append(item)
    return {
        "devices": devices,
        "mates": [_public_mate(mate, discovered) for mate in model["mates"]],
        "assembly_exists": bool(step_path and os.path.isfile(step_path)),
        "step_error": step_error,
    }


def _write_step(step_path, discovered, placements):
    def write_assembly_step(path, discovered, placements, part_number=None):
        """Write one STEP file. Each device body is transformed into the system frame.

        Translations in ``placements`` are inches. The device STEP files are
        millimetres, so the translation is scaled. Returns the path, or None when
        there is no body to write.
        """
        from harnice.utils import step_utils

        try:
            from harnice import state

            fallback_part = state.partnumber("pn")
        except Exception:
            fallback_part = "assembly"

        bodies = []
        for device in discovered:
            if not device["has_body"]:
                continue
            shape = step_utils.read_step_shape(device["step_path"])
            if shape is None:
                failure = step_utils.ocp_import_error()
                if failure is not None:
                    raise ValueError(step_utils.ocp_unavailable_message(failure))
                raise ValueError(f"could not read {device['refdes']} body")
            pose = placements[device["refdes"]]
            shape = step_utils.transform_shape(
                shape,
                pose["x"] * INCH_TO_MM,
                pose["y"] * INCH_TO_MM,
                pose["z"] * INCH_TO_MM,
                pose["alpha"],
                pose["beta"],
                pose["gamma"],
            )
            bodies.append({"name": device["refdes"], "shape": shape})

        if not bodies:
            if path and os.path.isfile(path):
                os.remove(path)
            return None

        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        temporary = path + ".tmp.step"
        try:
            step_utils.write_assembly_step(
                temporary,
                part_number or fallback_part,
                bodies,
                description="system physical assembly",
            )
            os.replace(temporary, path)
        except Exception:
            if os.path.isfile(temporary):
                os.remove(temporary)
            if os.path.isfile(path):
                os.remove(path)
            raise
        return path

    try:
        write_assembly_step(step_path, discovered, placements)
    except Exception as exc:
        if step_path and os.path.isfile(step_path):
            os.remove(step_path)
        return str(exc)
    return ""


_PRODUCT_NAME = re.compile(r"PRODUCT\s*\(\s*'([^']*)'")


def _step_product_names(step_path):
    """``PRODUCT`` names in an assembly STEP file. Missing file is an empty set."""
    if not step_path or not os.path.isfile(step_path):
        return set()
    with open(step_path, "r", encoding="latin-1", errors="replace") as handle:
        return set(_PRODUCT_NAME.findall(handle.read()))


def _step_is_stale(step_path, discovered, body_ids):
    """True when ``assembly.step`` does not match the instance-data bodies.

    A missing solid, a solid whose instance folder is gone, or a ``body.step``
    newer than the assembly all count. The assembly's own part number may
    appear as an extra ``PRODUCT`` and is not a device.
    """
    body_set = set(body_ids)
    if not step_path or not os.path.isfile(step_path):
        return bool(body_set)
    named = _step_product_names(step_path)
    if not body_set.issubset(named):
        return True
    extras = named - body_set
    if extras:
        try:
            from harnice import state

            part = state.partnumber("pn")
        except Exception:
            part = None
        if any(name != part for name in extras):
            return True
    step_mtime = os.path.getmtime(step_path)
    for device in discovered:
        if not device["has_body"]:
            continue
        try:
            stat = os.stat(device["step_path"])
        except OSError:
            return True
        changed_at = stat.st_mtime
        if device["kind"] == "system":
            # An import keeps the date of the source file, so a switch to an
            # older revision only shows in the time this copy was made.
            changed_at = max(changed_at, stat.st_ctime)
        if changed_at > step_mtime:
            return True
    return False


def sync_assembly():
    """Rewrite ``assembly.step`` when the instance-data bodies no longer match.

    A device is a solid only while ``instance_data/device/{refdes}/body.step``
    exists, and a subsystem only while its imported ``assembly.step`` does. A fasten that names a missing device or node stays in
    ``physical.json``, with the pose of each device it names. The STEP file
    is rewritten when that set, or a body file, no longer matches the file on
    disk, so a deleted instance cannot leave its model behind.
    """
    json_path, step_path = _assembly_paths()
    discovered = discover()
    saved = load_assembly(json_path)
    model, changed = reconcile(discovered, saved, strict_mates=False)
    body_ids = [device["refdes"] for device in discovered if device["has_body"]]
    has_body = bool(body_ids)
    assembly_exists = bool(step_path and os.path.isfile(step_path))
    needs_step = has_body != assembly_exists or _step_is_stale(step_path, discovered, body_ids)
    step_error = ""
    if changed:
        save_assembly(model, json_path)
    if changed or needs_step:
        step_error = _write_step(step_path, discovered, model["placements"])
    return _public(discovered, model, step_path, step_error)


def device_poses():
    """Pose of each device and subsystem that has a body, as ``assembly.step`` places it.

    New bodies get their open spot and fasten mates are solved, the same as
    ``sync_assembly``. Nothing is saved. Returns ``{refdes: pose}``.
    """
    from harnice import fileio

    discovered = discover()
    model, _changed = reconcile(
        discovered, load_assembly(fileio.path("physical assembly"))
    )
    return {
        device["refdes"]: dict(model["placements"][device["refdes"]])
        for device in discovered
        if device["has_body"] and device["refdes"] in model["placements"]
    }


def open_model():
    """Load the assembly, add every device that now has a body, and refresh the STEP file."""
    return sync_assembly()


def save_model(data):
    """Store a console edit, solve fasten mates, and rewrite the assembly STEP."""
    json_path, step_path = _assembly_paths()
    discovered = discover()
    incoming = normalize_assembly(data)
    previous = load_assembly(json_path)
    body_ids = [device["refdes"] for device in discovered if device["has_body"]]
    body_set = set(body_ids)
    unknown = [name for name in incoming["placements"] if name not in body_set]
    if unknown:
        raise ValueError("no body for " + ", ".join(unknown))
    # The console only sends devices that have a body. A fasten can still
    # name one that does not, and that pose has to survive this save.
    named = set(_devices_named_by(incoming["mates"]))
    for name in named:
        if name not in incoming["placements"] and name in previous["placements"]:
            incoming["placements"][name] = previous["placements"][name]
    for name in previous["fixed"]:
        if name in named and name not in body_set and name not in incoming["fixed"]:
            incoming["fixed"].append(name)
    model, _changed = reconcile(discovered, incoming, strict_mates=True)
    save_assembly(model, json_path)
    step_error = _write_step(step_path, discovered, model["placements"])
    return _public(discovered, model, step_path, step_error)


def _body_bounds_inches(step_path):
    """Local bounds and face rectangles of one body, in inches.

    Returns ``(bounds, faces)``. ``bounds`` is ``{"min", "max"}``.
    ``faces`` maps a face name to the frame a picture covers. Both are
    None when the solid cannot be measured.
    """
    from harnice.utils import physical_body, step_utils

    shape = step_utils.read_step_shape(step_path)
    if shape is None:
        return None, None
    try:
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
    except ImportError:
        return None, None
    box = Bnd_Box()
    try:
        BRepBndLib.Add_s(shape, box)
    except Exception:
        return None, None
    if box.IsVoid():
        return None, None
    try:
        xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    except Exception:
        return None, None
    scale = 1.0 / INCH_TO_MM
    bounds = (
        xmin * scale, ymin * scale, zmin * scale,
        xmax * scale, ymax * scale, zmax * scale,
    )
    points = [
        (point[0] * scale, point[1] * scale, point[2] * scale)
        for point in step_utils.shape_vertices(shape)
    ]
    faces = {}
    for face in physical_body.FACE_NAMES:
        frame = physical_body.face_frame(bounds, points, face)
        if frame is not None:
            faces[face] = frame
    return {
        "min": [bounds[0], bounds[1], bounds[2]],
        "max": [bounds[3], bounds[4], bounds[5]],
    }, faces


def subsystem_pictures(device):
    """Pictures on the device bodies inside one subsystem, in the subsystem's frame.

    Returns ``{"images", "decals", "faces"}`` in the same shapes as a device in
    ``context_markers``. Each name starts with the position of its body in
    ``device["bodies"]``, such as ``2/front``. ``picture_path`` reads that name.
    """

    def placed(frame, poses):
        pos, normal, up = (tuple(frame[key]) for key in ("pos", "normal", "up"))
        for pose in reversed(poses):
            rotation = _zyx_rotation_matrix(pose["alpha"], pose["beta"], pose["gamma"])
            turned = _rotate3(rotation, pos)
            pos = (pose["x"] + turned[0], pose["y"] + turned[1], pose["z"] + turned[2])
            normal = _rotate3(rotation, normal)
            up = _rotate3(rotation, up)
        return {**frame, "pos": list(pos), "normal": list(normal), "up": list(up)}

    faces = {}
    decals = []
    for number, body in enumerate(device["bodies"]):
        images = _face_images(body["step_path"])
        if images:
            _, frames = _body_bounds_inches(body["step_path"])
            for face in images:
                if frames and face in frames:
                    faces[f"{number}/{face}"] = placed(frames[face], body["poses"])
        for decal in _decals(body["step_path"]):
            decals.append({**placed(decal, body["poses"]), "id": f"{number}/{decal['id']}"})
    return {"images": list(faces), "decals": decals, "faces": faces}


def picture_path(device, name):
    """Absolute face or decal image for one discovered device or subsystem, or ''."""
    from harnice.utils import physical_body

    step_path = device["step_path"]
    if device["kind"] == "system":
        number, _, name = name.partition("/")
        if not number.isdecimal() or int(number) >= len(device["bodies"]):
            return ""
        step_path = device["bodies"][int(number)]["step_path"]
    if name in physical_body.FACE_NAMES:
        return physical_body.face_image_path(step_path, name) or ""
    return physical_body.decal_image_path(step_path, name) or ""


def context_markers(revision):
    """Face images and device nodes of one system's physical model.

    ``revision`` is that system's revision folder. Placements are inches, with
    every fasten mate solved, so a mated device is shown on its node
    rather than at a stale stored pose. Bounds are the body solid in the
    device frame, in inches, so a harness can draw the pictures and
    nodes on the source physical model context. ``faces`` is the
    rectangle each picture covers, in that same frame. A body that cannot be
    measured still contributes its nodes; ``bounds`` and ``faces`` are
    then None.
    """

    revision = os.path.abspath(revision)
    discovered = discover(revision)
    model = load_assembly(os.path.join(revision, "physical.json"))
    model = dict(model)
    model["placements"] = locked_placements(discovered, model)
    devices = []
    for device in discovered:
        if not device["has_body"]:
            continue
        refdes = device["refdes"]
        placement = model["placements"].get(refdes)
        if not placement:
            continue
        nodes = []
        for node in device.get("nodes") or []:
            location = node.get("location")
            if not isinstance(location, (list, tuple)) or len(location) != 3:
                continue
            nodes.append({
                "id": node["id"],
                "location": [float(item) for item in location],
                "alpha": float(node.get("alpha") or 0),
                "beta": float(node.get("beta") or 0),
                "gamma": float(node.get("gamma") or 0),
            })
        bounds, faces = _body_bounds_inches(device["step_path"])
        item = {
            "refdes": refdes,
            "placement": placement,
            "images": _face_images(device["step_path"]),
            "decals": _decals(device["step_path"]),
            "bounds": bounds,
            "faces": faces,
            "nodes": nodes,
        }
        if device["kind"] == "system":
            item.update(subsystem_pictures(device))
        devices.append(item)
    return {"devices": devices}


def context_face_path(revision, refdes, face):
    """Absolute face or decal image for one device in a system revision, or ''."""
    if not _safe_refdes(refdes):
        return ""
    revision = os.path.abspath(revision)
    for device in discover(revision):
        if device["refdes"] == refdes and device["has_body"]:
            return picture_path(device, face)
    return ""


def placed_device(refdes):
    """One device or subsystem with a body, as ``discover`` returns it, or None."""
    if not _safe_refdes(refdes):
        raise ValueError("invalid device")
    for device in discover():
        if device["refdes"] == refdes and device["has_body"]:
            return device
    return None
