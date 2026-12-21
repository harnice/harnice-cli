import ast
import os
import csv
import json
import math
import re
import shutil
import xml.etree.ElementTree as ET
from collections import defaultdict
from harnice import build_sandbox, cli, fileio, state
from harnice.lists import circuits_list, instances
from harnice.project_types import device, system
from harnice.utils import block_diagram_utils, library_utils, svg_utils

# ElementTree defaults to ``xmlns:ns0`` + ``<ns0:tag>`` unless the default SVG namespace is
# registered; unprefixed overlay markup must live in the same namespace as the diagram.
ET.register_namespace("", "http://www.w3.org/2000/svg")
ET.register_namespace("schem", "https://example.com/schema/v1")


def mpn_of_device_refdes(refdes):
    """
    Use this when a system build needs the manufacturer part number of a device reference designator.

    Looks up manufacturer part number information for a device reference designator.

    Searches the BOM (Bill of Materials) for a device with the given reference designator
    and returns its manufacturer, part number, and revision.

    **Args:**
    - `refdes` (str): Device reference designator to look up (e.g., `"J1"`, `"X1"`).

    **Returns:**
    - `tuple`: A tuple of `(MFG, MPN, rev)` if found, or `(None, None, None)` if not found.
    """
    for row in fileio.read_tsv("bom"):
        if row.get("device_refdes") == refdes:
            return row.get("MFG"), row.get("MPN"), row.get("rev")
    return None, None, None


def _component_kind(class_attr):
    parts = (class_attr or "").split()
    if "component" not in parts:
        return None
    if "subsystem" in parts or "system" in parts:
        return "subsystem"
    if "device" in parts:
        return "device"
    return None


def apply_staged_instance_renames():
    """Move instance data onto a refdes stored beside the current name.

    The block-diagram editor leaves a device or subsystem group id as the
    current name and stores the replacement in ``data-update-refdes``.
    An empty attribute does not rename. Call this at the start of a system
    build, before library parts are pulled. Each pair renames
    ``instance_data/{device|system}/{current}`` onto that new name, rewrites
    ``{current}-contents-start`` / ``{current}-contents-end`` in the folder's
    editable SVGs and on the diagram, updates ``physical.json`` placements,
    fixed devices, and mate devices, then sets the group id to the new name.
    A name that starts with a digit is kept for the folder and for printed
    text. Its SVG id is that name with a leading colon.
    The attribute is removed once that is done, or when there was no folder
    to move.

    A destination that is still another instance's refdes, or a folder that
    is not itself being renamed, stops that pair. The trees are not merged,
    and the attribute stays for the next build. Harness records and
    segments are left alone. Text in ``build.py`` is not rewritten. A name
    ``physical_assembly`` would reject as a folder is left staged.

    **Returns:**
    - `list[tuple[str, str, str]]`: ``(item_type, from_name, to_name)`` for
      pairs that were applied, in diagram order. Empty when nothing was staged.
    """
    attr_name = "data-update-refdes"
    parked_suffix = ".__harnice_rename__"

    from harnice.utils import physical_assembly

    def name_ok(name):
        if not physical_assembly._safe_refdes(name):
            return False
        if name.endswith(parked_suffix):
            return False
        return True

    def is_real_dir(path):
        if os.path.islink(path):
            return False
        return os.path.isdir(path)

    bd_path = fileio.path("block diagram")
    if not os.path.isfile(bd_path):
        return []
    with open(bd_path, "r", encoding="utf-8") as handle:
        svg_text = handle.read()
    try:
        root = block_diagram_utils._parse_block_diagram_svg_string(svg_text).getroot()
    except ET.ParseError as exc:
        cli.warn(f"staged instance rename skipped: block diagram could not be read ({exc})")
        return []

    parent_map = block_diagram_utils._svg_build_parent_map(root)
    local = block_diagram_utils._svg_local_tag
    live_ids = set()
    pairs = []
    redundant = []
    for el in root.iter():
        if local(el.tag) != "g":
            continue
        parent = parent_map.get(el)
        if parent is None or (parent.get("id") or "") not in block_diagram_utils._SVG_DEVICES_PARENT_GROUP_IDS:
            continue
        kind = _component_kind(el.get("class"))
        if kind not in ("device", "subsystem"):
            continue
        if el.get("data-harnice-gui-temp-place") == "1":
            continue
        svg_id = (el.get("id") or "").strip()
        refdes = block_diagram_utils.refdes_from_svg_id(svg_id)
        if not refdes:
            continue
        item_type = "system" if kind == "subsystem" else "device"
        live_ids.add(refdes)
        raw_update = (el.get(attr_name) or "").strip()
        if not raw_update:
            continue
        update = block_diagram_utils.refdes_from_svg_id(raw_update)
        if update == refdes:
            redundant.append((svg_id, raw_update))
            continue
        pairs.append({
            "item_type": item_type,
            "from": refdes,
            "to": update,
            "svg_id": svg_id,
            "raw_to": raw_update,
        })

    if not pairs and not redundant:
        return []

    from_counts = {}
    to_counts = {}
    for pair in pairs:
        from_counts[pair["from"]] = from_counts.get(pair["from"], 0) + 1
        to_counts[pair["to"]] = to_counts.get(pair["to"], 0) + 1

    candidates = []
    for pair in pairs:
        src = pair["from"]
        dst = pair["to"]
        label = f"{pair['item_type']}/{src} → {dst}"
        if not name_ok(src) or not name_ok(dst):
            cli.warn(f"staged rename {label} skipped: name cannot be a folder")
            continue
        candidates.append(pair)
    moving = {pair["from"] for pair in candidates}
    usable = []
    for pair in candidates:
        src = pair["from"]
        dst = pair["to"]
        label = f"{pair['item_type']}/{src} → {dst}"
        if dst in live_ids and dst not in moving:
            cli.warn(f"staged rename {label} skipped: {dst} is still a refdes")
            continue
        if from_counts[src] > 1 or to_counts[dst] > 1:
            cli.warn(f"staged rename {label} skipped: that name is staged more than once")
            continue
        usable.append(pair)

    instance_root = fileio.dirpath("instance_data")
    by_type = {}
    for pair in usable:
        by_type.setdefault(pair["item_type"], []).append(pair)

    applied = []
    for item_type, type_pairs in by_type.items():
        type_dir = os.path.join(instance_root, item_type)

        def folder(name, type_dir=type_dir):
            return os.path.join(type_dir, name)

        if is_real_dir(type_dir):
            by_dest = {}
            for pair in type_pairs:
                by_dest.setdefault(pair["to"], []).append(pair["from"])
            for pair in type_pairs:
                parked_name = pair["from"] + parked_suffix
                parked_path = folder(parked_name)
                src_path = folder(pair["from"])
                if not is_real_dir(parked_path):
                    continue
                if not is_real_dir(src_path):
                    os.rename(parked_path, src_path)
                    print(
                        "Harnice: restored parked instance data "
                        + item_type + "/" + parked_name
                    )
                    continue
                owner = None
                for claimant in by_dest.get(pair["from"], []):
                    if not is_real_dir(folder(claimant)):
                        owner = claimant
                        break
                if owner is None:
                    cli.warn(
                        "staged rename left parked instance data "
                        + item_type + "/" + parked_name
                    )
                    continue
                os.rename(src_path, folder(owner))
                os.rename(parked_path, src_path)
                print(
                    "Harnice: restored parked instance data "
                    + item_type + "/" + parked_name
                )

        planned = {}
        missing = []
        skipped = set()
        for pair in type_pairs:
            src_path = folder(pair["from"])
            if os.path.islink(src_path):
                cli.warn(
                    f"staged rename {item_type}/{pair['from']} → {pair['to']} "
                    "skipped: instance folder is a link"
                )
                skipped.add(pair["from"])
                continue
            if is_real_dir(src_path):
                planned[pair["from"]] = pair["to"]
            else:
                missing.append(pair)

        changed = True
        while changed:
            changed = False
            for src in list(planned):
                dst = planned[src]
                if is_real_dir(folder(dst)) and dst not in planned:
                    cli.warn(
                        f"staged rename {item_type}/{src} → {dst} skipped: "
                        f"{item_type}/{dst} already exists"
                    )
                    del planned[src]
                    skipped.add(src)
                    changed = True

        done = set()

        def rename_folder(src, dst):
            os.rename(folder(src), folder(dst))
            done.add(src)
            print(f"Harnice: renamed instance data {item_type}/{src} to {item_type}/{dst}")

        guard = 0
        while planned:
            guard += 1
            if guard > len(type_pairs) + 2:
                for src, dst in list(planned.items()):
                    cli.warn(
                        f"staged rename {item_type}/{src} → {dst} skipped: "
                        "folders could not be rearranged"
                    )
                    skipped.add(src)
                planned.clear()
                break
            ready = [
                src for src, dst in planned.items()
                if not os.path.lexists(folder(dst))
            ]
            if ready:
                for src in sorted(ready):
                    rename_folder(src, planned.pop(src))
                continue
            start = sorted(planned)[0]
            cycle = []
            seen = set()
            cursor = start
            while cursor in planned and cursor not in seen:
                seen.add(cursor)
                cycle.append(cursor)
                cursor = planned[cursor]
            if cursor != start or len(cycle) < 2:
                for src, dst in list(planned.items()):
                    cli.warn(
                        f"staged rename {item_type}/{src} → {dst} skipped: "
                        "folders could not be rearranged"
                    )
                    skipped.add(src)
                planned.clear()
                break
            parked_name = cycle[0] + parked_suffix
            if os.path.lexists(folder(parked_name)):
                for src in cycle:
                    dst = planned[src]
                    cli.warn(
                        f"staged rename {item_type}/{src} → {dst} skipped: "
                        f"{item_type}/{parked_name} already exists"
                    )
                    skipped.add(src)
                    del planned[src]
                continue
            parked_src = cycle[0]
            parked_dst = planned.pop(parked_src)
            os.rename(folder(parked_src), folder(parked_name))
            rest = {}
            for src in cycle:
                if src == parked_src:
                    continue
                rest[src] = planned.pop(src)
            while rest:
                rest_ready = [
                    src for src, dst in rest.items()
                    if not os.path.lexists(folder(dst))
                ]
                if not rest_ready:
                    break
                for src in sorted(rest_ready):
                    rename_folder(src, rest.pop(src))
            if rest or os.path.lexists(folder(parked_dst)):
                if not os.path.lexists(folder(parked_src)):
                    os.rename(folder(parked_name), folder(parked_src))
                cli.warn(
                    f"staged rename {item_type}/{parked_src} → {parked_dst} skipped: "
                    "folders could not be rearranged"
                )
                skipped.add(parked_src)
                for src in rest:
                    skipped.add(src)
                continue
            os.rename(folder(parked_name), folder(parked_dst))
            done.add(parked_src)
            print(
                f"Harnice: renamed instance data {item_type}/{parked_src} "
                f"to {item_type}/{parked_dst}"
            )

        kept = set()
        for pair in type_pairs:
            if pair["from"] in done:
                continue
            if is_real_dir(folder(pair["from"])):
                kept.add(pair["from"])
        for pair in type_pairs:
            if pair["from"] in skipped:
                continue
            if pair["from"] in done:
                applied.append(pair)
                continue
            if pair not in missing:
                continue
            dest_exists = is_real_dir(folder(pair["to"]))
            if dest_exists and pair["to"] in kept:
                cli.warn(
                    f"staged rename {item_type}/{pair['from']} → {pair['to']} skipped: "
                    f"{item_type}/{pair['to']} already exists"
                )
                continue
            applied.append(pair)

    def rewrite_symbol_ids(folder, src, dst):
        if not is_real_dir(folder):
            return
        new_id = block_diagram_utils.svg_id_for_refdes(dst)
        new_start = new_id + "-contents-start"
        new_end = new_id + "-contents-end"
        old_ids = []
        for old in (src, block_diagram_utils.svg_id_for_refdes(src)):
            if old and old != new_id and old not in old_ids:
                old_ids.append(old)
        patterns = []
        for old in old_ids:
            patterns.append((
                re.compile(
                    r"(?<![A-Za-z0-9_.:-])"
                    + re.escape(old + "-contents-start")
                    + r"(?![A-Za-z0-9_.:-])"
                ),
                re.compile(
                    r"(?<![A-Za-z0-9_.:-])"
                    + re.escape(old + "-contents-end")
                    + r"(?![A-Za-z0-9_.:-])"
                ),
            ))
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = [
                name for name in dirnames
                if name not in ("lib", "instance_data", "__pycache__")
            ]
            for filename in filenames:
                if not filename.endswith(".svg"):
                    continue
                path = os.path.join(dirpath, filename)
                if os.path.islink(path):
                    continue
                with open(path, "r", encoding="utf-8") as handle:
                    file_text = handle.read()
                updated = file_text
                for start_re, end_re in patterns:
                    updated = end_re.sub(new_end, start_re.sub(new_start, updated))
                if updated != file_text:
                    fileio.atomic_write_text(path, updated)

    for pair in applied:
        rewrite_symbol_ids(
            os.path.join(instance_root, pair["item_type"], pair["to"]),
            pair["from"],
            pair["to"],
        )

    applied_map = {pair["from"]: pair["to"] for pair in applied}
    json_path = fileio.path("physical assembly")
    if applied_map and os.path.isfile(json_path):
        model = physical_assembly.load_assembly(json_path)
        placements = {}
        for name, pose in model["placements"].items():
            dest = applied_map.get(name, name)
            if (
                dest != name
                and dest in model["placements"]
                and dest not in applied_map
            ):
                cli.warn(
                    f"physical.json pose for {dest} replaced by renamed {name}"
                )
            placements[dest] = pose
        fixed = []
        seen_fixed = set()
        for name in model["fixed"]:
            dest = applied_map.get(name, name)
            if dest in seen_fixed:
                continue
            seen_fixed.add(dest)
            fixed.append(dest)
        mates = []
        for mate in model["mates"]:
            a_dev = applied_map.get(mate["a"]["device"], mate["a"]["device"])
            b_dev = applied_map.get(mate["b"]["device"], mate["b"]["device"])
            if a_dev == b_dev:
                cli.warn(
                    "staged rename left a mate on "
                    + mate["a"]["device"] + " and " + mate["b"]["device"]
                    + " unchanged"
                )
                a_dev = mate["a"]["device"]
                b_dev = mate["b"]["device"]
            mates.append({
                "a": {"device": a_dev, "mate": mate["a"]["mate"]},
                "b": {"device": b_dev, "mate": mate["b"]["mate"]},
                "flip": mate["flip"],
            })
        rewritten = {"placements": placements, "mates": mates, "fixed": fixed}
        if rewritten != model:
            physical_assembly.save_assembly(rewritten, json_path)

    def replace_attr_value(text, attr, old, new):
        pattern = re.compile(
            r"(\b" + re.escape(attr) + r"\s*=\s*)([\"'])"
            + re.escape(old) + r"\2"
        )
        return pattern.sub(lambda match: match.group(1) + match.group(2) + new + match.group(2), text)

    def strip_attr_on_id(text, element_id, value):
        span = block_diagram_utils.find_svg_element_span(text, element_id)
        if span is None:
            return text
        start, open_end, _close_start, _end = span
        open_tag = text[start:open_end]
        pattern = re.compile(
            r"[ \t\r\n]+data-update-refdes=([\"'])" + re.escape(value) + r"\1"
        )
        new_open = pattern.sub("", open_tag, count=1)
        if new_open == open_tag:
            return text
        return text[:start] + new_open + text[open_end:]

    def rename_id_and_anchor(text, old, new):
        import urllib.parse

        text = replace_attr_value(text, "id", old + "-contents-start", new + "-contents-start")
        text = replace_attr_value(text, "id", old + "-contents-end", new + "-contents-end")
        text = replace_attr_value(text, "id", old, new)
        old_q = urllib.parse.quote(old, safe="-_.!~*'()")
        new_q = urllib.parse.quote(new, safe="-_.!~*'()")
        text = text.replace("d:" + old_q + ":", "d:" + new_q + ":")
        if old_q != old:
            text = text.replace("d:" + old + ":", "d:" + new + ":")
        return text

    updated_svg = svg_text
    for svg_id, raw_update in redundant:
        updated_svg = strip_attr_on_id(updated_svg, svg_id, raw_update)
    tokens = []
    for index, pair in enumerate(applied):
        token = "HARNICEPENDING" + str(index) + "END"
        tokens.append((token, block_diagram_utils.svg_id_for_refdes(pair["to"])))
        updated_svg = strip_attr_on_id(updated_svg, pair["svg_id"], pair["raw_to"])
        updated_svg = rename_id_and_anchor(updated_svg, pair["svg_id"], token)
    for token, dest in tokens:
        updated_svg = rename_id_and_anchor(updated_svg, token, dest)
    if updated_svg != svg_text:
        block_diagram_utils.write_block_diagram_svg(bd_path, updated_svg)

    return [(pair["item_type"], pair["from"], pair["to"]) for pair in applied]


def export_bom_from_block_diagram():
    """
    Build the system BOM from the block diagram SVG (placed components: ``component device``
    or ``component subsystem``, plus harnesses that have an MPN in
    their harness record).

    Reads ``fileio.path("block diagram")``, collects each item's refdes and pull metadata
    attributes on the root ``<g>``, writes ``fileio.path("bom")`` as a TSV with the
    standard system BOM columns, and returns the list of refdes in document order.
    Only direct children of the devices parent group are counted as placed components
    (graphics nested inside a subsystem/device symbol are ignored). Rows for
    ``component subsystem`` have ``system`` set to ``TRUE``.
    When a device ``<g>`` has a ``<configuration>`` child, its JSON object is written to
    the ``configuration`` column (compact one-line JSON), the last column. Each answer is
    also written to a column named after its field id, between the standard columns and
    ``configuration``: booleans as ``TRUE`` / ``FALSE``, lists and dicts as compact JSON,
    unset values blank. A field id that matches a standard column is left only in the JSON.

    Harnesses are taken from ``<harness>`` records under ``#harness-definitions`` that
    have both a non-empty ``refdes`` and ``mpn``, when a harness segment's
    ``data-refdes`` uses that refdes. Library fields come from ``mfg``, ``lib_repo``,
    ``lib_subpath``, and ``rev``. Those rows have ``harness`` set to ``TRUE``, and
    ``design_exists`` set to ``TRUE`` when the record's ``design_exists`` is ``TRUE``
    (the "Design exists" box in the harness properties panel).
    One BOM row is emitted per unique harness refdes (first record wins).

    **Returns:**
    - `list[str]`: Reference designators for each placed component and harness in the diagram.
    """

    bom_labels = [
        "device_refdes",
        "MFG",
        "MPN",
        "lib_repo",
        "lib_subpath",
        "rev",
        "harness",
        "system",
        "configuration",
        "design_exists",
    ]
    bd_path = fileio.path("block diagram")
    if not os.path.isfile(bd_path):
        raise FileNotFoundError(f"Block diagram not found at expected path:\n{bd_path}")

    tree = block_diagram_utils._parse_block_diagram_svg_file(bd_path)
    root = tree.getroot()
    parent_map = block_diagram_utils._svg_build_parent_map(root)
    rows = []
    refdes_list = []

    for el in root.iter():
        if block_diagram_utils._svg_local_tag(el.tag) != "g":
            continue
        # Only top-level placed instances under the devices parent group — nested
        # ``component`` markup inside a subsystem/device symbol is graphics only.
        parent = parent_map.get(el)
        if parent is None or (parent.get("id") or "") not in block_diagram_utils._SVG_DEVICES_PARENT_GROUP_IDS:
            continue
        comp_kind = _component_kind(el.get("class"))
        if not comp_kind:
            continue
        if el.get("data-harnice-gui-temp-place") == "1":
            continue

        refdes = block_diagram_utils._refdes_from_device_group(el)
        if not refdes:
            continue

        configuration = ""
        for child in list(el):
            if block_diagram_utils._svg_local_tag(child.tag) != "configuration":
                continue
            raw = (child.text or "").strip()
            if not raw:
                break
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                configuration = raw
            else:
                configuration = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            break

        rows.append(
            {
                "device_refdes": refdes,
                "MFG": (el.get("mfg") or el.get("MFG") or "").strip(),
                "MPN": (el.get("mpn") or "").strip(),
                "lib_repo": (el.get("lib_repo") or "").strip(),
                "lib_subpath": (el.get("lib_subpath") or "").strip(),
                "rev": (el.get("rev") or "").strip(),
                "harness": "",
                "system": "TRUE" if comp_kind == "subsystem" else "",
                "configuration": configuration,
                "design_exists": "",
            }
        )
        refdes_list.append(refdes)

    # Harnesses with an MPN in their harness record (same pull columns as devices).
    # A record counts only when a harness segment outside any placed symbol uses its refdes.
    drawn_refdes = set()
    for el in root.iter():
        if not block_diagram_utils._svg_is_harness_wire_line(el):
            continue
        if block_diagram_utils._svg_placed_component_root_g_for_descendant(el, parent_map) is not None:
            continue
        drawn_refdes.add((el.get("data-refdes") or "").strip())
    seen_harness_refdes = set()
    for el in root.iter():
        if block_diagram_utils._svg_local_tag(el.tag) != "harness":
            continue
        refdes = (el.get("refdes") or "").strip()
        mpn = (el.get("mpn") or "").strip()
        if not refdes or not mpn or refdes not in drawn_refdes:
            continue
        if refdes in seen_harness_refdes:
            continue
        seen_harness_refdes.add(refdes)
        rows.append(
            {
                "device_refdes": refdes,
                "MFG": (el.get("mfg") or "").strip(),
                "MPN": mpn,
                "lib_repo": (el.get("lib_repo") or "").strip(),
                "lib_subpath": (el.get("lib_subpath") or "").strip(),
                "rev": (el.get("rev") or "").strip(),
                "harness": "TRUE",
                "system": "",
                "configuration": "",
                "design_exists": (
                    "TRUE"
                    if (el.get("design_exists") or "").strip().upper() == "TRUE"
                    else ""
                ),
            }
        )
        refdes_list.append(refdes)

    # Break each configuration answer out into a column named after its field id.
    # Columns appear in the order a field is first seen, between the standard
    # columns and the full JSON configuration column, which stays last. A device
    # without that field leaves it blank. A field id that matches a standard
    # column is not broken out, so it never overwrites that column.
    config_columns = []
    for row in rows:
        try:
            answers = json.loads(row["configuration"]) if row["configuration"] else {}
        except json.JSONDecodeError:
            answers = {}
        if not isinstance(answers, dict):
            answers = {}
        for field_id, value in answers.items():
            column = str(field_id)
            if column in bom_labels:
                continue
            if column not in config_columns:
                config_columns.append(column)
            if value is None:
                value = ""
            elif isinstance(value, bool):
                value = "TRUE" if value else "FALSE"
            elif isinstance(value, (list, dict)):
                value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            row[column] = str(value)

    with open(fileio.path("bom"), "w", encoding="utf-8", newline="") as f:
        fieldnames = [label for label in bom_labels if label != "configuration"]
        fieldnames = fieldnames + config_columns + ["configuration"]
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)

    return refdes_list


def placed_signals_list_path(refdes):
    """
    Absolute path to the signals list (or ICD) for a placed instance.

    Looks under ``instance_data/device/{refdes}/`` first, then
    ``instance_data/system/{refdes}/`` (subsystem ICD). Returns ``None`` if neither
    file exists.
    """
    refdes = (refdes or "").strip()
    if not refdes:
        return None
    instance_data = fileio.dirpath("instance_data")
    for kind in ("device", "system"):
        path = os.path.join(instance_data, kind, refdes, "signals.tsv")
        if os.path.isfile(path):
            return path
    return None


# signals list path -> ((mtime, size), trace endpoints read from it).
_TRACE_ENDPOINTS = {}


def _trace_end_styles(refdes, connector_id, kind, channel_id="", cavity=""):
    """How a trace's end at a placed device's connector is drawn, from that
    device's signals list: ``{"device_style", "device_color", "harness_style"}``.

    ``kind`` is ``harness``, ``channel`` or ``circuit``; a channel end is found
    by ``channel_id`` and a circuit end by ``cavity``, both on ``connector_id``.
    A channel or contact the list does not name takes another one's on the same
    connector. Blank or missing styles are ``signals_list.TRACE_ENDPOINT_DEFAULTS``,
    and a blank color is no color (the trace's).
    """
    from harnice.lists import signals_list

    styles = {}
    path = placed_signals_list_path(refdes)
    if path:
        stat = os.stat(path)
        cached = _TRACE_ENDPOINTS.get(path)
        if cached is None or cached[0] != (stat.st_mtime_ns, stat.st_size):
            cached = ((stat.st_mtime_ns, stat.st_size), signals_list._trace_endpoints(fileio.read_tsv(path), path))
            _TRACE_ENDPOINTS[path] = cached
        key = {
            "harness": connector_id,
            "channel": (connector_id, channel_id),
            "circuit": (connector_id, cavity),
        }.get(kind)
        found = cached[1].get(kind, {})
        styles = found.get(key)
        if styles is None and kind != "harness":
            # A channel or contact the signals list does not name (a passthrough's
            # imaginary channel): another one on the same connector.
            styles = next((value for (connector, _name), value in found.items() if connector == connector_id), None)
        styles = styles or {}
    # The signals list already reads blank styles as its defaults; a device with
    # no list, or a channel or contact it does not name, takes them too.
    defaults = signals_list.TRACE_ENDPOINT_DEFAULTS.get(kind, {})
    return {
        "device_style": styles.get("device_style") or defaults.get("device_style", "none"),
        "device_color": styles.get("device_color") or "",
        "harness_style": styles.get("harness_style") or defaults.get("harness_style", "none"),
    }


# Color of a new harness line in the block diagram editor, and of a harness
# trace when the harness instance has no appearance.
DEFAULT_HARNESS_COLOR = "#808080"

# Harness traces are this many times wider (and their lanes this many times
# farther apart) than the trace overlay style's channel and circuit traces.
HARNESS_TRACE_WIDTH_SCALE = 3

# Channel traces are this many times wider (lanes this many times farther
# apart) than circuit traces, which use the trace overlay style as is.
CHANNEL_TRACE_WIDTH_SCALE = 2

# Sentinel in ``mating_harness_refdes`` for device connectors with no harness wire mate.
UNMATED_HARNESS_REFDES = "<unmated>"


def _is_real_harness_refdes(h):
    """True when ``h`` is a non-blank harness refdes (not the unmated sentinel)."""
    h = (h or "").strip()
    return bool(h) and h != UNMATED_HARNESS_REFDES


def _group_of_connected_harnesses_labels(rows):
    """
    Harnesses mated to the two faces of a passthrough belong to one group.
    Transitive chains (H1—device—H2—device—H3) collapse to one component.
    Mixers and other multi-connector devices without a passthrough stay split.
    ``<unmated>`` rows are excluded from grouping.
    """
    from harnice.lists import signals_list

    parent = {}

    def _ensure(x):
        if x not in parent:
            parent[x] = x

    def _find(x):
        _ensure(x)
        if parent[x] != x:
            parent[x] = _find(parent[x])
        return parent[x]

    for r in rows:
        h = (r.get("mating_harness_refdes") or "").strip()
        if _is_real_harness_refdes(h):
            _ensure(h)

    harness_by_device_connector = defaultdict(dict)
    for r in rows:
        refdes = (r.get("device_refdes") or "").strip()
        connector_id = (r.get("device_connector") or "").strip()
        harness = (r.get("mating_harness_refdes") or "").strip()
        if refdes and connector_id:
            harness_by_device_connector[refdes][connector_id] = harness

    for refdes, connectors in harness_by_device_connector.items():
        path = placed_signals_list_path(refdes)
        if not path:
            continue
        for _channel_id, sides in signals_list.passthrough_channels(path).items():
            hs = sorted(
                {
                    connectors.get(connector_id, "")
                    for connector_id in sides
                    if _is_real_harness_refdes(connectors.get(connector_id))
                }
            )
            for i in range(1, len(hs)):
                a, b = hs[0], hs[i]
                if not a or not b or a == b:
                    continue
                ra, rb = _find(a), _find(b)
                if ra != rb:
                    parent[rb] = ra

    buckets = defaultdict(set)
    for x in parent:
        buckets[_find(x)].add(x)
    out = {}
    for members in buckets.values():
        ordered = sorted(members)
        lab = "+".join(ordered)
        for m in ordered:
            out[m] = lab
    return out


CONNECTOR_LIST_COLUMNS = [
    "device_refdes",
    "device_connector",
    "mating_harness_asserted_connector_name",
    "mating_harness_refdes",
    "group_of_connected_harnesses",
    "mating_bus",
    "device_connector_mpn",
    "external_interface_flag",
]


def write_connector_list(rows):
    """
    Use this when the harness on some system connectors changed and the system connector list must be written again.

    Fills ``group_of_connected_harnesses`` on every row from its
    ``mating_harness_refdes``, writes ``fileio.path("system connector list")``,
    and updates ``system.connector_list``. Unmated rows, and rows mated to a
    harness with no refdes, are in no group.

    **Args:**
    - `rows` (list[dict]): One dict per device connector, with the
      ``CONNECTOR_LIST_COLUMNS`` keys. ``group_of_connected_harnesses`` is
      ignored and recomputed.
    """
    group_by_harness = _group_of_connected_harnesses_labels(rows)
    out_rows = []
    for row in rows:
        harness = (row.get("mating_harness_refdes") or "").strip()
        out_row = {col: row.get(col) or "" for col in CONNECTOR_LIST_COLUMNS}
        out_row["group_of_connected_harnesses"] = (
            group_by_harness.get(harness, harness)
            if _is_real_harness_refdes(harness)
            else ""
        )
        out_rows.append(out_row)

    system.connector_list = out_rows

    with open(
        fileio.path("system connector list"), "w", newline="", encoding="utf-8"
    ) as f:
        w = csv.DictWriter(f, fieldnames=CONNECTOR_LIST_COLUMNS, delimiter="\t")
        w.writeheader()
        w.writerows(out_rows)


def make_connector_list():
    """
    Use this when a system build needs the system connector list rebuilt from the block diagram. system.build() writes it before the script.

    Build the system connector list TSV from the block diagram SVG.

    Reads ``fileio.path("block diagram")``, writes ``fileio.path("system connector list")``,
    and updates ``system.connector_list``.
    Each row is one harness connector circle under a placed **device**
    symbol—every connector on every placed instance, whether or not a harness wire mates to
    it. When a harness wire endpoint is within mate tolerance of the connector,
    ``mating_harness_refdes`` is that harness segment's ``data-refdes`` (blank if the
    segment has none). When no harness wire mates to the connector,
    ``mating_harness_refdes`` is ``<unmated>``. Multiple wire segments meeting the same
    connector still produce a single row. ``device_connector_mpn`` is resolved from each
    instance's signals list by ``connector_id``. The
    ``external_interface_flag`` column is ``TRUE`` when the block diagram has an
    ``external-interface-flag`` polygon whose ``data-mating-pos`` matches that connector's
    rounded world position (same key as the editor's yellow mating connector). The
    ``mating_harness_asserted_connector_name`` column is the ``data-name`` on the yellow
    ``mating connector`` circle at that same rounded world position (empty when unnamed).

    ``system.drawn_harness_colors`` is set to each drawn harness's line color.

    ``mating_bus`` names the bus whose segment ends on that connector (the first
    segment id of that bus in sorted order), or is blank. A connector that only a
    bus reaches stays ``<unmated>`` until ``harnesses.add_connector()`` puts a
    harness on it. ``system.drawn_harness_buses`` is set to every drawn harness
    refdes with the buses its runs touch.

    **Columns:** ``CONNECTOR_LIST_COLUMNS``.

    ``group_of_connected_harnesses`` is the equivalence class of ``mating_harness_refdes``
    values linked through passthroughs: harnesses mated to the two faces of the same
    passthrough channel are unioned. Labels are sorted harness names joined by ``+``
    (e.g. ``H1+H2``). ``<unmated>`` is not grouped; those rows keep an empty
    ``group_of_connected_harnesses``.
    """

    def connector_mpn_from_signals(device_refdes, device_connector):
        """Resolve connector MPN from a placed instance's signals list.

        Devices and subsystems use the unified signals list: match ``connector_id``
        and return ``device_connector_mpn`` or ``harness_connector_mpn``, whichever
        is set.
        """
        if not device_refdes or not device_connector:
            return ""
        side = device_connector.strip()

        paths = []
        device_or_system_path = placed_signals_list_path(device_refdes)
        if device_or_system_path:
            paths.append(device_or_system_path)

        for signals_path in paths:
            if not os.path.isfile(signals_path):
                continue
            for row in fileio.read_tsv(signals_path):
                if (row.get("connector_id") or "").strip() != side:
                    continue
                return (
                    (row.get("device_connector_mpn") or "").strip()
                    or (row.get("harness_connector_mpn") or "").strip()
                )

        return ""

    bd_path = fileio.path("block diagram")
    if not os.path.isfile(bd_path):
        raise FileNotFoundError(f"Block diagram not found at expected path:\n{bd_path}")

    tree = block_diagram_utils._parse_block_diagram_svg_file(bd_path)
    root = tree.getroot()
    parent_map = block_diagram_utils._svg_build_parent_map(root)

    # Mating positions marked with an external-interface-flag polygon (editor ``data-mating-pos``).
    external_interface_pos_keys = set()
    for el in root.iter():
        if block_diagram_utils._svg_local_tag(el.tag) != "polygon":
            continue
        cls = el.get("class") or ""
        if "external-interface-flag" not in cls.split():
            continue
        pos_key = (el.get("data-mating-pos") or "").strip()
        if pos_key:
            external_interface_pos_keys.add(pos_key)

    # Yellow mating-connector names keyed by rounded world position (same as editor pos key).
    asserted_name_by_pos = {}
    for el in root.iter():
        if block_diagram_utils._svg_local_tag(el.tag) != "circle":
            continue
        cls = el.get("class") or ""
        if "mating" not in cls.split() or "connector" not in cls.split():
            continue
        try:
            cx = float(el.get("cx", 0))
            cy = float(el.get("cy", 0))
        except (TypeError, ValueError):
            continue
        pos_key = f"{round(cx)},{round(cy)}"
        name = (el.get("data-name") or "").strip()
        if name:
            asserted_name_by_pos[pos_key] = name

    harness_lines = []
    for el in root.iter():
        if not block_diagram_utils._svg_is_harness_wire_line(el):
            continue
        wid = el.get("id").strip()
        x1 = float(el.get("x1", 0))
        y1 = float(el.get("y1", 0))
        x2 = float(el.get("x2", 0))
        y2 = float(el.get("y2", 0))
        harness_lines.append(
            {
                "id": wid,
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "stroke": (el.get("stroke") or "").strip(),
                "refdes": (el.get("data-refdes") or "").strip(),
            }
        )

    # Bus segments. Each connected set of bus segments is one bus, named by its
    # first segment id in sorted order. Harness runs and buses meet at shared
    # endpoints.
    bus_lines = []
    for el in root.iter():
        cls = (el.get("class") or "").split()
        if (
            block_diagram_utils._svg_local_tag(el.tag) != "line"
            or "wire" not in cls
            or "harness-bus" not in cls
            or "harness-wire" in cls
            or not (el.get("id") or "").strip()
        ):
            continue
        x1 = float(el.get("x1", 0))
        y1 = float(el.get("y1", 0))
        x2 = float(el.get("x2", 0))
        y2 = float(el.get("y2", 0))
        bus_lines.append(
            {
                "id": el.get("id").strip(),
                "ends": [(x1, y1), (x2, y2)],
                "keys": {
                    block_diagram_utils._svg_wire_coord_key(x1, y1),
                    block_diagram_utils._svg_wire_coord_key(x2, y2),
                },
            }
        )
    bus_of_seg = {}
    for b in sorted(bus_lines, key=lambda b: b["id"]):
        if b["id"] in bus_of_seg:
            continue
        bus_of_seg[b["id"]] = b["id"]
        keys = set(b["keys"])
        grew = True
        while grew:
            grew = False
            for o in bus_lines:
                if o["id"] not in bus_of_seg and keys & o["keys"]:
                    bus_of_seg[o["id"]] = b["id"]
                    keys |= o["keys"]
                    grew = True
    bus_of_key = {}
    for b in bus_lines:
        for key in b["keys"]:
            bus_of_key[key] = bus_of_seg[b["id"]]

    # Every drawn harness refdes, with the buses its runs touch.
    buses_of_drawn_harness = {
        h["refdes"]: set() for h in harness_lines if h["refdes"]
    }
    for h in harness_lines:
        rd = h["refdes"]
        if not rd:
            continue
        for x, y in ((h["x1"], h["y1"]), (h["x2"], h["y2"])):
            bus = bus_of_key.get(block_diagram_utils._svg_wire_coord_key(x, y))
            if bus:
                buses_of_drawn_harness[rd].add(bus)
    system.drawn_harness_buses = {
        rd: sorted(buses) for rd, buses in sorted(buses_of_drawn_harness.items())
    }
    # Each drawn harness's line color, from its first segment in id order.
    system.drawn_harness_colors = {}
    for h in sorted(harness_lines, key=lambda h: h["id"]):
        rd = h["refdes"]
        if rd and rd not in system.drawn_harness_colors:
            system.drawn_harness_colors[rd] = h["stroke"] or DEFAULT_HARNESS_COLOR

    device_connectors = []
    for el in root.iter():
        if not block_diagram_utils._svg_is_device_harness_connector_circle(el, parent_map):
            continue
        try:
            cx = float(el.get("cx", 0))
            cy = float(el.get("cy", 0))
        except (TypeError, ValueError):
            continue
        wx, wy = block_diagram_utils._svg_world_point_for_element(
            el, cx, cy, parent_map
        )
        pin_name = block_diagram_utils.device_connector_identity(el)
        root_g = block_diagram_utils._svg_placed_component_root_g_for_descendant(
            el, parent_map
        )
        if root_g is None:
            continue
        refdes = block_diagram_utils._refdes_from_device_group(root_g)
        device_connectors.append(
            {
                "wx": wx,
                "wy": wy,
                "device_refdes": refdes,
                "device_connector": pin_name,
            }
        )

    # Rounded world position -> mating_harness_refdes from a mating harness wire endpoint.
    mate_harness_by_pos = {}

    for h in harness_lines:
        x1, y1, x2, y2 = h["x1"], h["y1"], h["x2"], h["y2"]
        h_ref = h["refdes"]

        endpoints = (
            [(x1, y1), (x2, y2)]
            if abs(x1 - x2) > 1e-9 or abs(y1 - y2) > 1e-9
            else [(x1, y1)]
        )
        for ex, ey in endpoints:
            match = None
            best_d = float("inf")
            mate_tol = 6.0
            for c in device_connectors:
                d = math.hypot(ex - c["wx"], ey - c["wy"])
                if d <= mate_tol and d < best_d:
                    best_d = d
                    match = c
            if not match:
                continue
            mwx = round(float(match["wx"]))
            mwy = round(float(match["wy"]))
            pos_key = (mwx, mwy)
            existing = mate_harness_by_pos.get(pos_key)
            if existing is None or (not existing and h_ref):
                mate_harness_by_pos[pos_key] = h_ref

    # Rounded world position -> bus that ends on that device connector.
    mate_bus_by_pos = {}
    mate_tol = 6.0
    for b in bus_lines:
        for ex, ey in b["ends"]:
            match = None
            best_d = float("inf")
            for c in device_connectors:
                d = math.hypot(ex - c["wx"], ey - c["wy"])
                if d <= mate_tol and d < best_d:
                    best_d = d
                    match = c
            if match:
                pos_key = (round(float(match["wx"])), round(float(match["wy"])))
                mate_bus_by_pos.setdefault(pos_key, bus_of_seg[b["id"]])

    pending_rows = []
    emitted_pos = set()
    for c in sorted(
        device_connectors,
        key=lambda r: (
            r.get("device_refdes") or "",
            r.get("device_connector") or "",
            round(float(r["wx"])),
            round(float(r["wy"])),
        ),
    ):
        mwx = round(float(c["wx"]))
        mwy = round(float(c["wy"]))
        pos_key = (mwx, mwy)
        if pos_key in emitted_pos:
            continue
        emitted_pos.add(pos_key)

        if pos_key in mate_harness_by_pos:
            h_ref = mate_harness_by_pos[pos_key]
        else:
            h_ref = UNMATED_HARNESS_REFDES

        dev = c.get("device_refdes") or ""
        dcon = c.get("device_connector") or ""
        mpn = connector_mpn_from_signals(dev, dcon) if dev and dcon else ""
        mate_pos_key = f"{mwx},{mwy}"
        ext_flag = "TRUE" if mate_pos_key in external_interface_pos_keys else ""
        pending_rows.append(
            {
                "device_refdes": dev,
                "device_connector": dcon,
                "mating_harness_asserted_connector_name": asserted_name_by_pos.get(
                    mate_pos_key, ""
                ),
                "mating_harness_refdes": h_ref,
                "mating_bus": mate_bus_by_pos.get(pos_key, ""),
                "device_connector_mpn": mpn,
                "external_interface_flag": ext_flag,
            }
        )

    write_connector_list(pending_rows)


# Block-diagram overlay trace labels: one value in SVG **user units**. ``label_svg`` uses
# it for text ``font-size`` and scales the background rect and inner margin proportionally.
# The same number is ``label_font_size`` in ``svg_utils.TRACE_OVERLAY_STYLE``.
BLOCK_DIAGRAM_TRACE_LABEL_SIZE = svg_utils.TRACE_OVERLAY_STYLE["label_font_size"]


def _self_hop_endpoint(endpoint_contacts, inst_name, node_id, channel_id):
    """One end of a same-connector harness loop, or ``None`` if this hop is not one.

    ``start`` belongs to the from-channel and ``end`` to the to-channel. When
    those ids are the same, or the caller does not name one of them, the two
    ends are handed out in order.
    """
    bag = endpoint_contacts.get(inst_name) or {}
    hop = bag.get("__self_hop__")
    if not isinstance(hop, dict) or hop.get("node") != node_id:
        return None
    channel_id = (channel_id or "").strip()
    from_id = (hop.get("from_channel") or "").strip()
    to_id = (hop.get("to_channel") or "").strip()
    if channel_id and from_id != to_id:
        if channel_id == from_id:
            return hop.get("start")
        if channel_id == to_id:
            return hop.get("end")
    slot = hop.get("_handout", 0)
    hop["_handout"] = slot + 1
    return hop.get("start") if slot % 2 == 0 else hop.get("end")


def overlay_route_segment_ids(graph, harness_names):
    """Segment ids one harness may travel: its own runs plus every bus.

    ``None`` means the caller should search the full graph (no harness name).
    """
    names = [n.strip() for n in (harness_names or []) if (n or "").strip()]
    if not names:
        return None
    segments = (graph or {}).get("segments") or {}
    allowed = {sid for sid, seg in segments.items() if seg.get("kind") == "bus"}
    wanted = set(names)
    for sid, seg in segments.items():
        if seg.get("kind") == "bus":
            continue
        if (seg.get("harness_refdes") or "").strip() in wanted:
            allowed.add(sid)
    return allowed


def apply_overlay_route_filters(graph, instances):
    """Set ``route_segment_ids`` on each instance that names a harness.

    Instances with no harness name stay unfiltered so lane packing still sees
    every channel that shares a bus segment. An instance that already has
    ``route_segment_ids`` keeps them. An instance with a ``route_via`` key
    routes on those harness names instead of its own (``None``: any segment).
    """
    for inst in instances or []:
        if inst.get("route_segment_ids") is not None:
            continue
        if "route_via" in inst:
            allowed = overlay_route_segment_ids(graph, inst["route_via"])
            if allowed is not None:
                inst["route_segment_ids"] = allowed
            continue
        names = []
        harness = (inst.get("harness") or "").strip()
        if harness:
            names.append(harness)
        for name in inst.get("route_harnesses") or []:
            name = (name or "").strip()
            if name and name not in names:
                names.append(name)
        allowed = overlay_route_segment_ids(graph, names)
        if allowed is not None:
            inst["route_segment_ids"] = allowed
    return instances


def _harness_bom_circles():
    """``{harness refdes: BOM line number}`` for each harness with a design and a number."""
    designed = [
        row.get("device_refdes")
        for row in fileio.read_tsv("bom")
        if row.get("harness") == "TRUE" and (row.get("design_exists") or "").strip().upper() == "TRUE"
    ]
    out = {}
    for row in instances.read():
        number = str(row.get("bom_line_number") or "").strip()
        # "True" is an instance marked for the BOM with no number assigned yet.
        if row.get("instance_name") in designed and number.isdigit():
            out[row.get("instance_name")] = number
    return out


def block_diagram_harness_overlay_markup(
    instances,
    *,
    include_multi_ch_junction_overlays=True,
    style=None,
    harnesses_only=False,
    width_scale=1,
    harness_refdes=None,
    drawing=None,
):
    """
    Return raw SVG markup for harness routing overlays (paths/labels) from the block diagram
    harness graph and ``draw_segments_across_paths``. Does not read or write the block
    diagram file; ``replace_block_diagram_applied_traces`` wraps this inside
    ``channel_traces`` or ``circuit_traces`` under ``applied-traces``. Each trace group
    is emitted with ``opacity="1"`` (full opacity in the SVG file; the editor GUI
    toggles opacity to show/hide traces without changing stored values on save).

    Returns an empty string when there is nothing to draw. Instances on
    ``<unmated>`` are skipped — a patch may end on an unmated face, but that hop
    has no harness wires to draw. Channels that share a ``multi_ch_junction_id``
    follow the connecting harness subtree (each leaf to its T, each T-to-T
    span once; MST if there is no T) even when they have no paired
    harness-channel instances.

    System builds call this twice (channel pass, then circuit pass). Pass
    ``include_multi_ch_junction_overlays=False`` on the circuit pass so
    channel-level junction overlays are not duplicated under ``circuit_traces``.

    A mapped device passthrough is also stroked straight across the symbol:
    one ``channel_id`` with two connectors, both faces used as harness-channel
    ends of the same ``channel_group``, both connector nodes on the diagram.
    Imaginary passthrough channels (``imaginary-…``) count too; they are not
    on the device signals list.
    The stroke runs from that channel's end marker on one face to its marker
    on the other (the harness trace's contact point, not the connector center),
    as a spline tangent to the two harness traces. It is dashed at 60% opacity,
    and it is not added to the harness graph. The crossing is emitted before
    the harness traces so the dashed stroke paints under their label boxes.
    Its trace label is
    ``passthrough-{refdes}.{channel_id}:{channel_group}`` so Analyze highlight
    matches the harness hops. The crossing has no labels. Circuit instances
    do not produce crossings. A circuit end on a device connector with no
    cavity is labelled ``?``.

    When both ends of a harness channel are the same connector, that hop is
    drawn as an out-and-back on the harness. The two passthrough channels that
    share it each land on one end of the loop, so the dashed chords meet two
    contacts on that face.

    **Args:**
    - ``instances`` (list): Instance row dicts for ``draw_segments_across_paths``.
    - ``include_multi_ch_junction_overlays`` (bool): When True (default), also
      draw channel-level multi-ch-junction overlays from the channel map.
      Circuit-level junction overlays still follow from circuit instances.
    - ``style`` (dict): Optional overlay style. ``None`` uses
      ``svg_utils.trace_overlay_style``, which a build script writes directly
      or sets with ``svg_utils.regenerate_trace_overlays``.
    - ``width_scale`` (float): Multiplies the style's trace width and lane
      spacing. Turns keep the style's radius. Ignored with ``harnesses_only``,
      which uses ``HARNESS_TRACE_WIDTH_SCALE``.
    - ``harnesses_only`` (bool): Ignore ``instances`` and draw one trace tree per
      harness instead, over the connectors the system connector list puts on it.
      Each harness follows its own runs plus buses, like a multi-ch junction:
      leaf to T, T to T, or an MST when there is no T, with a dot labelled with
      the refdes on each T. Traces are named ``harness-{n}:{refdes}`` and use the
      harness instance's ``appearance``. Each end is labelled with its mating
      connector name, or ``NONAME``. They draw ``HARNESS_TRACE_WIDTH_SCALE``
      times wider than channel and circuit traces. Nothing else (junction overlays,
      passthrough crossings) is drawn.
    - ``harness_refdes`` (list): With ``harnesses_only``, draw only these
      harnesses. ``None`` draws every harness.
    - ``drawing`` (dict): Resolved numbers from ``trace_overlays.draw``:
      ``stroke_width`` (inches), ``segment_spacing``, ``label_font_size``,
      ``min_label_segment_length`` (None sizes it from the diagram) and
      ``min_turn_radius``, all in diagram units. When given, ``style`` and
      ``width_scale`` are ignored and the global trace overlay style is not read.
      Optional ``lane_layout`` is passed to ``draw_segments_across_paths``.
      Optional ``layers`` (``{"crossings": [], "dots": [], "mid_labels": [],
      "end_labels": []}``) is given the passthrough crossings, the junction
      dots, the midpoint labels and the end labels, which are then left out of
      the returned markup, so the caller can stack them.
      Optional ``graph`` is routed over instead of the block diagram's network.
      Optional ``end_setbacks``, ``{"harness": {refdes: {node: distance}},
      "junction": {node: distance}}``, gives the harness traces and the
      multi-channel junction traces this call makes their ``end_setbacks``
      (see ``draw_segments_across_paths``); rows in ``instances`` carry their own.
      A passthrough crossing to a set-back end runs to where that trace starts.
      Optional ``paths_out`` (a dict) is filled with ``instances`` (the traces
      this call would draw) and ``paths`` (each trace's segments), and nothing
      is drawn.

    **Raises:**
    - ``FileNotFoundError``: If the block diagram SVG is missing.
    - ``ValueError``: If there are no harness segments or path resolution fails.
    """

    def harness_graph_adj(graph):
        adj = {}
        for seg in graph.get("segments", {}).values():
            a = seg.get("node_at_end_a")
            b = seg.get("node_at_end_b")
            if not a or not b:
                continue
            # Lists in block-diagram order, so walks do not depend on hashing.
            if b not in adj.setdefault(a, []):
                adj[a].append(b)
            if a not in adj.setdefault(b, []):
                adj[b].append(a)
        return adj

    def graph_for_harness_names(graph, harness_names):
        allowed = overlay_route_segment_ids(graph, harness_names)
        if allowed is None:
            return graph
        segments = (graph or {}).get("segments") or {}
        return {
            "nodes": (graph or {}).get("nodes") or {},
            "segments": {sid: seg for sid, seg in segments.items() if sid in allowed},
        }

    def harness_graph_path(adj, start, goal):
        """Shortest node list from ``start`` to ``goal``, or ``None``."""
        if start == goal:
            return [start]
        if start not in adj or goal not in adj:
            return None
        seen = {start}
        queue = [(start, [start])]
        i = 0
        while i < len(queue):
            node, path = queue[i]
            i += 1
            if node == goal:
                return path
            for nxt in adj.get(node, ()):
                if nxt in seen:
                    continue
                seen.add(nxt)
                queue.append((nxt, path + [nxt]))
        return None

    def junction_overlay_pairs(spoke_nodes, adj):
        """Non-overlapping spoke→T and T→T pairs along the connecting harness subtree.

        Stars every member to one T would redraw the span between two T's once per
        far-side spoke. Walk the union instead: each leaf to its nearest T, and
        each pair of adjacent T's once.
        """

        unique = []
        for n in spoke_nodes:
            if n and n not in unique:
                unique.append(n)
        union = {}
        for i in range(len(unique)):
            for j in range(i + 1, len(unique)):
                path = harness_graph_path(adj, unique[i], unique[j])
                if not path or len(path) < 2:
                    continue
                for a, b in zip(path, path[1:]):
                    union.setdefault(a, set()).add(b)
                    union.setdefault(b, set()).add(a)
        if len(unique) < 2 or not union:
            return []
        hubs = [n for n, nbrs in union.items() if len(nbrs) >= 3]
        if not hubs:
            return []
        hub_set = set(hubs)
        pairs = []
        seen = set()

        def add_pair(a, b):
            if not a or not b or a == b:
                return
            key = tuple(sorted((a, b)))
            if key in seen:
                return
            seen.add(key)
            pairs.append((a, b))

        for spoke in unique:
            if spoke in hub_set:
                continue
            prev = None
            cur = spoke
            visited = {spoke}
            while cur not in hub_set:
                nxts = [n for n in union.get(cur, ()) if n != prev]
                if not nxts:
                    break
                prev, cur = cur, nxts[0]
                if cur in visited:
                    break
                visited.add(cur)
            if cur in hub_set:
                add_pair(spoke, cur)

        for i, h1 in enumerate(hubs):
            for h2 in hubs[i + 1 :]:
                path = harness_graph_path(union, h1, h2)
                if not path or len(path) < 2:
                    continue
                if any(n in hub_set for n in path[1:-1]):
                    continue
                add_pair(h1, h2)
        return pairs

    def mst_spoke_pairs(spokes, adj):
        """MST edges among spoke dicts ``{node, key}`` using harness-graph hop distance."""
        n = len(spokes)
        edges = []
        for i in range(n):
            for j in range(i + 1, n):
                if spokes[i]["node"] == spokes[j]["node"]:
                    continue
                path = harness_graph_path(adj, spokes[i]["node"], spokes[j]["node"])
                if path is None:
                    continue
                hops = len(path) - 1
                edges.append((hops, i, j))
        edges.sort()
        parent = list(range(n))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        pairs = []
        for _hops, i, j in edges:
            ri, rj = find(i), find(j)
            if ri == rj:
                continue
            parent[rj] = ri
            pairs.append((spokes[i], spokes[j]))
            if len(pairs) == n - 1:
                break
        return pairs

    def multi_ch_junction_spoke_groups(graph):
        """``{(jid, group): [{"key", "node"}, ...]}`` for junction members on the harness graph."""
        from harnice.lists import channel_map

        groups = {}
        for row in channel_map.read():
            jid = (row.get("multi_ch_junction_id") or "").strip()
            if not jid:
                continue
            from_key = channel_map._key_from_row(row, "from")
            if from_key is None:
                continue
            try:
                connector = connector_of_channel(from_key)
            except (ValueError, FileNotFoundError):
                continue
            node = f"{from_key[0]}.{connector}"
            if node not in graph.get("nodes", {}):
                continue
            group = (row.get("group_of_connected_harnesses") or "").strip()
            groups.setdefault((jid, group), []).append(
                {
                    "key": from_key,
                    "node": node,
                    "channel_type": (row.get("from_channel_type") or "").strip(),
                }
            )
        return groups

    def multi_ch_junction_node_pairs(spokes, adj):
        """Spoke→T / T→T pairs, or MST among spokes when there is no T."""
        if len(spokes) < 2:
            return []
        node_pairs = junction_overlay_pairs([s["node"] for s in spokes], adj)
        if node_pairs:
            return node_pairs
        return [(a["node"], b["node"]) for a, b in mst_spoke_pairs(spokes, adj)]

    def multi_ch_junction_overlay_instances(graph):
        """Overlay traces along the connecting harness subtree (one pass per span)."""
        instances = []
        for (jid, group), spokes in multi_ch_junction_spoke_groups(graph).items():
            names = [n.strip() for n in (group or "").split("+") if n.strip()]
            adj = harness_graph_adj(graph_for_harness_names(graph, names))
            node_channel = {}
            for spoke in spokes:
                key = spoke.get("key")
                if not key or len(key) < 2:
                    continue
                ch = (key[1] or "").strip()
                repeat = (key[2] or "").strip() if len(key) >= 3 else ""
                node_channel[spoke["node"]] = f"{ch}.{repeat}" if repeat else ch
            channel_type = ""
            for spoke in spokes:
                channel_type = (spoke.get("channel_type") or "").strip()
                if channel_type:
                    break
            for idx, (a_node, b_node) in enumerate(multi_ch_junction_node_pairs(spokes, adj)):
                inst = {
                    "instance_name": f"multi-ch-junction-{jid}-{idx}",
                    "item_type": "harness-channel",
                    "multi_ch_junction_id": jid,
                    "from_node_id": a_node,
                    "to_node_id": b_node,
                    "print_name": jid,
                    "print_name_at_end_a": node_channel.get(a_node, ""),
                    "print_name_at_end_b": node_channel.get(b_node, ""),
                    "this_channel_from_channel_type": channel_type,
                }
                if names:
                    inst["route_harnesses"] = names
                instances.append(inst)
        return instances

    def multi_ch_junction_circuit_overlay_instances(graph, circuit_instances):
        """Per-signal junction traces: leaf→T (named ``circuit-N``) and T→T backbone."""
        groups = multi_ch_junction_spoke_groups(graph)

        by_jid_sig_node = {}
        by_jid_sig = {}
        for inst in circuit_instances or []:
            jid = (inst.get("multi_ch_junction_id") or "").strip()
            sig = (inst.get("signal_of_channel_type") or "").strip()
            if not jid or not sig:
                continue
            node = (
                f"{(inst.get('this_harness_from_device_refdes') or '').strip()}."
                f"{(inst.get('this_harness_from_device_connector_name') or '').strip()}"
            )
            by_jid_sig_node[(jid, sig, node)] = inst
            by_jid_sig.setdefault((jid, sig), []).append(inst)

        instances = []
        for (jid, group), spokes in groups.items():
            names = [n.strip() for n in (group or "").split("+") if n.strip()]
            adj = harness_graph_adj(graph_for_harness_names(graph, names))
            spoke_nodes = {s["node"] for s in spokes}
            pairs = multi_ch_junction_node_pairs(spokes, adj)
            signals = []
            seen_sig = set()
            for (j, sig), insts in by_jid_sig.items():
                if j != jid or sig in seen_sig:
                    continue
                seen_sig.add(sig)
                signals.append((sig, insts[0]))
            for sig, sample in signals:
                node_label = {}
                for spoke in spokes:
                    key = spoke.get("key")
                    if not key or len(key) < 2:
                        continue
                    ch = (key[1] or "").strip()
                    node_label[spoke["node"]] = f"{ch}.{sig}" if ch else sig
                for idx, (a_node, b_node) in enumerate(pairs):
                    a_is_spoke = a_node in spoke_nodes
                    b_is_spoke = b_node in spoke_nodes
                    owner = None
                    if a_is_spoke and not b_is_spoke:
                        owner = by_jid_sig_node.get((jid, sig, a_node))
                    elif b_is_spoke and not a_is_spoke:
                        owner = by_jid_sig_node.get((jid, sig, b_node))
                    if owner and (a_is_spoke ^ b_is_spoke):
                        inst_name = owner.get("instance_name") or f"circuit-{owner.get('circuit_id')}"
                    else:
                        inst_name = f"multi-ch-junction-{jid}-{sig}-{idx}"
                        owner = owner or sample
                    inst = {
                        "instance_name": inst_name,
                        "item_type": "circuit",
                        "multi_ch_junction_id": jid,
                        "harness": owner.get("harness"),
                        "from_node_id": a_node,
                        "to_node_id": b_node,
                        "print_name": f"{jid}.{sig}",
                        "print_name_at_end_a": node_label.get(a_node, ""),
                        "print_name_at_end_b": node_label.get(b_node, ""),
                        "appearance": owner.get("appearance"),
                        "signal_of_channel_type": sig,
                        "this_channel_from_channel_type": owner.get(
                            "this_channel_from_channel_type"
                        ),
                    }
                    if names:
                        inst["route_harnesses"] = names
                    instances.append(inst)
        return instances

    def harness_overlay_instances(graph):
        """Spans of each harness's connecting subtree, one trace per span."""
        spokes_by_harness = {}
        for row in fileio.read_tsv("system connector list"):
            refdes = (row.get("mating_harness_refdes") or "").strip()
            if not _is_real_harness_refdes(refdes):
                continue
            node = f"{row.get('device_refdes')}.{row.get('device_connector')}"
            if node not in graph.get("nodes", {}):
                continue
            spokes_by_harness.setdefault(refdes, []).append(
                {
                    "node": node,
                    "name": (
                        row.get("mating_harness_asserted_connector_name") or ""
                    ).strip()
                    or "NONAME",
                }
            )
        # The ``instances`` argument hides the instances module here.
        from harnice.lists import instances as instances_file

        appearance_of_harness = {
            row.get("instance_name"): row.get("appearance")
            for row in instances_file.read()
            if row.get("item_type") == "harness"
        }
        # Only trace_overlays passes drawing. Nested, the label is under what the
        # harness carries.
        bom_circles = {}
        label_every_harness = drawing is not None and drawing.get("lane_layout") is None
        if label_every_harness:
            bom_circles = _harness_bom_circles()
        out = []
        for refdes in sorted(spokes_by_harness):
            if harness_refdes is not None and refdes not in harness_refdes:
                continue
            spokes = spokes_by_harness[refdes]
            adj = harness_graph_adj(graph_for_harness_names(graph, [refdes]))
            name_of_node = {spoke["node"]: spoke["name"] for spoke in spokes}
            harness_appearance = appearance_of_harness.get(refdes) or {
                "base_color": DEFAULT_HARNESS_COLOR
            }
            for idx, (a_node, b_node) in enumerate(
                multi_ch_junction_node_pairs(spokes, adj)
            ):
                out.append(
                    {
                        "instance_name": f"harness-{idx}:{refdes}",
                        "item_type": "harness",
                        "harness": refdes,
                        "multi_ch_junction_id": refdes,
                        "from_node_id": a_node,
                        "to_node_id": b_node,
                        "print_name": refdes,
                        "bom_circle": bom_circles.get(refdes),
                        "label_once": refdes if label_every_harness else None,
                        "print_name_at_end_a": name_of_node.get(a_node, ""),
                        "print_name_at_end_b": name_of_node.get(b_node, ""),
                        "appearance": harness_appearance,
                    }
                )
        return out

    # Spans built by trace_overlays carry their own segments and no harness.
    instances = [
        inst
        for inst in (instances or [])
        if _is_real_harness_refdes(inst.get("harness"))
        or inst.get("route_segment_ids") is not None
    ]

    with open(fileio.path("block diagram"), "r", encoding="utf-8") as f:
        svg_body = f.read()
    tree = block_diagram_utils._parse_block_diagram_svg_string(svg_body)
    root = tree.getroot()
    parent_map = block_diagram_utils._svg_build_parent_map(root)
    graph = (drawing or {}).get("graph")
    if graph is None:
        graph = block_diagram_utils._build_harness_network_graph_from_block_diagram(
            root, parent_map
        )

    # A system built only from buses has no harness wires, but still has segments.
    if not graph["segments"]:
        raise ValueError(
            "No harness wire segments found in the block diagram (class wire harness-wire with id)."
        )

    # A circuit end on a device connector with no cavity there (an imaginary
    # passthrough channel, say) is labelled "?" rather than left blank.
    for i, inst in enumerate(instances):
        if (inst.get("item_type") or "").strip() != "circuit":
            continue
        for side, end in (("from", "a"), ("to", "b")):
            if (inst.get(f"this_harness_{side}_device_refdes") or "").strip() and not (
                inst.get(f"print_name_at_end_{end}") or ""
            ).strip():
                inst = dict(inst, **{f"print_name_at_end_{end}": "?"})
        instances[i] = inst

    mcj_circuits = []
    overlay_instances = []
    if harnesses_only:
        instances = []
        overlay_instances = harness_overlay_instances(graph)
    for inst in instances:
        if (inst.get("multi_ch_junction_id") or "").strip() and (
            inst.get("item_type") or ""
        ).strip() == "circuit":
            mcj_circuits.append(inst)
        else:
            overlay_instances.append(inst)
    end_setbacks = (drawing or {}).get("end_setbacks") or {}
    if harnesses_only:
        for i, inst in enumerate(overlay_instances):
            given = (end_setbacks.get("harness") or {}).get(inst.get("harness"))
            if given:
                overlay_instances[i] = dict(inst, end_setbacks=given)
    if include_multi_ch_junction_overlays and not harnesses_only:
        given = end_setbacks.get("junction")
        overlay_instances.extend(
            dict(inst, end_setbacks=given) if given else inst
            for inst in multi_ch_junction_overlay_instances(graph)
        )
    if mcj_circuits:
        overlay_instances.extend(
            multi_ch_junction_circuit_overlay_instances(graph, mcj_circuits)
        )
    if not overlay_instances:
        return ""

    apply_overlay_route_filters(graph, overlay_instances)

    xs = [c["x"] for c in graph["nodes"].values()]
    ys = [c["y"] for c in graph["nodes"].values()]
    span = max(max(xs) - min(xs), max(ys) - min(ys)) if xs else 1.0
    span = max(span, 1.0)
    if drawing is not None:
        draw_style = drawing
    else:
        draw_style = svg_utils.trace_overlay_style(style)
    if draw_style.get("min_label_segment_length") is None:
        min_lab = max(15.0, span / 80.0)
        # Channel and circuit labels are long names, so they need twice the room.
        if not harnesses_only:
            min_lab *= 2
    else:
        min_lab = float(draw_style["min_label_segment_length"])

    _stroke_in = float(draw_style["stroke_width"])
    _spacing = float(draw_style["segment_spacing"])
    _label_font = float(draw_style["label_font_size"])
    if drawing is not None:
        _min_turn = float(drawing["min_turn_radius"])
    else:
        if harnesses_only:
            width_scale = HARNESS_TRACE_WIDTH_SCALE
        # Wider traces (harnesses, channels) turn as tightly as circuit traces.
        _min_turn = svg_utils._TRACE_MIN_TURN_RADIUS_SPACINGS * _spacing
        # Lane spacing grows with the trace width so neighbouring lanes never overlap.
        _stroke_in *= width_scale
        _spacing *= width_scale
        if harnesses_only:
            # Label boxes two trace widths tall,
            # unless the style sets a size. A label box is its font size plus a
            # 0.32x margin above and below.
            _label_font = draw_style.get("harness_label_font_size") or (
                2 * _stroke_in * 96 / 1.64
            )
    endpoint_contacts = {}
    paths_out = (drawing or {}).get("paths_out")
    if paths_out is not None:
        # trace_overlays works out nested lanes from every pass's paths first.
        paths_out["instances"] = overlay_instances
        paths_out["paths"] = {}
        svg_utils.draw_segments_across_paths(
            input_instances=overlay_instances,
            input_network_2D=graph,
            stroke_width=_stroke_in,
            segment_spacing=_spacing,
            paths_out=paths_out["paths"],
        )
        return ""
    layers = (drawing or {}).get("layers")
    markup = svg_utils.draw_segments_across_paths(
        input_instances=overlay_instances,
        input_network_2D=graph,
        stroke_width=_stroke_in,
        segment_spacing=_spacing,
        min_label_segment_length=min_lab,
        label_font_size=_label_font,
        trace_group_opacity=1,
        endpoint_contacts=endpoint_contacts,
        min_turn_radius=_min_turn,
        lane_layout=(drawing or {}).get("lane_layout"),
        end_labels_out=layers["end_labels"] if layers is not None else None,
        mid_labels_out=layers.get("mid_labels") if layers is not None else None,
        dots_out=layers.get("dots") if layers is not None else None,
    )
    from harnice.lists import signals_list

    passthroughs_by_refdes = {}
    seen_refdes = set()
    hop_ends = {}
    face_hop = {}
    sample_by_group = {}
    for inst in instances:
        if (inst.get("item_type") or "").strip() != "harness-channel":
            continue
        group = (inst.get("channel_group") or "").strip()
        inst_name = inst.get("instance_name") or ""
        if group and (
            group not in sample_by_group
            or (not sample_by_group[group].get("appearance") and inst.get("appearance"))
        ):
            sample_by_group[group] = inst
        for side in ("from", "to"):
            refdes = (inst.get(f"this_harness_{side}_device_refdes") or "").strip()
            connector = (inst.get(f"this_harness_{side}_device_connector_name") or "").strip()
            channel_id = (inst.get(f"this_harness_{side}_device_channel_id") or "").strip()
            if refdes and refdes not in seen_refdes:
                seen_refdes.add(refdes)
                signals_path = placed_signals_list_path(refdes)
                if signals_path:
                    found = signals_list.passthrough_channels(signals_path)
                    if found:
                        passthroughs_by_refdes[refdes] = found
            if not group or not refdes or not connector or not channel_id:
                continue
            hop_ends.setdefault((group, refdes, channel_id), set()).add(connector)
            face_hop.setdefault((group, refdes, channel_id, connector), inst_name)

    nodes = graph["nodes"]
    chunks = []
    for (group, refdes, channel_id), connectors in sorted(
        hop_ends.items(),
        key=lambda item: f"passthrough-{item[0][1]}.{item[0][2]}:{item[0][0]}",
    ):
        faces = (passthroughs_by_refdes.get(refdes) or {}).get(channel_id) or {}
        if len(faces) == 2:
            face_ids = signals_list.ordered_passthrough_faces(faces.keys())
        elif channel_id.startswith("imaginary-") and len(connectors) == 2:
            face_ids = signals_list.ordered_passthrough_faces(connectors)
        else:
            continue
        if len(face_ids) != 2:
            continue
        face_a, face_b = face_ids
        if face_a not in connectors or face_b not in connectors:
            continue
        node_a = f"{refdes}.{face_a}"
        node_b = f"{refdes}.{face_b}"
        if node_a not in nodes or node_b not in nodes or node_a == node_b:
            continue
        if (
            abs(float(nodes[node_a]["x"]) - float(nodes[node_b]["x"])) < 1e-9
            and abs(float(nodes[node_a]["y"]) - float(nodes[node_b]["y"])) < 1e-9
        ):
            continue
        inst_a = face_hop.get((group, refdes, channel_id, face_a), "")
        inst_b = face_hop.get((group, refdes, channel_id, face_b), "")
        hit_a = _self_hop_endpoint(endpoint_contacts, inst_a, node_a, channel_id)
        if hit_a is None:
            raw_a = (endpoint_contacts.get(inst_a) or {}).get(node_a)
            hit_a = raw_a if isinstance(raw_a, dict) and "x" in raw_a else None
        hit_b = _self_hop_endpoint(endpoint_contacts, inst_b, node_b, channel_id)
        if hit_b is None:
            raw_b = (endpoint_contacts.get(inst_b) or {}).get(node_b)
            hit_b = raw_b if isinstance(raw_b, dict) and "x" in raw_b else None
        contact_a = hit_a or {"x": float(nodes[node_a]["x"]), "y": float(nodes[node_a]["y"])}
        contact_b = hit_b or {"x": float(nodes[node_b]["x"]), "y": float(nodes[node_b]["y"])}
        if contact_a.get("departs") is True and contact_b.get("departs") is False:
            contact_a, contact_b = contact_b, contact_a
        ax, ay = float(contact_a["x"]), float(contact_a["y"])
        bx, by = float(contact_b["x"]), float(contact_b["y"])
        if abs(ax - bx) < 1e-9 and abs(ay - by) < 1e-9:
            continue
        dx, dy = bx - ax, by - ay
        if abs(dx) < 1e-12 and abs(dy) < 1e-12:
            chord = 0.0
        else:
            chord = (-math.degrees(math.atan2(dy, dx))) % 360.0
        trace_group = []
        points = [
            {"x": ax, "y": -ay, "tangent": contact_a.get("tangent", chord)},
            {"x": bx, "y": -by, "tangent": contact_b.get("tangent", chord)},
        ]
        # Run on to where each trace starts, when that is past its contact.
        for contact, first in ((contact_a, True), (contact_b, False)):
            drawn = contact.get("drawn")
            if drawn and drawn.get("set_back"):
                # A trace set back from the connector: the crossing runs to
                # where it now starts, along its direction there.
                point = {"x": drawn["x"], "y": -drawn["y"], "tangent": drawn["tangent"]}
                points[0 if first else -1] = point
            elif drawn and math.hypot(drawn["x"] - contact["x"], drawn["y"] - contact["y"]) > 1e-9:
                point = {"x": drawn["x"], "y": -drawn["y"], "tangent": contact["tangent"]}
                points = [point] + points if first else points + [point]
        svg_utils.draw_styled_path(
            points,
            _stroke_in,
            svg_utils._resolved_trace_appearance(sample_by_group[group], {}),
            trace_group,
        )
        # Opacity lives on the stroke so Analyze can still show/hide the group.
        # Perpstripe overlays already set stroke-dasharray. A second one is not
        # well-formed SVG, and the next build cannot parse the diagram.
        dashed = []
        for el in trace_group:
            if "stroke-dasharray=" in el:
                if "stroke-opacity=" in el:
                    dashed.append(el)
                else:
                    dashed.append(
                        el.replace("<path ", '<path stroke-opacity="0.6" ', 1).replace(
                            "<line ", '<line stroke-opacity="0.6" ', 1
                        )
                    )
            else:
                dashed.append(
                    el.replace(
                        "<path ",
                        '<path stroke-dasharray="3 2" stroke-opacity="0.6" ',
                        1,
                    ).replace(
                        "<line ",
                        '<line stroke-dasharray="3 2" stroke-opacity="0.6" ',
                        1,
                    )
                )
        trace_group = dashed
        chunks.append(
            svg_utils._trace_group_open_tag(
                {"instance_name": f"passthrough-{refdes}.{channel_id}:{group}"},
                1,
            )
            + "\n"
            + "\n".join(trace_group)
            + "\n</g>"
        )
    crossing = "\n".join(chunk for chunk in chunks if chunk)
    if not crossing:
        return markup
    if layers is not None:
        layers["crossings"].append(crossing)
        return markup
    if not markup:
        return crossing
    # Before the harness traces: their label boxes must paint over this stroke.
    return crossing + "\n" + markup


def apply_block_diagram_trace_overlays(svg_text, style=None):
    """Replace channel, circuit and harness traces in a block-diagram SVG string."""
    instance_rows = instances.read()
    channel_instances = []
    circuit_instances = []
    for instance in instance_rows:
        if instance.get("item_type") == "harness-channel":
            channel_instances.append(instance)
        elif instance.get("item_type") == "circuit":
            circuit_instances.append(instance)
    channel_overlay = block_diagram_harness_overlay_markup(
        channel_instances,
        include_multi_ch_junction_overlays=True,
        style=style,
        width_scale=CHANNEL_TRACE_WIDTH_SCALE,
    )
    circuit_overlay = block_diagram_harness_overlay_markup(
        circuit_instances,
        include_multi_ch_junction_overlays=False,
        style=style,
    )
    harness_overlay = block_diagram_harness_overlay_markup(
        [], style=style, harnesses_only=True
    )
    return block_diagram_utils.replace_block_diagram_applied_traces(
        svg_text, channel_overlay, circuit_overlay, harness_overlay
    )


def connector_of_channel(key):
    """
    Use this when a system build needs the connector id for one channel endpoint.

    Connector id for a channel endpoint.

    **Args:**
    - `key` (tuple): `(device_refdes, channel_id)` or
      `(device_refdes, channel_id, repeat_channel_id)` when that channel has
      two endpoints.

    **Returns:**
    - `str`: The ``connector_id`` for that endpoint.

    **Raises:**
    - `ValueError`: If the connector is not found for the given channel.
    """
    if not isinstance(key, (tuple, list)) or len(key) < 2:
        raise ValueError(
            f"connector_of_channel key must be (device_refdes, channel_id) or "
            f"(device_refdes, channel_id, repeat_channel_id); got {key!r}"
        )
    refdes, channel_id = key[0], key[1]
    repeat = key[2] if len(key) > 2 else ""

    signals_path = placed_signals_list_path(refdes)
    if not signals_path:
        raise ValueError(
            f"No signals list / ICD for {refdes!r} under instance_data/device "
            f"or instance_data/system"
        )
    from harnice.lists import signals_list

    return signals_list.connector_id_of_channel(
        channel_id, signals_path, repeat_channel_id=repeat
    )


def find_connector_with_no_circuit(connector_list, circuits_list):
    """
    Use this when a system build should stop if a connector has no circuit.

    Validates that all connectors have associated circuits.

    Checks each connector in the connector list to ensure it has at least one
    corresponding circuit in the circuits list. Skips connectors whose
    ``mating_harness_refdes`` is ``<unmated>`` or contains ``"unconnected"``. Raises an
    error if any connector lacks a circuit.

    **Args:**
    - `connector_list` (list): List of connector dictionaries from the system connector list
        (columns include ``device_refdes``, ``device_connector``, ``mating_harness_refdes``, …).
    - `circuits_list` (list): List of circuit dictionaries from the circuits list.

    **Raises:**
    - `ValueError`: If a connector is found that has no associated circuits. The error
        message suggests checking the channel map and channel compatibility.
    """
    for connector in connector_list:
        device_refdes = connector.get("device_refdes", "").strip()
        connector_name = connector.get("device_connector", "").strip()

        # skip if either key is missing
        if not device_refdes or not connector_name:
            continue

        h_ref = connector.get("mating_harness_refdes", "").strip()
        # skip unmated connectors and "unconnected" harnesses
        if h_ref == UNMATED_HARNESS_REFDES or "unconnected" in h_ref:
            continue

        found_match = False
        for circuit in circuits_list:
            from_device_refdes = circuit.get("harness_from_refdes", "").strip()
            from_connector_name = circuit.get("harness_from_connector_name", "").strip()
            to_device_refdes = circuit.get("harness_to_refdes", "").strip()
            to_connector_name = circuit.get("harness_to_connector_name", "").strip()

            if (
                from_device_refdes == device_refdes
                and from_connector_name == connector_name
            ) or (
                to_device_refdes == device_refdes
                and to_connector_name == connector_name
            ):
                found_match = True
                break

        if not found_match:
            cli.warn(
                f"Connector '{connector_name}' of device '{device_refdes}' does not contain any circuits. Check if it was mapped in the channel map. If n, check channel compatibility."
            )


class HarnessDesignError(ValueError):
    """
    Raised by ``verify_harness_conductors_against_circuits_list()`` when a harness design
    does not match the system.

    ``err.harness_refdes`` is the harness that was checked. ``err.problems`` is a list of
    dicts, one per problem, each with a ``"kind"`` and a ``"message"``. The kinds are:

    - ``"harness_has_no_conductors"``: the post harness instances file has no conductors
      for this harness (no design imported, or the list was not rebuilt).
    - ``"system_has_no_circuits"``: the system has no circuits on this harness.
    - ``"connector_has_no_harness_connector_name"``: a device connector on this harness
      has no harness connector name in the block diagram.
    - ``"connector_missing_from_harness"``: the system names a harness connector that the
      harness design does not have.
    - ``"connector_missing_from_system"``: the harness design has a connector that the
      system does not name.
    - ``"circuit_end_has_no_cavity"``: a circuit ends on a device connector with no cavity.
    - ``"circuit_end_has_no_harness_connector_name"``: a circuit ends on a device connector
      that has no harness connector name in the block diagram.
    - ``"circuit_has_no_conductor"``: no conductor joins the two harness cavities a circuit
      needs.

    The message has one line per problem, after a line naming the harness.
    """

    def __init__(self, harness_refdes, problems):
        self.harness_refdes = harness_refdes
        self.problems = problems
        super().__init__(
            f"Harness design {harness_refdes} does not match the system:\n  "
            + "\n  ".join(problem["message"] for problem in problems)
        )


def verify_harness_conductors_against_circuits_list(harness_refdes, post_harness_instances):
    """
    Use this when a system build should stop if one imported harness design's conductors do not satisfy the circuits required by the parent system.

    Checks one harness using only the post harness instances file, so it checks the same
    data that later system outputs read. Rebuild that list first in the build
    instructions, because the automatic rebuild only runs after they finish. Read it
    once and pass the rows to each call, so the file is not re-read for every harness:

    ```python
    post_harness_instances.rebuild()
    post_harness_instances = fileio.read_tsv("post harness instances")
    for bom_row in fileio.read_tsv("bom"):
        if bom_row.get("harness") == "TRUE" and bom_row.get("design_exists") == "TRUE":
            system_utils.verify_harness_conductors_against_circuits_list(
                bom_row["device_refdes"], post_harness_instances
            )
    ```

    Only four kinds of row are used, all with ``harness`` equal to ``harness_refdes``:

    - **System rows** (the system's own rows, unchanged): ``circuit`` rows and
      ``device_connector`` rows.
    - **Harness rows** (the harness design's rows, with names prefixed with
      ``{harness_refdes}.``, for example ``TEST-2.P0``): ``conductor`` rows and
      ``harness_connector`` rows. They are only in the list when "Design exists" is
      ticked on the harness, which is why the loop above checks ``design_exists``.

    Two things are checked:

    - **Connector names.** The system's ``device_connector`` rows on this harness name
      the harness connector that mates there (``harness_side_connector_id``). That set of
      names must be exactly the same as the harness rows' ``harness_connector`` names. Which
      device each connector mates with is not compared.
    - **Circuits.** Every system ``circuit`` row on this harness must be carried by a
      harness row ``conductor``. Each circuit end (``node_at_end_a`` / ``node_at_end_b``, such
      as ``SNK-0.J1.2``) is turned into a harness connector name and cavity through the
      ``device_connector`` rows (``SNK-0.J1.2`` becomes ``P0`` cavity ``2``). A conductor
      whose two ends (such as ``TEST-2.P0.2``) are those same two points, in either order,
      carries the circuit. A circuit with a blank cavity on either end always fails.
      Extra conductors that carry no circuit are allowed.

    Every problem in this harness (connector name mismatches and circuits no conductor
    carries) is collected before raising, so one error lists them all for this harness.
    To report every harness instead of stopping at the first that fails, wrap each call
    in ``try`` inside the loop.

    **Args:**
    - `harness_refdes` (str): Reference designator of the harness to check, such as ``"TEST-2"``.
    - `post_harness_instances` (list): Rows of the post harness instances file, as returned
      by ``fileio.read_tsv("post harness instances")``. They are not changed.

    **Raises:**
    - `HarnessDesignError`: If anything is wrong. It is a ``ValueError``. Its message has
      one line per problem, and ``err.problems`` lists each problem as a dict with a
      ``"kind"`` and a ``"message"``, so build instructions can accept some kinds and
      still fail on the rest. The kinds are listed on ``HarnessDesignError``.
    """
    prefix = f"{harness_refdes}."
    system_circuit_rows = []
    system_connector_rows = []
    harness_conductor_rows = []
    harness_connector_rows = []
    mpn = ""
    for row in post_harness_instances:
        instance_name = row.get("instance_name") or ""
        item_type = row.get("item_type")
        if item_type == "harness" and instance_name == harness_refdes:
            mpn = (row.get("mpn") or "").strip()
        if (row.get("harness") or "").strip() != harness_refdes:
            continue
        if instance_name.startswith(prefix):
            if item_type == "conductor":
                harness_conductor_rows.append(row)
            elif item_type == "harness_connector":
                harness_connector_rows.append(row)
        elif item_type == "circuit":
            system_circuit_rows.append(row)
        elif item_type == "device_connector":
            system_connector_rows.append(row)

    if not harness_conductor_rows:
        raise HarnessDesignError(
            harness_refdes,
            [
                {
                    "kind": "harness_has_no_conductors",
                    "message": (
                        f"No conductors were found in the post-harness instances file for harness {mpn} in "
                        f"position {harness_refdes}. Check that the design exists, contains circuits, and that "
                        "post_harness_instances.rebuild() ran first."
                    ),
                }
            ],
        )
    if not system_circuit_rows:
        raise HarnessDesignError(
            harness_refdes,
            [
                {
                    "kind": "system_has_no_circuits",
                    "message": f"This system defines no circuit rows for harness {mpn} in position {harness_refdes}.",
                }
            ],
        )

    problems = []

    # --- Connector names: system rows and harness rows must list exactly the same ones ---
    connector_name_by_device_connector = {}
    system_connector_names = set()
    for row in system_connector_rows:
        device_refdes = (row.get("device_side_refdes") or "").strip()
        device_connector = (row.get("device_side_connector_id") or "").strip()
        name = (row.get("harness_side_connector_id") or "").strip()
        if not name:
            problems.append(
                {
                    "kind": "connector_has_no_harness_connector_name",
                    "message": (
                        f"Device connector {device_refdes}.{device_connector} on harness {harness_refdes} "
                        "has no harness connector name in the block diagram"
                    ),
                }
            )
            continue
        connector_name_by_device_connector[(device_refdes, device_connector)] = name
        system_connector_names.add(name)

    harness_connector_names = {
        row["instance_name"][len(prefix):] for row in harness_connector_rows
    }

    for name in sorted(system_connector_names - harness_connector_names):
        problems.append(
            {
                "kind": "connector_missing_from_harness",
                "message": f"Connector {name} is in the system but not in the harness design",
            }
        )
    for name in sorted(harness_connector_names - system_connector_names):
        problems.append(
            {
                "kind": "connector_missing_from_system",
                "message": f"Connector {name} is in the harness design but not in the system",
            }
        )

    # --- Circuits: each needs a conductor between the same two connector cavities ---

    # Every pair of harness connector cavities that some conductor joins. A conductor end
    # looks like "TEST-2.P0.2": harness prefix, then connector "P0", then cavity "2".
    # Each pair is stored as a frozenset so the order of the two ends does not matter:
    # P0.2-to-P6B.2 and P6B.2-to-P0.2 are the same connection.
    connected_cavity_pairs = set()
    for conductor_row in harness_conductor_rows:
        end_a = (conductor_row.get("node_at_end_a") or "")[len(prefix):]
        end_b = (conductor_row.get("node_at_end_b") or "")[len(prefix):]
        end_a_connector, _, end_a_cavity = end_a.rpartition(".")
        end_b_connector, _, end_b_cavity = end_b.rpartition(".")
        connected_cavity_pairs.add(
            frozenset([(end_a_connector, end_a_cavity), (end_b_connector, end_b_cavity)])
        )

    def split_circuit_end(circuit_end):
        """Split a circuit end such as "SNK-0.J1.2" into ("SNK-0", "J1", "2").

        The cavity comes back blank when the end has none, such as "X-6.B.".
        """
        device_and_connector, _, cavity = circuit_end.rpartition(".")
        device_refdes, _, device_connector = device_and_connector.rpartition(".")
        return device_refdes, device_connector, cavity

    for circuit_row in system_circuit_rows:
        # Each circuit end is a device connector cavity, such as "SNK-0.J1.2".
        end_a = (circuit_row.get("node_at_end_a") or "").strip()
        end_b = (circuit_row.get("node_at_end_b") or "").strip()
        end_a_device, end_a_device_connector, end_a_cavity = split_circuit_end(end_a)
        end_b_device, end_b_device_connector, end_b_cavity = split_circuit_end(end_b)

        # The harness connector that plugs into each device connector, such as
        # SNK-0.J1 -> P0. Blank when the system names no harness connector there.
        end_a_harness_connector = connector_name_by_device_connector.get(
            (end_a_device, end_a_device_connector), ""
        )
        end_b_harness_connector = connector_name_by_device_connector.get(
            (end_b_device, end_b_device_connector), ""
        )

        # Report the first thing that stops this circuit from being carried.
        problem_kind = ""
        problem = ""
        if not end_a_cavity:
            problem_kind = "circuit_end_has_no_cavity"
            problem = f"{end_a_device}.{end_a_device_connector} has no cavity"
        elif not end_b_cavity:
            problem_kind = "circuit_end_has_no_cavity"
            problem = f"{end_b_device}.{end_b_device_connector} has no cavity"
        elif not end_a_harness_connector:
            problem_kind = "circuit_end_has_no_harness_connector_name"
            problem = (
                f"{end_a_device}.{end_a_device_connector} has no harness connector name in the block diagram"
            )
        elif not end_b_harness_connector:
            problem_kind = "circuit_end_has_no_harness_connector_name"
            problem = (
                f"{end_b_device}.{end_b_device_connector} has no harness connector name in the block diagram"
            )
        else:
            # Both ends map to harness cavities. Some conductor must join exactly these two.
            circuit_cavity_pair = frozenset(
                [(end_a_harness_connector, end_a_cavity), (end_b_harness_connector, end_b_cavity)]
            )
            if circuit_cavity_pair not in connected_cavity_pairs:
                problem_kind = "circuit_has_no_conductor"
                problem = (
                    f"no conductor connects {end_a_harness_connector}.{end_a_cavity} "
                    f"to {end_b_harness_connector}.{end_b_cavity}"
                )

        if problem:
            problems.append(
                {
                    "kind": problem_kind,
                    "message": f"Circuit {circuit_row.get('circuit_id')} ({end_a} to {end_b}): {problem}",
                }
            )

    if problems:
        raise HarnessDesignError(harness_refdes, problems)


def import_bom_harness(row, update_instances_file=True):
    """
    Use this when one harness BOM row should be pulled into ``instance_data`` and the instances file.

    A harness is only pulled when ``design_exists`` is ``TRUE``. Only its
    ``instances.json`` is copied, and the old copy is replaced. Otherwise it is
    added to the instances file from the BOM row alone, and any
    ``instance_data/harness/{refdes}`` left from an earlier build is removed, so
    it is not checked against the circuits list.

    **Args:**
    - `row` (dict): A system BOM row with ``harness`` set to ``TRUE``.
    - `update_instances_file` (bool): Also add the harness to the instances file.
    """
    refdes = row.get("device_refdes")
    destination_directory = os.path.join(
        fileio.dirpath("instance_data"), "harness", refdes
    )
    fields = {
        "mfg": row.get("MFG"),
        "mpn": row.get("MPN"),
        "item_type": "harness",
        "lib_repo": row.get("lib_repo"),
        "lib_subpath": row.get("lib_subpath"),
        "lib_rev_used_here": row.get("rev"),
    }
    if (row.get("design_exists") or "").strip().upper() != "TRUE":
        if os.path.isdir(destination_directory):
            shutil.rmtree(destination_directory)
        if update_instances_file:
            instances.new_instance(refdes, fields)
        return
    library_utils.pull(
        {"instance_name": refdes, **fields, "device_configuration": ""},
        update_instances_file=update_instances_file,
        destination_directory=destination_directory,
        include_filenames=("instances.json",),
        replace_destination=True,
    )


def _import_bom_devices(update_instances_file=True):
    """
    Pull every BOM device, subsystem, or harness into ``instance_data`` and optionally the instances file.

    Devices with ``build.py`` are built via ``device.build()``.
    A harness is only pulled when its BOM row has ``design_exists`` set to ``TRUE``.
    Otherwise it is added to the instances file from its BOM row alone, and any
    ``instance_data/harness/{refdes}`` left from an earlier build is removed, so it is
    not checked against the circuits list.
    A subsystem import also copies that system's channel map to
    ``instance_data/system/{refdes}/maps/channels.tsv``. That file is the
    source of truth for ``channel_map.flatten()``.
    Called from ``system.build()`` after the BOM is exported from the block diagram.
    """

    def bom_item_type(row):
        if (row.get("harness") or "").strip().upper() == "TRUE":
            return "harness"
        if (row.get("system") or "").strip().upper() == "TRUE":
            return "system"
        return "device"

    def evaluate_device_symbol_fstrings(refdes, namespace):
        """Store this device's symbol text while its build namespace is live.

        Does not modify the symbol file. The consuming system's diagram write
        happens later.
        """
        refdes = (refdes or "").strip().strip("?")
        results = {}
        _device_symbol_fstring_results[refdes] = results
        if not refdes:
            return results
        path = fileio.path("block diagram symbol")
        if not path or not os.path.isfile(path):
            return results
        try:
            tree = block_diagram_utils._parse_block_diagram_svg_file(path)
        except (OSError, ET.ParseError) as exc:
            cli.warn(f"{refdes}: could not read symbol text ({type(exc).__name__}: {exc})")
            return results
        ns = _symbol_fstring_namespace(namespace, refdes)
        root = tree.getroot()
        parent_map = {c: p for p in root.iter() for c in list(p)}
        parent_map[root] = None
        local = block_diagram_utils._svg_local_tag
        for node in root.iter():
            if local(node.tag) != "text":
                continue
            if is_under_system_diagram_primitive(node, parent_map):
                continue
            template = symbol_text_template(node)
            if "\\n" not in template and not ("{" in template and "}" in template):
                continue
            results[template] = eval_symbol_fstring(template, ns)
        return results

    bom_rows = fileio.read_tsv("bom")
    instance_data_root = fileio.dirpath("instance_data")

    for row in bom_rows:
        item_type = bom_item_type(row)
        if item_type == "harness":
            import_bom_harness(row, update_instances_file=update_instances_file)
            continue
        destination_directory = os.path.join(
            instance_data_root, item_type, row.get("device_refdes")
        )

        # The BOM holds the configuration answers as JSON text. The instances
        # file stores them as an object.
        configuration = ""
        configuration_text = (row.get("configuration") or "").strip()
        if configuration_text:
            try:
                configuration = json.loads(configuration_text)
            except json.JSONDecodeError as err:
                raise ValueError(
                    f"{row.get('device_refdes')}: the configuration column of the BOM "
                    f"is not valid JSON ({err}): {configuration_text}"
                ) from None

        library_utils.pull(
            {
                "instance_name": row.get("device_refdes"),
                "mfg": row.get("MFG"),
                "mpn": row.get("MPN"),
                "item_type": item_type,
                "lib_repo": row.get("lib_repo"),
                "lib_subpath": row.get("lib_subpath"),
                "lib_rev_used_here": row.get("rev"),
                "device_configuration": configuration,
            },
            update_instances_file=update_instances_file,
            destination_directory=destination_directory,
        )

    # Build each BOM device, then evaluate its symbol text in that build's namespace.
    clear_device_symbol_fstring_results()
    saved_cwd = os.getcwd()
    saved_pn = getattr(state, "pn", None)
    saved_rev = getattr(state, "rev", None)
    saved_project_type = getattr(state, "project_type", None)
    saved_file_structure = getattr(state, "file_structure", None)
    saved_harness = getattr(state, "harness", None)

    for row in bom_rows:
        if bom_item_type(row) != "device":
            continue

        refdes = row.get("device_refdes")
        if not refdes:
            continue

        dest_dir = os.path.join(instance_data_root, "device", refdes)
        if not os.path.isdir(dest_dir):
            continue

        bi_path = os.path.join(dest_dir, "build.py")
        configuration = {}
        config_text = (row.get("configuration") or "").strip()
        if config_text:
            try:
                configuration = json.loads(config_text)
            except json.JSONDecodeError as e:
                raise ValueError(
                    f"BOM configuration for {refdes} is not valid JSON: {e}"
                ) from e
            if not isinstance(configuration, dict):
                raise ValueError(
                    f"BOM configuration for {refdes} must be a JSON object, got "
                    f"{type(configuration).__name__}: {config_text!r}"
                )

        try:
            os.chdir(dest_dir)
            state.set_pn(refdes)
            state.set_rev(None)
            state.set_project_type("device")
            state.set_file_structure(device.file_structure())
            merged = {**device._default_configuration_from_setup(), **configuration}
            script_ns = None
            if os.path.isfile(bi_path):
                try:
                    script_ns = device.build(verbose=False, configuration=configuration)
                except Exception as e:
                    cli.warn(
                        f"device {refdes} build failed, continuing "
                        f"({type(e).__name__}: {e})"
                    )
            if not isinstance(script_ns, dict):
                script_ns = build_sandbox.public_globals()
                try:
                    script_ns["configuration"] = device.coerce_configuration(merged)
                except ValueError as e:
                    cli.warn(
                        f"device {refdes} configuration could not be read, continuing "
                        f"({e})"
                    )
                    script_ns["configuration"] = merged
            else:
                script_ns.setdefault("configuration", merged)
            try:
                evaluate_device_symbol_fstrings(refdes, script_ns)
            except Exception as e:
                cli.warn(
                    f"device {refdes} symbol text failed, continuing "
                    f"({type(e).__name__}: {e})"
                )
        finally:
            os.chdir(saved_cwd)
            if saved_pn is not None:
                state.set_pn(saved_pn)
            if saved_rev is not None:
                state.set_rev(saved_rev)
            if saved_project_type is not None:
                state.set_project_type(saved_project_type)
            if saved_file_structure is not None:
                state.set_file_structure(saved_file_structure)
            if saved_harness is not None:
                state.set_harness(saved_harness)


def _write_device_3d_positions_to_instances_file():
    """
    Write each device's and subsystem's 3D position into the instances file.

    Writes ``3d_translate`` ``{x, y, z, alpha, beta, gamma}`` on every
    ``device`` and ``system`` instance that has a body. The pose is in the system frame:
    inches and ZYX Euler degrees, the same pose ``assembly.step`` uses, with
    fasten mates solved. A device with no ``body.step`` is left blank.

    ``system.build()`` calls this right after ``_import_bom_devices`` adds the
    device rows, before the build instructions run.
    """
    from harnice.utils import physical_assembly

    poses = physical_assembly.device_poses()
    with instances._one_write():
        for instance in instances.read():
            if instance.get("item_type") not in ("device", "system"):
                continue
            pose = poses.get(instance.get("instance_name"))
            if pose:
                instances.modify(
                    instance.get("instance_name"), {"3d_translate": pose}
                )


def create_instances_from_circuits_list():
    """
    Use this when a system build needs connector, cavity, channel, and circuit instances created from the circuits list.

    Creates connector, cavity, channel, and circuit instances from the circuits list.

    Intended to be called from system build instructions (after ``circuits_list.new()``).
    BOM devices/harnesses are imported earlier in ``system.build()`` via
    ``_import_bom_devices``.

    For each circuit, it creates:

    - Connector instances (at both ends, with MPN lookup from system connector list)
    - Connector cavity instances (at both ends)
    - Circuit instance. ``print_name`` is
      ``{signal}_of_{from_device}.{from_ch}<->{to_device}.{to_ch}``;
      ``print_name_at_end_a`` / ``print_name_at_end_b`` are the from/to cavities.
    - Channel instances. ``print_name`` is
      ``{from_device}.{from_ch} <-> {to_device}.{to_ch}``;
      ``print_name_at_end_a`` / ``print_name_at_end_b`` are the mapped device
      channel IDs.
    - Harness-channel instances use the same ``print_name``, but end labels are
      the hop-local channel IDs (``harness_from_channel_id`` /
      ``harness_to_channel_id``) so a passthrough hop shows that passthrough
      channel, not the far-end device channel.
    - Harness-channel instance names are ``{harness}-{harness_chain_index}:channel-…``

    Connector nodes (and parenting connectors to them) are created later when
    the harness is imported via ``import_harness_from_harnice_system``.

    After processing all circuits, the function updates device connector instances with
    device-side and harness-side connector information from the system connector list.
    """
    connectors_list = list(fileio.read_tsv("system connector list"))
    circuits = circuits_list.read()

    with instances._one_write():
        for circuit in circuits:
            from_side_device = circuit.get("from_side_device_refdes") or ""
            from_side_ch = circuit.get("from_side_device_chname") or ""
            to_side_device = circuit.get("to_side_device_refdes") or ""
            to_side_ch = circuit.get("to_side_device_chname") or ""
            circuit_print_name = (
                f"{circuit.get('from_signal') or ''}_of_"
                f"{from_side_device}.{from_side_ch}<->{to_side_device}.{to_side_ch}"
            )
            channel_print_name = (
                f"{from_side_device}.{from_side_ch} <-> {to_side_device}.{to_side_ch}"
            )

            from_connector_key = (
                f"{circuit.get('harness_from_refdes')}.{circuit.get('harness_from_connector_name')}"
            )
            from_cavity = f"{from_connector_key}.{circuit.get('harness_from_cavity')}"

            # Look up device connector MPN and asserted harness connector name
            from_connector_mpn = ""
            from_harness_side_connector_id = ""
            for connector in connectors_list:
                if connector.get("device_refdes") == circuit.get(
                    "harness_from_refdes"
                ) and connector.get("device_connector") == circuit.get(
                    "harness_from_connector_name"
                ):
                    from_connector_mpn = connector.get("device_connector_mpn")
                    from_harness_side_connector_id = connector.get(
                        "mating_harness_asserted_connector_name"
                    ) or ""
                    break

            # from device connector
            instances.new_instance(
                f"{from_connector_key}.conn",
                {
                    "harness": circuit.get("harness"),
                    "item_type": "device_connector",
                    "location_type": "node",
                    "connector_group": from_connector_key,
                    "parent_csys_instance_name": f"{from_connector_key}.node",
                    "parent_csys_outputcsys_name": "origin",
                    "device_side_refdes": circuit.get("harness_from_refdes"),
                    "device_side_connector_id": circuit.get("harness_from_connector_name"),
                    "device_side_connector_mpn": from_connector_mpn,
                    "harness_side_connector_id": from_harness_side_connector_id,
                },
                ignore_duplicates=True,
            )

            # from connector cavity
            instances.new_instance(
                from_cavity,
                {
                    "harness": circuit.get("harness"),
                    "item_type": "device_connector_cavity",
                    "location_type": "node",
                    "connector_group": from_connector_key,
                    "circuit_id": circuit.get("circuit_id"),
                    "circuit_port_number": 0,
                },
                ignore_duplicates=True,
            )

            is_mcj = bool((circuit.get("multi_ch_junction_id") or "").strip())
            to_connector_key = (
                f"{circuit.get('harness_to_refdes')}.{circuit.get('harness_to_connector_name')}"
            )
            to_cavity = (
                f"{to_side_device}.{to_side_ch}"
                if is_mcj
                else f"{to_connector_key}.{circuit.get('harness_to_cavity')}"
            )

            if not is_mcj:
                # Look up device connector MPN and asserted harness connector name
                to_connector_mpn = ""
                to_harness_side_connector_id = ""
                for connector in connectors_list:
                    if connector.get("device_refdes") == circuit.get(
                        "harness_to_refdes"
                    ) and connector.get("device_connector") == circuit.get(
                        "harness_to_connector_name"
                    ):
                        to_connector_mpn = connector.get("device_connector_mpn")
                        to_harness_side_connector_id = connector.get(
                            "mating_harness_asserted_connector_name"
                        ) or ""
                        break

                # to device connector
                instances.new_instance(
                    f"{to_connector_key}.conn",
                    {
                        "harness": circuit.get("harness"),
                        "item_type": "device_connector",
                        "location_type": "node",
                        "connector_group": to_connector_key,
                        "device_side_refdes": circuit.get("harness_to_refdes"),
                        "device_side_connector_id": circuit.get("harness_to_connector_name"),
                        "device_side_connector_mpn": to_connector_mpn,
                        "harness_side_connector_id": to_harness_side_connector_id,
                    },
                    ignore_duplicates=True,
                )

                # to connector cavity
                instances.new_instance(
                    to_cavity,
                    {
                        "harness": circuit.get("harness"),
                        "item_type": "device_connector_cavity",
                        "location_type": "node",
                        "connector_group": to_connector_key,
                        "circuit_id": circuit.get("circuit_id"),
                        "circuit_port_number": 1,
                    },
                    ignore_duplicates=True,
                )

            circuit_instance = {
                "harness": circuit.get("harness"),
                "item_type": "circuit",
                "print_name": circuit_print_name,
                "print_name_at_end_a": circuit.get("harness_from_cavity") or "",
                "print_name_at_end_b": circuit.get("harness_to_cavity") or "",
                "node_at_end_a": from_cavity,
                "node_at_end_b": to_cavity,
                "channel_group": f"channel-{circuit.get('from_side_device_refdes')}.{circuit.get('from_side_device_chname')}-{circuit.get('to_side_device_refdes')}.{circuit.get('to_side_device_chname')}",
                "circuit_id": circuit.get("circuit_id"),
                "device_side_from_cavity": circuit.get("harness_from_cavity"),
                "device_side_to_cavity": circuit.get("harness_to_cavity"),
                "this_harness_from_device_refdes": circuit.get("harness_from_refdes"),
                "this_harness_from_device_channel_id": circuit.get("harness_from_channel_id"),
                "this_harness_from_device_connector_name": circuit.get(
                    "harness_from_connector_name"
                ),
                "this_harness_to_device_refdes": circuit.get("harness_to_refdes"),
                "this_harness_to_device_channel_id": circuit.get("harness_to_channel_id"),
                "this_harness_to_device_connector_name": circuit.get(
                    "harness_to_connector_name"
                ),
                "this_channel_from_device_refdes": circuit.get(
                    "from_side_device_refdes"
                ),
                "this_channel_from_device_channel_id": circuit.get(
                    "from_side_device_chname"
                ),
                "this_channel_to_device_refdes": circuit.get("to_side_device_refdes"),
                "this_channel_to_device_channel_id": circuit.get(
                    "to_side_device_chname"
                ),
                "this_channel_from_channel_type": circuit.get("from_channel_type"),
                "this_channel_to_channel_type": circuit.get("to_channel_type"),
                "signal_of_channel_type": circuit.get("from_signal"),
            }
            if is_mcj:
                circuit_instance["multi_ch_junction_id"] = circuit.get(
                    "multi_ch_junction_id"
                )
                circuit_instance["from_node_id"] = from_connector_key

            # add circuit
            instances.new_instance(
                f"circuit-{circuit.get('circuit_id')}",
                circuit_instance,
                ignore_duplicates=True,
            )

            # --- add channel
            instances.new_instance(
                f"channel-{circuit.get('from_side_device_refdes')}.{circuit.get('from_side_device_chname')}-"
                f"{circuit.get('to_side_device_refdes')}.{circuit.get('to_side_device_chname')}",
                {
                    "item_type": "channel",
                    "print_name": channel_print_name,
                    "print_name_at_end_a": from_side_ch,
                    "print_name_at_end_b": to_side_ch,
                    "node_at_end_a": f"{from_side_device}.{from_side_ch}",
                    "node_at_end_b": f"{to_side_device}.{to_side_ch}",
                    "channel_group": (
                        f"channel-{circuit.get('from_side_device_refdes')}.{circuit.get('from_side_device_chname')}-"
                        f"{circuit.get('to_side_device_refdes')}.{circuit.get('to_side_device_chname')}"
                    ),
                    "location_type": "segment",
                    "this_channel_from_device_refdes": circuit.get(
                        "from_side_device_refdes"
                    ),
                    "this_channel_from_device_channel_id": circuit.get(
                        "from_side_device_chname"
                    ),
                    "this_channel_to_device_refdes": circuit.get("to_side_device_refdes"),
                    "this_channel_to_device_channel_id": circuit.get(
                        "to_side_device_chname"
                    ),
                    "this_channel_from_channel_type": circuit.get("from_channel_type"),
                    "this_channel_to_channel_type": circuit.get("to_channel_type"),
                },
                ignore_duplicates=True,
            )

            # One harness-channel per circuit row; index disambiguates repeated harness names in chain_of_harnesses.
            # MCJ circuits terminate on the junction, not a device connector — skip harness-channel
            # so the channel overlay does not try to route to a missing MCJ node.
            harness = (circuit.get("harness") or "").strip()
            harness_chain_index_raw = circuit.get("harness_chain_index")
            if (
                not is_mcj
                and harness
                and harness_chain_index_raw is not None
                and str(harness_chain_index_raw).strip() != ""
            ):
                harness_chain_index = int(harness_chain_index_raw)
                channel_suffix = (
                    f"{circuit.get('from_side_device_refdes')}.{circuit.get('from_side_device_chname')}-"
                    f"{circuit.get('to_side_device_refdes')}.{circuit.get('to_side_device_chname')}"
                )
                instances.new_instance(
                    f"{harness}-{harness_chain_index}:channel-{channel_suffix}",
                    {
                        "harness": harness,
                        "harness_chain_index": harness_chain_index,
                        "item_type": "harness-channel",
                        "print_name": channel_print_name,
                        "print_name_at_end_a": circuit.get("harness_from_channel_id") or "",
                        "print_name_at_end_b": circuit.get("harness_to_channel_id") or "",
                        "node_at_end_a": (
                            f"{circuit.get('harness_from_refdes') or ''}."
                            f"{circuit.get('harness_from_channel_id') or ''}"
                        ),
                        "node_at_end_b": (
                            f"{circuit.get('harness_to_refdes') or ''}."
                            f"{circuit.get('harness_to_channel_id') or ''}"
                        ),
                        "channel_group": f"channel-{channel_suffix}",
                        "location_type": "segment",
                        "this_harness_from_device_refdes": circuit.get("harness_from_refdes"),
                        "this_harness_from_device_channel_id": circuit.get(
                            "harness_from_channel_id"
                        ),
                        "this_harness_from_device_connector_name": circuit.get(
                            "harness_from_connector_name"
                        ),
                        "this_harness_to_device_refdes": circuit.get("harness_to_refdes"),
                        "this_harness_to_device_channel_id": circuit.get("harness_to_channel_id"),
                        "this_harness_to_device_connector_name": circuit.get(
                            "harness_to_connector_name"
                        ),
                        "this_channel_from_device_refdes": circuit.get(
                            "from_side_device_refdes"
                        ),
                        "this_channel_from_device_channel_id": circuit.get(
                            "from_side_device_chname"
                        ),
                        "this_channel_to_device_refdes": circuit.get(
                            "to_side_device_refdes"
                        ),
                        "this_channel_to_device_channel_id": circuit.get(
                            "to_side_device_chname"
                        ),
                        "this_channel_from_channel_type": circuit.get("from_channel_type"),
                        "this_channel_to_channel_type": circuit.get("to_channel_type"),
                    },
                    ignore_duplicates=True,
                )

        # Post-process: Update all device connector instances with device-side and harness-side info
        for connector in connectors_list:
            try:
                instances.modify(
                    f"{connector.get('device_refdes')}.{connector.get('device_connector')}.conn",
                    {
                        "device_side_refdes": connector.get("device_refdes"),
                        "device_side_connector_id": connector.get("device_connector"),
                        "device_side_connector_mpn": connector.get("device_connector_mpn"),
                        "harness_side_connector_id": connector.get(
                            "mating_harness_asserted_connector_name"
                        )
                        or "",
                    },
                )
            except ValueError:
                # Skip if device connector instance doesn't exist (may not have been created if no circuits)
                pass

    counts = {}
    for instance in instances.read():
        item_type = instance.get("item_type")
        counts[item_type] = counts.get(item_type, 0) + 1
    print(
        "Harnice: instances file now has "
        f"{counts.get('circuit', 0)} circuits, "
        f"{counts.get('channel', 0)} channels, "
        f"{counts.get('harness-channel', 0)} harness channels, "
        f"{counts.get('device_connector', 0)} device connectors, and "
        f"{counts.get('device_connector_cavity', 0)} cavities"
    )


def import_harness_from_harnice_system(
    system_pn,
    system_rev,
    system_lib_repo,
    system_lib_subpath,
    target_harness,
):
    """
    Use this when a harness that comes from a system needs that system's instances for one harness refdes.

    Import harness instances from a system revision's instances file for one harness.

    Resolves the system revision folder from ``fileio.path("repository locations")`` as
    ``{local_path}/{system_lib_subpath}/{system_pn}/rev{system_rev}``,
    then reads ``fileio.path("instances")`` from that folder,
    sets ``state.harness`` to ``target_harness``, and copies every instance whose
    ``harness`` column matches into the current harness instances file. Circuit
    instances are imported as conductors (same fields,
    ``item_type`` set to ``conductor``). ``print_name``, ``print_name_at_end_a``,
    ``print_name_at_end_b``, and ``appearance`` are copied exactly from the circuit,
    as are cable recommendations (``mpn``, ``lib_repo``, ``lib_subpath``,
    ``cable_group``, ``cable_identifier``). Device connector instances are imported
    as harness connectors (same fields, ``item_type`` set to ``harness_connector``,
    keyed by ``harness_side_connector_id``), parented to a matching ``node`` instance
    (``{harness_side_connector_id}.node``) created for each. Device connector
    cavities are renamed from
    ``{device}.{device_connector}.{cavity}`` to
    ``{harness_side_connector_id}.{cavity}``. Print names are set at creation:
    harness connectors use the connector group, cavities use ``cavity {id}``,
    and nodes use the instance name. Then seeds a node for each connector group
    via ``instances.seed_connector_nodes()``.

    **Args:**
    - `system_pn` (str): Part number of the system whose harness you are importing.
    - `system_rev` (str): System revision label as used in folder/file names (e.g. ``"rev1"``).
    - `system_lib_repo` (str): Library repository URL as listed in ``repository_locations.csv``.
    - `system_lib_subpath` (str): Path from that library root to the system PN folder.
      Empty string if the PN folder sits directly under the library root.
    - `target_harness` (str): Harness reference designator to import.

    **Raises:**
    - `FileNotFoundError`: If the system instances file file does not exist.
    - `ValueError`: If required arguments are missing, if ``system_lib_repo`` is
      not in ``repository_locations.csv``, if no connectors/circuits exist for
      ``target_harness``, or if a mating connector on that harness is unnamed.
    """
    system_pn = (system_pn or "").strip()
    system_rev = (system_rev or "").strip()
    system_lib_repo = (system_lib_repo or "").strip()
    system_lib_subpath = (system_lib_subpath or "").strip()
    target_harness = (target_harness or "").strip()
    if not system_pn or not system_rev:
        raise ValueError("system_pn and system_rev are required")
    if not system_lib_repo:
        raise ValueError("system_lib_repo is required")
    if not target_harness:
        raise ValueError("target_harness is required")

    rev_suffix = system_rev
    if len(rev_suffix) >= 3 and rev_suffix[:3].lower() == "rev":
        rev_suffix = rev_suffix[3:].lstrip()
    path_to_system_rev = os.path.join(
        library_utils.get_local_path(system_lib_repo),
        system_lib_subpath,
        system_pn,
        fileio.revision_folder_name(rev_suffix),
    )
    path_to_system_instances_file = os.path.join(
        path_to_system_rev, "instances.json"
    )
    try:
        system_instances_file_data = instances.read_file(
            path_to_system_instances_file
        )
    except FileNotFoundError:
        raise FileNotFoundError(
            f"System instances file not found: {path_to_system_instances_file}"
        ) from None
    instance_fields = (
        list(system_instances_file_data[0]) if system_instances_file_data else []
    )

    state.set_harness(target_harness)

    # Rows already tagged with this harness, and the subset import can copy
    # (connectors, cavities, circuits). Other item types are skipped later.
    matching = [
        row
        for row in system_instances_file_data
        if (row.get("harness") or "").strip() == target_harness
    ]
    useful = [
        row
        for row in matching
        if row.get("item_type")
        in ("device_connector", "device_connector_cavity", "circuit")
    ]

    # If those rows are missing, explain why before copying anything.
    if not useful:
        parts = []
        if not system_instances_file_data:
            parts.append(
                f"System instances file is empty ({path_to_system_instances_file}). "
                f"Build {system_pn}-{system_rev} first."
            )
        elif "harness" in instance_fields:
            present = []
            for row in system_instances_file_data:
                value = (row.get("harness") or "").strip()
                if value and value not in present:
                    present.append(value)
            if matching and not useful:
                # Harness name matched, but only skipped types (e.g. harness-channel).
                parts.append(
                    f"{system_pn}-{system_rev} has instances for harness "
                    f"{target_harness!r}, but none are connectors, cavities, or "
                    f"circuits."
                )
            elif present:
                # Wrong harness name, or this harness was never written onto instances.
                listed = ", ".join(repr(name) for name in present)
                parts.append(
                    f"No instances have harness={target_harness!r}. "
                    f"Harnesses in {system_pn}-{system_rev}: {listed}."
                    "(Were there channels mapped in the system through this harness?)"
                )
            else:
                # Column exists but every value is blank — system was not built
                # far enough to assign circuits to a harness.
                parts.append(
                    f"Every instance in {system_pn}-{system_rev} has a blank "
                    f"harness column. Map channels and rebuild the system so "
                    f"circuits exist for {target_harness!r}."
                )

        # Connector list is the source of mating names. Check whether this
        # harness is mated there, and whether those mates were named.
        connector_path = os.path.join(
            path_to_system_rev,
            "lists",
            "connectors.tsv",
        )
        connectors = []
        if os.path.isfile(connector_path):
            with open(connector_path, newline="", encoding="utf-8") as f:
                connectors = list(csv.DictReader(f, delimiter="\t"))
        on_harness = [
            row
            for row in connectors
            if (row.get("mating_harness_refdes") or "").strip() == target_harness
        ]
        if connectors and not on_harness:
            parts.append(
                f"The system connector list has no connectors mated to "
                f"{target_harness!r}."
            )
        else:
            unnamed = [
                f"{row.get('device_refdes')}.{row.get('device_connector')}"
                for row in on_harness
                if not (
                    row.get("mating_harness_asserted_connector_name") or ""
                ).strip()
            ]
            if unnamed:
                parts.append(
                    f"These connectors on {target_harness!r} have no asserted "
                    f"mating name: {', '.join(unnamed)}. Name them on the "
                    f"system block diagram, then rebuild the system."
                )

        if parts:
            raise ValueError(" ".join(parts))

    unnamed_connectors = []
    for instance in system_instances_file_data:
        if instance.get("harness") != target_harness:
            continue
        if instance.get("item_type") != "device_connector":
            continue
        if instance.get("harness_side_connector_id") in ["", None]:
            unnamed_connectors.append(
                f"{instance.get('device_side_refdes')}."
                f"{instance.get('device_side_connector_id')}"
            )
    if unnamed_connectors:
        raise ValueError(
            f"These connectors on {target_harness!r} in {system_pn}-{system_rev} "
            f"have no asserted mating name: {', '.join(unnamed_connectors)}. "
            f"Name them on the system block diagram, then rebuild the system."
        )

    for instance in system_instances_file_data:

        if instance.get("harness") != target_harness:
            continue

        # turn circuits into conductors
        if instance.get("item_type") == "circuit":
            circuit_id = instance.get("circuit_id")

            # find the harness-side connector name of the from and to ends of the circuit
            from_side_connector_name = ""
            to_side_connector_name = ""
            for instance2 in system_instances_file_data:
                if instance2.get("harness") != target_harness:
                    continue
                if instance2.get("item_type") != "device_connector":
                    continue
                if (
                    instance2.get("device_side_refdes")
                    == instance.get("this_harness_from_device_refdes")
                    and instance2.get("device_side_connector_id")
                    == instance.get("this_harness_from_device_connector_name")
                ):
                    from_side_connector_name = instance2.get(
                        "harness_side_connector_id"
                    )
                if (
                    instance2.get("device_side_refdes")
                    == instance.get("this_harness_to_device_refdes")
                    and instance2.get("device_side_connector_id")
                    == instance.get("this_harness_to_device_connector_name")
                ):
                    to_side_connector_name = instance2.get(
                        "harness_side_connector_id"
                    )

            instances.new_instance(
                f"conductor-{circuit_id}",
                {
                    "harness": instance.get("harness"),
                    "item_type": "conductor",
                    "location_type": "segment",
                    "print_name": instance.get("print_name") or "",
                    "print_name_at_end_a": instance.get("print_name_at_end_a") or "",
                    "print_name_at_end_b": instance.get("print_name_at_end_b") or "",
                    "appearance": instance.get("appearance") or "",
                    "mpn": instance.get("mpn") or "",
                    "lib_repo": instance.get("lib_repo") or "",
                    "lib_subpath": instance.get("lib_subpath") or "",
                    "cable_group": instance.get("cable_group"),
                    "cable_identifier": instance.get("cable_identifier"),
                    "channel_group": instance.get("channel_group"),
                    "circuit_id": circuit_id,
                    "node_at_end_a": f"{from_side_connector_name}.{instance.get('device_side_from_cavity')}",
                    "node_at_end_b": f"{to_side_connector_name}.{instance.get('device_side_to_cavity')}",
                    "this_harness_from_device_refdes": instance.get(
                        "this_harness_from_device_refdes"
                    ),
                    "this_harness_from_device_channel_id": instance.get(
                        "this_harness_from_device_channel_id"
                    ),
                    "this_harness_from_device_connector_name": instance.get(
                        "this_harness_from_device_connector_name"
                    ),
                    "this_harness_to_device_refdes": instance.get(
                        "this_harness_to_device_refdes"
                    ),
                    "this_harness_to_device_channel_id": instance.get(
                        "this_harness_to_device_channel_id"
                    ),
                    "this_harness_to_device_connector_name": instance.get(
                        "this_harness_to_device_connector_name"
                    ),
                    "this_channel_from_device_refdes": instance.get(
                        "this_channel_from_device_refdes"
                    ),
                    "this_channel_from_device_channel_id": instance.get(
                        "this_channel_from_device_channel_id"
                    ),
                    "this_channel_to_device_refdes": instance.get(
                        "this_channel_to_device_refdes"
                    ),
                    "this_channel_to_device_channel_id": instance.get(
                        "this_channel_to_device_channel_id"
                    ),
                    "this_channel_from_channel_type": instance.get(
                        "this_channel_from_channel_type"
                    ),
                    "this_channel_to_channel_type": instance.get(
                        "this_channel_to_channel_type"
                    ),
                    "signal_of_channel_type": instance.get("signal_of_channel_type"),
                },
            )
        elif instance.get("item_type") == "device_connector":
            harness_side_connector_id = instance.get("harness_side_connector_id")

            instances.new_instance(
                harness_side_connector_id,
                {
                    "harness": instance.get("harness"),
                    "item_type": "harness_connector",
                    "location_type": instance.get("location_type"),
                    "connector_group": harness_side_connector_id,
                    "parent_csys_instance_name": f"{harness_side_connector_id}.node",
                    "parent_csys_outputcsys_name": "origin",
                    "print_name": harness_side_connector_id,
                    "device_side_refdes": instance.get("device_side_refdes"),
                    "device_side_connector_id": instance.get(
                        "device_side_connector_id"
                    ),
                    "device_side_connector_mpn": instance.get(
                        "device_side_connector_mpn"
                    ),
                    "harness_side_connector_id": harness_side_connector_id,
                },
            )
            instances.new_instance(
                f"{harness_side_connector_id}.node",
                {
                    "harness": instance.get("harness"),
                    "item_type": "node",
                    "location_type": "node",
                    "connector_group": harness_side_connector_id,
                    "print_name": f"{harness_side_connector_id}.node",
                },
                ignore_duplicates=True,
            )
        elif instance.get("item_type") == "device_connector_cavity":
            device_connector_group = instance.get("connector_group") or ""
            harness_side_connector_id = ""
            for instance2 in system_instances_file_data:
                if instance2.get("harness") != target_harness:
                    continue
                if instance2.get("item_type") != "device_connector":
                    continue
                if instance2.get("connector_group") == device_connector_group:
                    harness_side_connector_id = instance2.get(
                        "harness_side_connector_id"
                    )
                    break
            if harness_side_connector_id in ["", None]:
                raise ValueError(
                    f"Harness mating connector for cavity "
                    f"'{instance.get('instance_name')}' "
                    f"(connector group '{device_connector_group}') is not named in "
                    f"target {target_harness} of the controlling system ({system_pn}). "
                    f"Please assign it a name so that the harness's orientation is "
                    f"understood when it is connected in the context of this system."
                )

            instance_name = instance.get("instance_name") or ""
            if device_connector_group and instance_name.startswith(
                f"{device_connector_group}."
            ):
                cavity = instance_name[len(device_connector_group) + 1 :]
            else:
                cavity = instance_name.rsplit(".", 1)[-1]

            instances.new_instance(
                f"{harness_side_connector_id}.{cavity}",
                {
                    "harness": instance.get("harness"),
                    "item_type": "device_connector_cavity",
                    "location_type": instance.get("location_type"),
                    "connector_group": harness_side_connector_id,
                    "circuit_id": instance.get("circuit_id"),
                    "circuit_port_number": instance.get("circuit_port_number"),
                    "print_name": f"cavity {cavity}",
                },
            )
        elif instance.get("item_type") == "harness-channel":
            continue
        else:
            instances.new_instance(instance.get("instance_name"), instance)

    instances.seed_connector_nodes()


def svg_element_visible_text(el):
    """Visible character data of a ``text`` node. Tspan lines are joined with newlines."""
    if el is None:
        return ""
    local = block_diagram_utils._svg_local_tag
    tspans = [c for c in list(el) if local(c.tag) == "tspan"]
    if tspans:
        lines = []
        for tspan in tspans:
            if "data-line" in tspan.attrib:
                lines.append(tspan.get("data-line") or "")
            else:
                line = "".join(tspan.itertext())
                if line == "\u00a0":
                    line = ""
                lines.append(line)
        return "\n".join(lines)
    return "".join(el.itertext()).strip()


def is_under_system_diagram_primitive(el, parent_map):
    """True when ``el`` is nested inside a ``.system-diagram-primitive`` group."""
    cur = el
    while cur is not None:
        classes = (cur.get("class") or "").split()
        if "system-diagram-primitive" in classes:
            return True
        cur = parent_map.get(cur)
    return False


# template -> evaluated string, captured while each device build namespace is live.
_device_symbol_fstring_results = {}


def clear_device_symbol_fstring_results():
    """Drop symbol f-string results from an earlier system build in this process."""
    _device_symbol_fstring_results.clear()


def symbol_text_template(node):
    """F-string source for one symbol text node.

    ``data-text`` when present, otherwise the visible characters.
    """
    raw = node.get("data-text")
    if raw is not None:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = raw
        if isinstance(parsed, str):
            return parsed
    return svg_element_visible_text(node)


def eval_symbol_fstring(template, namespace):
    """
    Evaluate ``template`` as a Python f-string in ``namespace``, without ``eval``.

    Symbol text comes from library files, so it is never run as Python. The
    f-string is parsed with ``ast.parse`` and only these parts are evaluated:

    - text, numbers, ``True``, ``False``, ``None``, lists, tuples, and dicts
    - names in ``namespace`` that hold plain data (text, numbers, booleans,
      ``None``, and lists, tuples, and dicts of those); modules, functions,
      and other objects are not reachable
    - ``+ - * / // % **``, unary ``-`` / ``+`` / ``not``, comparisons,
      ``and`` / ``or``, ``x if cond else y``, indexing, and slicing
    - the functions in ``functions`` and the methods in ``methods`` below
    - f-string conversions (``!r``, ``!s``) and format specs (``:.2f``)

    Any other attribute, any name starting with ``_``, keyword arguments, and
    comprehensions are refused. Results are capped so a template cannot hang
    or fill memory.

    ``\\n`` in the text starts a new line, including inside an expression.
    ``\\\\n`` stays as the two characters ``\\n``. Text with no braces and no
    ``\\n`` is returned unchanged. A refused or failed expression is warned and
    left as the template so the diagram shows what could not be evaluated.
    """
    max_length = 10_000  # longest text, list, tuple, or dict any step may produce
    max_int_bits = 1_024
    max_depth = 50
    functions = {
        "abs": abs,
        "bool": bool,
        "float": float,
        "int": int,
        "len": len,
        "max": max,
        "min": min,
        "round": round,
        "sorted": sorted,
        "str": str,
        "sum": sum,
    }
    methods = {
        str: {
            "capitalize", "endswith", "join", "lower", "lstrip", "replace",
            "rstrip", "split", "startswith", "strip", "title", "upper",
        },
        dict: {"get", "items", "keys", "values"},
        list: {"count", "index"},
        tuple: {"count", "index"},
    }
    binary_ops = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b,
        ast.FloorDiv: lambda a, b: a // b,
        ast.Mod: lambda a, b: a % b,
        ast.Pow: lambda a, b: a**b,
    }
    compare_ops = {
        ast.Eq: lambda a, b: a == b,
        ast.NotEq: lambda a, b: a != b,
        ast.Lt: lambda a, b: a < b,
        ast.LtE: lambda a, b: a <= b,
        ast.Gt: lambda a, b: a > b,
        ast.GtE: lambda a, b: a >= b,
        ast.In: lambda a, b: a in b,
        ast.NotIn: lambda a, b: a not in b,
        ast.Is: lambda a, b: a is b,
        ast.IsNot: lambda a, b: a is not b,
    }

    def is_data(value, depth=0):
        if depth > max_depth:
            return False
        if value is None or type(value) in (str, int, float, bool):
            return True
        if type(value) in (list, tuple):
            return all(is_data(item, depth + 1) for item in value)
        if type(value) is dict:
            return all(
                is_data(key, depth + 1) and is_data(item, depth + 1)
                for key, item in value.items()
            )
        return False

    def capped(value):
        if type(value) is int and value.bit_length() > max_int_bits:
            raise ValueError(f"number is larger than {max_int_bits} bits")
        if type(value) in (str, list, tuple, dict) and len(value) > max_length:
            raise ValueError(f"result is longer than {max_length}")
        return value

    def size(value):
        return len(value) if type(value) in (str, list, tuple, dict) else 1

    def binary(node, left, right):
        op = type(node.op)
        if op not in binary_ops:
            raise ValueError(f"operator {op.__name__} is not allowed")
        if op is ast.Mod and type(left) is str:
            raise ValueError("% formatting of text is not allowed; use a format spec")
        if op is ast.Mult:
            for seq, count in ((left, right), (right, left)):
                if type(seq) in (str, list, tuple) and type(count) in (int, bool):
                    if len(seq) * max(count, 0) > max_length:
                        raise ValueError(f"result is longer than {max_length}")
        if op is ast.Pow and type(left) is int and type(right) is int and right > 0:
            if max(left.bit_length(), 1) * right > max_int_bits:
                raise ValueError(f"number is larger than {max_int_bits} bits")
        return binary_ops[op](left, right)

    def call(node, depth):
        if node.keywords:
            raise ValueError("keyword arguments are not allowed")
        args = []
        for arg in node.args:
            if isinstance(arg, ast.Starred):
                raise ValueError("*arguments are not allowed")
            args.append(evaluate(arg, depth + 1))
        func = node.func
        if isinstance(func, ast.Name):
            if func.id not in functions:
                raise ValueError(f"function {func.id!r} is not allowed")
            if func.id == "round" and len(args) > 1 and abs(args[1]) > 100:
                raise ValueError("round() digits must be between -100 and 100")
            return functions[func.id](*args)
        if isinstance(func, ast.Attribute):
            owner = evaluate(func.value, depth + 1)
            if func.attr not in methods.get(type(owner), ()):
                raise ValueError(
                    f"{type(owner).__name__}.{func.attr} is not allowed"
                )
            if func.attr == "join" and sum(size(item) for item in args[0]) + (
                len(owner) * len(args[0])
            ) > max_length:
                raise ValueError(f"result is longer than {max_length}")
            if func.attr == "replace" and len(args) >= 2:
                old, new = str(args[0]), str(args[1])
                hits = owner.count(old) if old else len(owner) + 1
                if len(owner) + hits * len(new) > max_length:
                    raise ValueError(f"result is longer than {max_length}")
            return getattr(owner, func.attr)(*args)
        raise ValueError("only plain function and method calls are allowed")

    def formatted(node, depth):
        value = evaluate(node.value, depth + 1)
        if node.conversion == ord("r"):
            value = repr(value)
        elif node.conversion in (ord("s"), ord("a")):
            value = str(value) if node.conversion == ord("s") else ascii(value)
        spec = evaluate(node.format_spec, depth + 1) if node.format_spec else ""
        if any(int(width) > max_length for width in re.findall(r"\d+", spec)):
            raise ValueError(f"format width is larger than {max_length}")
        return format(value, spec)

    def evaluate(node, depth=0):
        if depth > max_depth:
            raise ValueError("expression is nested too deeply")
        if isinstance(node, ast.Constant):
            if not is_data(node.value):
                raise ValueError(f"{type(node.value).__name__} values are not allowed")
            return node.value
        if isinstance(node, ast.JoinedStr):
            return capped("".join(
                part.value if isinstance(part, ast.Constant) else formatted(part, depth)
                for part in node.values
            ))
        if isinstance(node, ast.Name):
            if node.id.startswith("_") or node.id not in namespace:
                raise NameError(f"name {node.id!r} is not defined")
            value = namespace[node.id]
            if not is_data(value):
                raise ValueError(
                    f"{node.id!r} is a {type(value).__name__}; symbol text can only "
                    "read text, numbers, booleans, lists, and dicts"
                )
            return value
        if isinstance(node, (ast.List, ast.Tuple)):
            items = [evaluate(item, depth + 1) for item in node.elts]
            return capped(items if isinstance(node, ast.List) else tuple(items))
        if isinstance(node, ast.Dict):
            if any(key is None for key in node.keys):
                raise ValueError("**unpacking is not allowed")
            return capped({
                evaluate(key, depth + 1): evaluate(value, depth + 1)
                for key, value in zip(node.keys, node.values)
            })
        if isinstance(node, ast.BinOp):
            left = evaluate(node.left, depth + 1)
            right = evaluate(node.right, depth + 1)
            return capped(binary(node, left, right))
        if isinstance(node, ast.UnaryOp):
            operand = evaluate(node.operand, depth + 1)
            if isinstance(node.op, ast.USub):
                return -operand
            if isinstance(node.op, ast.UAdd):
                return +operand
            if isinstance(node.op, ast.Not):
                return not operand
            raise ValueError(f"operator {type(node.op).__name__} is not allowed")
        if isinstance(node, ast.BoolOp):
            value = None
            for item in node.values:
                value = evaluate(item, depth + 1)
                if isinstance(node.op, ast.And) and not value:
                    return value
                if isinstance(node.op, ast.Or) and value:
                    return value
            return value
        if isinstance(node, ast.Compare):
            left = evaluate(node.left, depth + 1)
            for op, right_node in zip(node.ops, node.comparators):
                right = evaluate(right_node, depth + 1)
                if not compare_ops[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            if evaluate(node.test, depth + 1):
                return evaluate(node.body, depth + 1)
            return evaluate(node.orelse, depth + 1)
        if isinstance(node, ast.Subscript):
            owner = evaluate(node.value, depth + 1)
            return owner[evaluate(node.slice, depth + 1)]
        if isinstance(node, ast.Slice):
            return slice(
                *(evaluate(part, depth + 1) if part else None
                  for part in (node.lower, node.upper, node.step))
            )
        if isinstance(node, ast.Call):
            return capped(call(node, depth))
        if isinstance(node, ast.Attribute):
            raise ValueError(f"attribute {node.attr!r} is not allowed")
        raise ValueError(f"{type(node).__name__} is not allowed")

    template = "" if template is None else str(template)
    if "\\" in template:
        out = []
        i = 0
        n = len(template)
        while i < n:
            if template[i] == "\\" and i + 1 < n:
                nxt = template[i + 1]
                if nxt == "n":
                    out.append("\n")
                    i += 2
                    continue
                if nxt == "\\":
                    out.append("\\")
                    i += 2
                    continue
            out.append(template[i])
            i += 1
        template = "".join(out)
    if "{" not in template or "}" not in template:
        return template
    try:
        if len(template) > max_length:
            raise ValueError(f"symbol text is longer than {max_length}")
        value = evaluate(ast.parse("f" + repr(template), mode="eval").body)
    except Exception as exc:
        cli.warn(
            f"symbol text f-string failed ({type(exc).__name__}: {exc}): {template!r}"
        )
        return template
    if value is None:
        return ""
    return str(value)


def _symbol_fstring_namespace(namespace, refdes):
    ns = dict(namespace or {})
    if not isinstance(ns.get("configuration"), dict):
        ns["configuration"] = {}
    ns["refdes"] = refdes
    return ns


def _is_device_component_group(el):
    local = block_diagram_utils._svg_local_tag
    if el is None or local(el.tag) != "g":
        return False
    classes = set((el.get("class") or "").split())
    if "component" not in classes or "device" not in classes:
        return False
    gid = (el.get("id") or "").strip().strip("?")
    if not gid or gid.endswith("-contents-start") or gid.endswith("-contents-end"):
        return False
    return True


def apply_placed_symbol_fstrings(root_g):
    """
    Write evaluated f-strings onto text under a placed device or subsystem.

    Uses strings captured when that device was built, when present. Otherwise
    evaluates here with ``configuration`` from the placed ``<configuration>``
    child and ``refdes`` from the group id. Skips text inside an embedded
    system-diagram primitive.
    """

    def set_text(el, value):
        value = "" if value is None else str(value)
        local = block_diagram_utils._svg_local_tag
        if "\n" in value:
            if svg_element_visible_text(el) == value:
                return
            for child in list(el):
                if local(child.tag) == "tspan":
                    el.remove(child)
            el.text = None
            raw = (el.get("font-size") or "12").strip()
            i = 0
            while i < len(raw) and (raw[i].isdigit() or raw[i] == "."):
                i += 1
            try:
                size = float(raw[:i] or "12")
            except ValueError:
                size = 12.0
                i = 0
            unit = raw[i:].strip()
            dy_step = f"{size * 1.2:.4f}".rstrip("0").rstrip(".") + unit
            tag = el.tag if isinstance(el.tag, str) else ""
            if tag.startswith("{") and "}" in tag:
                tag = tag.split("}", 1)[0] + "}tspan"
            else:
                tag = "tspan"
            x = el.get("x") or "0"
            for index, line in enumerate(value.split("\n")):
                tspan = ET.Element(tag)
                tspan.set("x", x)
                tspan.set("dy", "0" if index == 0 else dy_step)
                tspan.text = line if line else "\u00a0"
                el.append(tspan)
            return
        if svg_element_visible_text(el) == value.strip():
            return
        tspans = [c for c in list(el) if local(c.tag) == "tspan"]
        if tspans:
            first = tspans[0]
            first.text = value
            first.tail = None
            if "data-line" in first.attrib:
                del first.attrib["data-line"]
            for extra in tspans[1:]:
                el.remove(extra)
            for sub in list(first):
                first.remove(sub)
            el.text = None
            return
        el.text = value
        for child in list(el):
            if local(child.tag) == "tspan":
                el.remove(child)

    def text_in_scope(node, parent_map):
        if is_under_system_diagram_primitive(node, parent_map):
            return False
        cur = parent_map.get(node)
        enclosing = None
        while cur is not None:
            if _is_device_component_group(cur):
                enclosing = cur
                break
            cur = parent_map.get(cur)
        if _is_device_component_group(root_g):
            return enclosing is root_g
        return enclosing is None

    local = block_diagram_utils._svg_local_tag
    refdes = block_diagram_utils.refdes_from_svg_id(root_g.get("id") or "")
    stored = _device_symbol_fstring_results.get(refdes) or {}
    config = {}
    for child in list(root_g):
        if local(child.tag) != "configuration":
            continue
        raw = "".join(child.itertext()).strip()
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {}
        config = parsed if isinstance(parsed, dict) else {}
        break
    fallback_ns = None

    parent_map = {c: p for p in root_g.iter() for c in list(p)}
    parent_map[root_g] = None
    for node in root_g.iter():
        if local(node.tag) != "text":
            continue
        if not text_in_scope(node, parent_map):
            continue
        template = symbol_text_template(node)
        if "\\n" not in template and not ("{" in template and "}" in template):
            continue
        if template in stored:
            value = stored[template]
        else:
            if fallback_ns is None:
                fallback_ns = _symbol_fstring_namespace(
                    {
                        **build_sandbox.public_globals(),
                        "configuration": config,
                    },
                    refdes,
                )
            value = eval_symbol_fstring(template, fallback_ns)
        value = "" if value is None else str(value)
        set_text(node, value)
        if "data-text" in node.attrib:
            node.set("data-text", json.dumps(value))


def apply_component_symbol_fstrings(root):
    """Evaluate symbol f-strings on each device component under ``root``."""
    local = block_diagram_utils._svg_local_tag
    for g in root.iter():
        if local(g.tag) != "g":
            continue
        if not _is_device_component_group(g):
            continue
        apply_placed_symbol_fstrings(g)

def apply_device_text_unmirror(device):
    """
    Keep symbol letters upright under a device flip.

    A flip is a negative scale on the device group. That scale mirrors every
    child, including text. Each label is wrapped in ``harnice-glyph`` whose
    scale is the device scale conjugated by the transforms between the device
    and the text, so a connector rotated 90° is countered with ``scale(1,-1)``
    in its own axes. The text's rotate center moves with its anchor.

    No-op when the device scale is not a mirror (including scale(-1,-1), which
    is a 180° turn). Running this again on the same tree leaves it unchanged.
    """
    _TRANSFORM_OP_RE = re.compile(r"(translate|rotate|scale|matrix)\(([^)]*)\)")
    _ROTATE_RE = re.compile(
        r"rotate\(\s*([^)\s,]+)(?:[\s,]+([^)\s,]+)[\s,]+([^)\s,]+))?\s*\)"
    )
    _TRANSLATE_RE = re.compile(r"translate\(\s*([^,\s]+)[\s,]+([^)]+)\)")


    def _has_class(el, name):
        return name in [part for part in (el.get("class") or "").split() if part]


    def _parse_transform_ops(transform):
        ops = []
        for match in _TRANSFORM_OP_RE.finditer(transform or ""):
            args = []
            for piece in re.split(r"[\s,]+", match.group(2).strip()):
                if not piece:
                    continue
                try:
                    args.append(float(piece))
                except ValueError:
                    args.append(float("nan"))
            ops.append((match.group(1), args))
        return ops


    def _rebase_rotate(transform, dx, dy):
        if not transform or (dx == 0 and dy == 0):
            return transform or ""

        def format_user_num(n):
            if not math.isfinite(n):
                return "0"
            rounded = round(float(n) * 1e6) / 1e6
            if abs(rounded) < 5e-7:
                return "0"
            text = f"{rounded:.6f}".rstrip("0").rstrip(".")
            if text in ("-0", ""):
                return "0"
            return text

        def repl(match):
            ang = match.group(1)
            try:
                cx = float(match.group(2)) if match.group(2) is not None else 0.0
            except ValueError:
                cx = 0.0
            try:
                cy = float(match.group(3)) if match.group(3) is not None else 0.0
            except ValueError:
                cy = 0.0
            x = cx + dx
            y = cy + dy
            if abs(x) < 1e-6 and abs(y) < 1e-6:
                return f"rotate({ang})"
            return f"rotate({ang} {format_user_num(x)} {format_user_num(y)})"

        return _ROTATE_RE.sub(repl, transform)


    def _translate_pair(transform):
        match = _TRANSLATE_RE.search(transform or "")
        if not match:
            return "0", "0", 0.0, 0.0
        ax = match.group(1).strip()
        ay = match.group(2).strip()
        try:
            axn = float(ax)
        except ValueError:
            axn = 0.0
        try:
            ayn = float(ay)
        except ValueError:
            ayn = 0.0
        if not math.isfinite(axn):
            axn = 0.0
        if not math.isfinite(ayn):
            ayn = 0.0
        return ax, ay, axn, ayn


    def _letter_wrap(text, parent_map):
        glyph = parent_map.get(text)
        if glyph is None or not _has_class(glyph, "harnice-glyph"):
            return None
        outer = parent_map.get(glyph)
        if outer is None or not _has_class(outer, "harnice-text"):
            return None
        return outer, glyph


    def _local_counter_scale(device, text, parent_map, dsx, dsy):
        """Device scale in the text's axes. Identity when the mirrors cancel."""

        def transform_linear(transform):
            # Rightmost operation applies first.
            a, b, c, d = 1.0, 0.0, 0.0, 1.0
            for name, args in reversed(_parse_transform_ops(transform)):
                if name == "translate":
                    continue
                if name == "scale":
                    na = args[0] if args and math.isfinite(args[0]) else 1.0
                    nd = args[1] if len(args) > 1 and math.isfinite(args[1]) else na
                    nb, nc = 0.0, 0.0
                elif name == "rotate":
                    angle = args[0] if args and math.isfinite(args[0]) else 0.0
                    rad = math.radians(angle)
                    cos = math.cos(rad)
                    sin = math.sin(rad)
                    na, nb, nc, nd = cos, sin, -sin, cos
                elif name == "matrix" and len(args) >= 4:
                    na, nb, nc, nd = args[0], args[1], args[2], args[3]
                else:
                    continue
                oa, ob, oc, od = a, b, c, d
                a = na * oa + nc * ob
                b = nb * oa + nd * ob
                c = na * oc + nc * od
                d = nb * oc + nd * od
            return (a, b, c, d)

        def multiply_linear(m1, m2):
            a1, b1, c1, d1 = m1
            a2, b2, c2, d2 = m2
            return (
                a1 * a2 + c1 * b2,
                b1 * a2 + d1 * b2,
                a1 * c2 + c1 * d2,
                b1 * c2 + d1 * d2,
            )

        def ancestor_linear():
            node = parent_map.get(text)
            if node is not None and _has_class(node, "harnice-glyph"):
                outer = parent_map.get(node)
                if outer is not None and _has_class(outer, "harnice-text"):
                    node = parent_map.get(outer)
                else:
                    node = outer
            acc = (1.0, 0.0, 0.0, 1.0)
            while node is not None and node is not device:
                acc = multiply_linear(transform_linear(node.get("transform")), acc)
                node = parent_map.get(node)
            return acc

        if dsx * dsy > 0:
            return 1, 1
        ancestor = ancestor_linear()
        device_scale = transform_linear(f"scale({dsx},{dsy})")
        combined = multiply_linear(device_scale, ancestor)
        det = combined[0] * combined[3] - combined[2] * combined[1]
        if not det < -1e-6:
            return 1, 1
        a, b, c, d = ancestor
        adjugate = a * d - c * b
        if abs(adjugate) < 1e-8:
            return dsx, dsy
        ia, ib, ic, id_ = d / adjugate, -b / adjugate, -c / adjugate, a / adjugate
        sa, sb, sc, sd = dsx * a, dsy * b, dsx * c, dsy * d
        out_a = ia * sa + ic * sb
        out_d = ib * sc + id_ * sd
        return (-1 if out_a < -1e-6 else 1), (-1 if out_d < -1e-6 else 1)


    def _remember_text_alignment(text):
        if text.get("data-harnice-text-anchor") is None:
            had = "text-anchor" in text.attrib
            text.set("data-harnice-text-anchor", text.get("text-anchor") if had else "start")
            text.set("data-harnice-text-anchor-set", "1" if had else "0")
        if text.get("data-harnice-dominant-baseline") is None:
            had = "dominant-baseline" in text.attrib
            text.set(
                "data-harnice-dominant-baseline",
                text.get("dominant-baseline") if had else "auto",
            )
            text.set("data-harnice-baseline-set", "1" if had else "0")


    def _set_tspan_x(text, value):
        local = block_diagram_utils._svg_local_tag
        for child in text.iter():
            if child is text or local(child.tag) != "tspan":
                continue
            if "x" in child.attrib:
                child.set("x", value)


    def _repair_wrapped_rotate(text, outer):
        def rotate_center_matches(transform, ax, ay):
            if abs(ax) < 1e-4 and abs(ay) < 1e-4:
                return False
            for match in _ROTATE_RE.finditer(transform or ""):
                try:
                    cx = float(match.group(2)) if match.group(2) is not None else 0.0
                    cy = float(match.group(3)) if match.group(3) is not None else 0.0
                except ValueError:
                    continue
                if abs(cx - ax) < 1e-4 and abs(cy - ay) < 1e-4:
                    return True
            return False

        _ax, _ay, axn, ayn = _translate_pair(outer.get("transform"))
        transform = text.get("transform")
        if not transform or not rotate_center_matches(transform, axn, ayn):
            return
        text.set("transform", _rebase_rotate(transform, -axn, -ayn))


    def _ensure_letter_wrap(text, parent_map):
        found = _letter_wrap(text, parent_map)
        if found:
            outer, glyph = found
            _repair_wrapped_rotate(text, outer)
            return glyph
        ax = text.get("x") if text.get("x") is not None else "0"
        ay = text.get("y") if text.get("y") is not None else "0"
        try:
            axn = float(ax)
        except ValueError:
            axn = 0.0
        try:
            ayn = float(ay)
        except ValueError:
            ayn = 0.0
        if not math.isfinite(axn):
            axn = 0.0
        if not math.isfinite(ayn):
            ayn = 0.0
        parent = parent_map.get(text)
        if parent is None:
            return None
        tag = text.tag if isinstance(text.tag, str) else ""
        gtag = tag.split("}", 1)[0] + "}g" if tag.startswith("{") and "}" in tag else "g"
        outer = ET.Element(gtag)
        outer.set("class", "harnice-text")
        outer.set("transform", f"translate({ax},{ay})")
        glyph = ET.Element(gtag)
        glyph.set("class", "harnice-glyph")
        glyph.set("transform", "scale(1,1)")
        index = list(parent).index(text)
        parent.remove(text)
        parent.insert(index, outer)
        outer.append(glyph)
        glyph.append(text)
        parent_map[outer] = parent
        parent_map[glyph] = outer
        parent_map[text] = glyph
        _remember_text_alignment(text)
        if text.get("transform"):
            text.set("transform", _rebase_rotate(text.get("transform"), -axn, -ayn))
        text.set("x", "0")
        text.set("y", "0")
        _set_tspan_x(text, "0")
        return glyph


    def _unwrap_letter(text, parent_map):
        found = _letter_wrap(text, parent_map)
        if not found:
            return
        outer, glyph = found
        _repair_wrapped_rotate(text, outer)
        ax, ay, axn, ayn = _translate_pair(outer.get("transform"))
        grand = parent_map.get(outer)
        if grand is None:
            return
        index = list(grand).index(outer)
        grand.remove(outer)
        grand.insert(index, text)
        parent_map[text] = grand
        parent_map.pop(outer, None)
        parent_map.pop(glyph, None)
        if text.get("transform"):
            updated = _rebase_rotate(text.get("transform"), axn, ayn)
            if updated:
                text.set("transform", updated)
            else:
                del text.attrib["transform"]
        text.set("x", ax)
        text.set("y", ay)
        _set_tspan_x(text, ax)
        anchor_set = text.get("data-harnice-text-anchor-set")
        if anchor_set == "1":
            text.set("text-anchor", text.get("data-harnice-text-anchor") or "start")
        elif anchor_set == "0" and "text-anchor" in text.attrib:
            del text.attrib["text-anchor"]
        baseline_set = text.get("data-harnice-baseline-set")
        if baseline_set == "1":
            text.set("dominant-baseline", text.get("data-harnice-dominant-baseline") or "auto")
        elif baseline_set == "0" and "dominant-baseline" in text.attrib:
            del text.attrib["dominant-baseline"]
        for key in (
            "data-harnice-text-anchor",
            "data-harnice-text-anchor-set",
            "data-harnice-dominant-baseline",
            "data-harnice-baseline-set",
        ):
            if key in text.attrib:
                del text.attrib[key]


    def _apply_mirrored_alignment(text, sx, sy):
        def effective_text_anchor(authored):
            anchor = authored or "start"
            if not sx < 0:
                return anchor
            if anchor == "start":
                return "end"
            if anchor == "end":
                return "start"
            return anchor

        def effective_baseline(authored):
            baseline = authored or "auto"
            if not sy < 0:
                return baseline
            if baseline in ("auto", "alphabetic"):
                return "hanging"
            if baseline == "hanging":
                return "alphabetic"
            return baseline

        _remember_text_alignment(text)
        text.set("text-anchor", effective_text_anchor(text.get("data-harnice-text-anchor")))
        baseline = effective_baseline(text.get("data-harnice-dominant-baseline"))
        if not baseline or baseline == "auto":
            if "dominant-baseline" in text.attrib:
                del text.attrib["dominant-baseline"]
        else:
            text.set("dominant-baseline", baseline)

    if device is None:
        return
    sx, sy = 1.0, 1.0
    for name, args in _parse_transform_ops(device.get("transform")):
        if name != "scale" or not args or not math.isfinite(args[0]):
            continue
        sx = args[0]
        sy = args[1] if len(args) > 1 and math.isfinite(args[1]) else sx
    dsx = -1 if sx < 0 else 1
    dsy = -1 if sy < 0 else 1
    if dsx * dsy > 0:
        return
    local = block_diagram_utils._svg_local_tag
    parent_map = block_diagram_utils._svg_build_parent_map(device)
    texts = []
    for el in device.iter():
        if local(el.tag) != "text":
            continue
        node = parent_map.get(el)
        under_defs = False
        while node is not None:
            if local(node.tag) == "defs":
                under_defs = True
                break
            node = parent_map.get(node)
        if not under_defs:
            texts.append(el)
    for text in texts:
        csx, csy = _local_counter_scale(device, text, parent_map, dsx, dsy)
        if csx == 1 and csy == 1:
            _unwrap_letter(text, parent_map)
            continue
        glyph = _ensure_letter_wrap(text, parent_map)
        if glyph is None:
            continue
        glyph.set("transform", f"scale({csx},{csy})")
        node = parent_map.get(text)
        connector = False
        while node is not None:
            if _has_class(node, "connector-glyph"):
                connector = True
                break
            node = parent_map.get(node)
        if connector:
            continue
        _apply_mirrored_alignment(text, csx, csy)


def refresh_block_diagram_placed_symbols(svg_text):
    """
    Replace each placed device/subsystem symbol's contents from
    ``instance_data/{type}/{refdes}/`` so library/instance edits are picked up on build.

    Preserves each placed root's transform, id, pull metadata, and ``<configuration>``.
    Subsystem symbols are demoted to graphics (nested components are not instances)
    and show the trace overlay picked in the subsystem's properties.
    Missing symbol files are skipped with a warning.

    Leaves the file text unchanged when a placed symbol already matches the
    instance source (ignoring editor-generated ids and formatting). When a
    symbol does change, only that contents-start inner markup is rewritten.

    A mirrored device gets letter un-mirror wrappers on the scratch copy before
    that compare, so the PDF keeps upright text and a second build does not
    rewrite the file. A connector-art label's pretty-printed newline is removed
    even when that is the only difference, so the letters stay on the jack center.
    """
    if not svg_text or not str(svg_text).strip():
        return svg_text

    def drop_connector_label_blank_lines(node):
        # xml:space="preserve" keeps a pretty-printer newline before the
        # tspan. On a diagram with no viewBox that newline is a line break,
        # so the letters sit about one em below the jack center. The
        # signature ignores whitespace, so the file has to be rewritten
        # when this is the only difference.
        local_tag = block_diagram_utils._svg_local_tag
        changed = False
        for text in node.iter():
            if local_tag(text.tag) != "text":
                continue
            if "connector-glyph-text" not in (text.get("class") or "").split():
                continue
            if text.text and not text.text.strip():
                text.text = None
                changed = True
            for child in list(text):
                if child.tail and not child.tail.strip():
                    child.tail = None
                    changed = True
        return changed

    def copy_matching_svg_ids(dest_parent, src_parent):
        """Copy dest ``id`` values onto matching src elements (pins, labels, geometry)."""

        def match_key(el):
            local = block_diagram_utils._svg_local_tag(el.tag)
            pin = (el.get("data-pin-name") or "").strip()
            if pin:
                return ("pin", pin)
            if local == "configuration":
                return ("configuration",)
            classes = tuple(sorted((el.get("class") or "").split()))
            geom = tuple(
                (k, block_diagram_utils._normalize_svg_attr_value(k, el.get(k)))
                for k in (
                    "cx",
                    "cy",
                    "r",
                    "x",
                    "y",
                    "x1",
                    "y1",
                    "x2",
                    "y2",
                    "width",
                    "height",
                    "d",
                    "points",
                    "transform",
                )
                if el.get(k) is not None
            )
            return ("geom", local, classes, geom)

        dest_by_key = {}
        dups = set()
        for el in dest_parent.iter():
            if el is dest_parent:
                continue
            key = match_key(el)
            if key in dest_by_key:
                dups.add(key)
            else:
                dest_by_key[key] = el
        for key in dups:
            dest_by_key.pop(key, None)
        used = set()
        for el in src_parent.iter():
            if el is src_parent:
                continue
            dest_el = dest_by_key.get(match_key(el))
            if dest_el is None or id(dest_el) in used:
                continue
            dest_id = (dest_el.get("id") or "").strip()
            if dest_id:
                el.set("id", dest_id)
                used.add(id(dest_el))

    def instance_symbol_svg_path(item_type, refdes, artifact_id=""):
        """
        Absolute path to a placed instance's symbol SVG under ``instance_data``.

        Devices use ``symbol.svg``. Subsystems (``item_type="system"``) resolve a
        ``subsystem_symbol`` macro SVG by ``artifact_id`` when given, otherwise the
        first available symbol file. Returns ``None`` when no file is found.
        """
        refdes = (refdes or "").strip()
        if not refdes or not item_type:
            return None
        inst_dir = os.path.join(fileio.dirpath("instance_data"), item_type, refdes)
        if not os.path.isdir(inst_dir):
            return None

        if item_type == "device":
            path = os.path.join(inst_dir, "symbol.svg")
            return path if os.path.isfile(path) else None

        if item_type == "system":
            from harnice.utils import system_symbol_utils

            symbols = system_symbol_utils.list_system_symbols_in_directory(inst_dir)
            aid = (artifact_id or "").strip()
            if aid:
                for row in symbols:
                    if row.get("artifact_id") == aid and row.get("path"):
                        return row["path"]
            for row in symbols:
                if row.get("path"):
                    return row["path"]
            flat = os.path.join(inst_dir, "symbol.svg")
            return flat if os.path.isfile(flat) else None

        return None

    def demote_subsystem_symbol_contents_to_primitives(placed_root):
        """
        Strip Harnice object semantics from nested graphics inside a subsystem symbol.

        Nested ``component`` groups, harness wires, mating taps, and ICD flags become
        plain drawing elements, and harness records are removed, so only the outer
        placed subsystem instance counts as a real BOM / connector object.
        """
        local = block_diagram_utils._svg_local_tag

        def strip_classes(el, drop):
            parts = [c for c in (el.get("class") or "").split() if c and c not in drop]
            if parts:
                el.set("class", " ".join(parts))
            elif "class" in el.attrib:
                del el.attrib["class"]

        for g in list(placed_root.iter()):
            if g is placed_root or local(g.tag) != "g":
                continue
            classes = (g.get("class") or "").split()
            if "component" not in classes:
                continue
            strip_classes(g, {"component", "device", "disconnect", "subsystem", "system"})
            for attr in (
                "lib_repo",
                "lib_subpath",
                "mpn",
                "rev",
                "artifact_id",
                "trace_overlay",
                "mfg",
                "MFG",
                "disconnect",
            ):
                if attr in g.attrib:
                    del g.attrib[attr]

        for line in placed_root.iter():
            if local(line.tag) != "line":
                continue
            classes = set((line.get("class") or "").split())
            if (
                "wire" not in classes
                and "harness-wire" not in classes
                and "harness-bus" not in classes
            ):
                continue
            strip_classes(line, {"wire", "harness-wire", "harness-bus"})
            for attr in ("data-from", "data-to", "data-refdes"):
                if attr in line.attrib:
                    del line.attrib[attr]

        # Harness records describe the subsystem's own harnesses, not this system's.
        for parent in list(placed_root.iter()):
            for child in list(parent):
                if local(child.tag) == "harness":
                    parent.remove(child)

        parent_map = {c: p for p in placed_root.iter() for c in list(p)}
        parent_map[placed_root] = None
        for c in placed_root.iter():
            if local(c.tag) != "circle":
                continue
            classes = set((c.get("class") or "").split())
            if "mating" in classes and "connector" in classes:
                strip_classes(c, {"mating", "connector"})
                continue
            if "connector" in classes and "mating" not in classes:
                if is_under_system_diagram_primitive(c, parent_map):
                    strip_classes(c, {"connector"})

        for el in placed_root.iter():
            classes = set((el.get("class") or "").split())
            if "external-interface-flag" not in classes:
                continue
            strip_classes(el, {"external-interface-flag"})
            for attr in ("data-mating-pos", "data-conn-id"):
                if attr in el.attrib:
                    del el.attrib[attr]

    tree = block_diagram_utils._parse_block_diagram_svg_string(svg_text)
    root = tree.getroot()
    # Compare what the file will hold, not leftover editor state.
    block_diagram_utils.canonicalize_svg_tree(root)
    parent_map = block_diagram_utils._svg_build_parent_map(root)
    local = block_diagram_utils._svg_local_tag
    result = svg_text
    updated = 0

    for el in list(root.iter()):
        if local(el.tag) != "g":
            continue
        parent = parent_map.get(el)
        if parent is None or (parent.get("id") or "") not in block_diagram_utils._SVG_DEVICES_PARENT_GROUP_IDS:
            continue
        kind = _component_kind(el.get("class"))
        if not kind:
            continue
        if el.get("data-harnice-gui-temp-place") == "1":
            continue

        refdes = block_diagram_utils._refdes_from_device_group(el)
        if not refdes:
            continue

        item_type = {
            "device": "device",
            "subsystem": "system",
        }.get(kind)
        artifact_id = (el.get("artifact_id") or "").strip()
        symbol_path = instance_symbol_svg_path(item_type, refdes, artifact_id)
        if not symbol_path:
            cli.warn(
                f"skipping symbol refresh for {refdes}: no symbol SVG under "
                f"instance_data/{item_type}/{refdes}/"
            )
            continue

        rid = (el.get("id") or "").strip()
        want_contents_id = f"{rid}-contents-start" if rid else ""
        dest_contents = None
        for child in list(el):
            cid = (child.get("id") or "").strip()
            if want_contents_id and cid == want_contents_id:
                dest_contents = child
                break
        if dest_contents is None:
            for child in list(el):
                if (child.get("id") or "").endswith("-contents-start"):
                    dest_contents = child
                    break
        if dest_contents is None:
            cli.warn(f"skipping symbol refresh for {refdes}: no contents-start group")
            continue
        dest_contents_id = (dest_contents.get("id") or "").strip()
        if not dest_contents_id:
            cli.warn(f"skipping symbol refresh for {refdes}: contents-start has no id")
            continue

        try:
            with open(symbol_path, "r", encoding="utf-8") as f:
                symbol_text = f.read()
            src_tree = block_diagram_utils._parse_block_diagram_svg_string(symbol_text)
        except (OSError, ET.ParseError) as e:
            cli.warn(f"skipping symbol refresh for {refdes}: {type(e).__name__}: {e}")
            continue

        src_contents = None
        for src_el in src_tree.getroot().iter():
            if (src_el.get("id") or "").endswith("-contents-start"):
                src_contents = src_el
                break
        if src_contents is None:
            cli.warn(f"skipping symbol refresh for {refdes}: symbol has no contents-start")
            continue

        scratch_root = block_diagram_utils.clone_svg_element(el)
        scratch_contents = None
        for child in list(scratch_root):
            cid = (child.get("id") or "").strip()
            if cid == dest_contents_id or cid.endswith("-contents-start"):
                scratch_contents = child
                break
        if scratch_contents is None:
            cli.warn(f"skipping symbol refresh for {refdes}: could not clone contents-start")
            continue
        for child in list(scratch_contents):
            scratch_contents.remove(child)
        for child in list(src_contents):
            scratch_contents.append(block_diagram_utils.clone_svg_element(child))

        if kind == "subsystem":
            demote_subsystem_symbol_contents_to_primitives(scratch_root)
            from harnice.utils import system_symbol_utils

            overlay = el.get(system_symbol_utils.TRACE_OVERLAY_CHOICE_ATTRIBUTE)
            # An adopted overlay is set where the diagram is shown: in Analyze, and
            # on each sheet. The file itself shows none.
            shown = system_symbol_utils.show_trace_overlays(scratch_contents, (), overlay)
            if overlay and overlay != system_symbol_utils.NO_TRACE_OVERLAY and not shown:
                cli.warn(
                    f"{refdes}: its symbol has no trace overlay {overlay!r}; showing none"
                )
        elif kind == "device":
            scratch_parent_map = block_diagram_utils._svg_build_parent_map(scratch_root)
            scratch_circles = block_diagram_utils._svg_device_connector_circles(
                scratch_root, scratch_parent_map
            )
            block_diagram_utils.apply_missing_device_connector_ids(scratch_circles)
            signals_path = placed_signals_list_path(refdes)
            required_ids = []
            if signals_path:
                from harnice.lists import signals_list

                required_ids = signals_list.unique_connector_ids(
                    path_to_signals_list=signals_path
                )
            dest_parent_map = block_diagram_utils._svg_build_parent_map(el)
            dest_circles = block_diagram_utils._svg_device_connector_circles(
                el, dest_parent_map
            )
            for err in block_diagram_utils.device_connector_id_errors(
                dest_circles, required_ids
            ):
                cli.warn(f"{refdes}: {err}")

        apply_placed_symbol_fstrings(scratch_root)
        apply_device_text_unmirror(scratch_root)
        drop_connector_label_blank_lines(scratch_root)
        block_diagram_utils.canonicalize_svg_tree(scratch_root)
        label_blank = drop_connector_label_blank_lines(dest_contents)

        if (
            not label_blank
            and block_diagram_utils.svg_children_signature(dest_contents)
            == block_diagram_utils.svg_children_signature(scratch_contents)
        ):
            continue

        copy_matching_svg_ids(dest_contents, scratch_contents)
        new_inner = block_diagram_utils.serialize_svg_element_children(scratch_contents)
        spliced = block_diagram_utils.replace_svg_element_inner_by_id(
            result, dest_contents_id, new_inner
        )
        if spliced is None:
            cli.warn(
                f"skipping symbol refresh for {refdes}: could not locate "
                f"{dest_contents_id} in block diagram text"
            )
            continue
        result = spliced
        updated += 1

    if updated:
        print(f"Refreshed {updated} placed symbol(s) from instance_data.")
    return result

