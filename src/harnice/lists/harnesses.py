"""Harnesses defined in system build instructions instead of drawn on the block diagram.

A bus on the block diagram runs to device connectors. ``define()`` declares a
harness, ``add_connector()`` says which of those bus connectors it ends at, and
``verify()`` stops the build if a bus connector has no harness. Call them in
that order, before channel mapping.
"""

import csv
import os
import sys

from harnice import cli, fileio
from harnice.lists import channel_map, instances
from harnice.project_types import system
from harnice.utils import system_utils

COLUMNS = [
    "harness_refdes",
    "defined_in",  # "block diagram" or "build instructions"
    "device_connectors",  # refdes.connector, comma-separated
    "mpn",
    "rev",
    "lib_repo",
    "lib_subpath",
    "design_exists",  # TRUE or blank
    "build_instructions_line",  # line of the harnesses.define() call
]


def define(
    harness_refdes,
    mpn=None,
    rev=None,
    lib_repo=None,
    lib_subpath=None,
    design_exists=False,
):
    """
    Use this when a system build should declare a harness that is not drawn on the block diagram, before adding connectors to it with harnesses.add_connector().

    Declares one harness. Without ``mpn`` it prints a warning on every build
    naming the build instructions line to add the design information to, and
    the harness is left off the BOM, like a drawn harness with no MPN on its
    refdes marker. With ``mpn`` the harness gets a BOM row, and with
    ``design_exists=True`` its design is pulled in for checks. Either way the
    harness gets an instance (``item_type`` ``harness``) whose appearance is
    ``#3a6ea5``. Its trace in the Analyze harnesses view uses that appearance,
    so ``instances.modify()`` can change it later in the build instructions.

    **Args:**
    - `harness_refdes` (str): Harness reference designator, e.g. ``"H10"``.
    - `mpn` (str, optional): Part number of the harness design.
    - `rev` (str, optional): Revision of that design. Blank uses the highest available.
    - `lib_repo` (str, optional): Library repository URL the design lives in.
    - `lib_subpath` (str, optional): Path from that library root to the part number folder.
    - `design_exists` (bool): True to pull the design into this system for checks.

    **Raises:**
    - `ValueError`: If the refdes is blank, drawn on the block diagram, already
      declared, or used by another BOM item, or if ``design_exists`` is True
      without an ``mpn``.
    """
    refdes = str(harness_refdes or "").strip()
    if not refdes:
        raise ValueError("harnesses.define() needs a harness refdes.")
    if refdes in system.drawn_harness_buses:
        raise ValueError(
            f"Harness {refdes} is drawn on the block diagram. Its design information "
            f"goes on its refdes marker there, not in harnesses.define()."
        )
    if refdes in system.code_harnesses:
        raise ValueError(
            f"Harness {refdes} is already declared by harnesses.define() at build "
            f"instructions line {system.code_harnesses[refdes]['line']}."
        )

    bom_path = fileio.path("bom")
    with open(bom_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        bom_columns = list(reader.fieldnames or [])
        bom_rows = list(reader)
    for row in bom_rows:
        if (row.get("device_refdes") or "").strip() == refdes:
            raise ValueError(
                f"{refdes} is already used by another item on the system BOM. "
                f"Give the harness a different refdes."
            )

    mpn = str(mpn or "").strip()
    if design_exists and not mpn:
        raise ValueError(
            f"harnesses.define({refdes!r}) has design_exists=True but no mpn. "
            f"A harness design needs a part number."
        )

    # The line of this call in the build instructions, for the warning and the GUI.
    line = None
    build_path = os.path.abspath(fileio.path("build instructions"))
    frame = sys._getframe(1)
    while frame is not None:
        if os.path.abspath(frame.f_code.co_filename) == build_path:
            line = frame.f_lineno
            break
        frame = frame.f_back

    system.code_harnesses[refdes] = {
        "mpn": mpn,
        "rev": str(rev or "").strip(),
        "lib_repo": str(lib_repo or "").strip(),
        "lib_subpath": str(lib_subpath or "").strip(),
        "design_exists": bool(design_exists),
        "line": line,
    }

    if not mpn:
        where = f"at build instructions line {line}" if line else "in the build instructions"
        cli.warn(
            f"Harness {refdes} has no part number. Add mpn, rev, lib_repo, "
            f"lib_subpath and design_exists to harnesses.define({refdes!r}) {where}."
        )
        _add_harness_instance(refdes, system_utils.DEFAULT_HARNESS_COLOR)
        return

    fields = system.code_harnesses[refdes]
    row = {column: "" for column in bom_columns}
    row.update(
        {
            "device_refdes": refdes,
            "MPN": mpn,
            "lib_repo": fields["lib_repo"],
            "lib_subpath": fields["lib_subpath"],
            "rev": fields["rev"],
            "harness": "TRUE",
            "design_exists": "TRUE" if design_exists else "",
        }
    )
    bom_rows.append(row)
    with open(bom_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=bom_columns, delimiter="\t")
        writer.writeheader()
        writer.writerows(bom_rows)

    system_utils.import_bom_harness(row)
    _add_harness_instance(refdes, system_utils.DEFAULT_HARNESS_COLOR)


def _add_harness_instance(refdes, color):
    """Make sure harness ``refdes`` has an instance, with appearance ``color`` unless it already has one."""
    existing = None
    for row in instances.read():
        if row.get("instance_name") == refdes:
            existing = row
            break
    if existing is None:
        instances.new_instance(refdes, {"item_type": "harness"})
    elif existing.get("appearance"):
        return
    instances.modify(refdes, {"appearance": {"base_color": color}})


def add_connector(device_connectors, harness_refdes):
    """
    Use this when a system build should say which device connectors at the ends of a bus a harness ends at, before channel mapping.

    Puts ``harness_refdes`` on each connector in the system connector list,
    recomputes ``group_of_connected_harnesses``, and seeds the channel map
    again so its rows carry the new groups. Every connector must be one that a
    bus ends on, and all of them must be on the same bus. A harness declared
    with ``harnesses.define()`` stays on one bus across calls. A drawn harness
    can be extended onto any bus its drawn run touches.

    **Args:**
    - `device_connectors` (list[tuple[str, str]]): ``(device_refdes, connector_id)`` pairs.
    - `harness_refdes` (str): A harness drawn on the block diagram or declared with ``harnesses.define()``.

    **Raises:**
    - `ValueError`: If the harness is neither drawn nor declared, a connector is
      not on the block diagram, is not mated to a bus, or already belongs to a
      harness, the connectors are on more than one bus, or channel mapping has
      already started.
    """
    refdes = str(harness_refdes or "").strip()
    is_drawn = refdes in system.drawn_harness_buses
    if not is_drawn and refdes not in system.code_harnesses:
        raise ValueError(
            f"Harness {refdes!r} is not drawn on the block diagram and has not been "
            f"declared. Call harnesses.define({refdes!r}) before "
            f"harnesses.add_connector()."
        )

    if not isinstance(device_connectors, (list, tuple)) or not device_connectors:
        raise ValueError(
            "harnesses.add_connector() needs a list of (device_refdes, connector_id) pairs."
        )
    keys = []
    for item in device_connectors:
        if (
            not isinstance(item, (list, tuple))
            or len(item) != 2
            or not all(isinstance(part, str) and part.strip() for part in item)
        ):
            raise ValueError(
                f"harnesses.add_connector() got {item!r}. Each connector is a "
                f"(device_refdes, connector_id) pair, e.g. [('MIC1', 'J1')]."
            )
        key = (item[0].strip(), item[1].strip())
        if key not in keys:
            keys.append(key)

    mapping_started = bool(channel_map.read_pending()) or any(
        (row.get("to_device_refdes") or "").strip()
        or (row.get("multi_ch_junction_id") or "").strip()
        for row in channel_map.read()
    )
    if mapping_started:
        raise ValueError(
            "harnesses.add_connector() must run before channel mapping. Move the "
            "harnesses section above the first channel_map.map() or "
            "channel_map.force() call."
        )

    rows = [dict(row) for row in fileio.read_tsv("system connector list")]
    row_of_key = {
        ((row.get("device_refdes") or "").strip(), (row.get("device_connector") or "").strip()): row
        for row in rows
    }

    def bus_label(bus):
        ends = [
            f"{row.get('device_refdes')}.{row.get('device_connector')}"
            for row in rows
            if (row.get("mating_bus") or "").strip() == bus
        ]
        return "the bus that ends on " + ", ".join(ends)

    bus_of_key = {}
    for key in keys:
        name = f"{key[0]}.{key[1]}"
        row = row_of_key.get(key)
        if row is None:
            raise ValueError(f"{name} is not a device connector on the block diagram.")
        bus = (row.get("mating_bus") or "").strip()
        harness = (row.get("mating_harness_refdes") or "").strip()
        if not bus:
            raise ValueError(
                f"{name} is not mated to a bus. harnesses.add_connector() only adds "
                f"connectors that a bus ends on."
            )
        if harness != system_utils.UNMATED_HARNESS_REFDES:
            owner = f"harness {harness}" if harness else "a drawn harness with no refdes"
            raise ValueError(f"{name} already belongs to {owner}.")
        bus_of_key[key] = bus

    buses = sorted(set(bus_of_key.values()))
    if len(buses) > 1:
        raise ValueError(
            f"harnesses.add_connector(..., {refdes!r}) got connectors on more than "
            f"one bus: " + "; ".join(bus_label(bus) for bus in buses) + ". A "
            f"harness ends on connectors of one bus."
        )
    bus = buses[0]
    names = ", ".join(f"{key[0]}.{key[1]}" for key in keys)
    if is_drawn:
        if bus not in system.drawn_harness_buses[refdes]:
            raise ValueError(
                f"Drawn harness {refdes} does not touch {bus_label(bus)}, so it "
                f"cannot end on {names}. A drawn harness can only be extended onto "
                f"a bus its run touches."
            )
    else:
        for row in rows:
            other = (row.get("mating_bus") or "").strip()
            if (
                (row.get("mating_harness_refdes") or "").strip() == refdes
                and other
                and other != bus
            ):
                raise ValueError(
                    f"Harness {refdes} already ends on {bus_label(other)}, so it "
                    f"cannot also end on {names}. A harness ends on connectors of "
                    f"one bus."
                )

    for key in keys:
        row_of_key[key]["mating_harness_refdes"] = refdes
    system_utils.write_connector_list(rows)
    channel_map.new()


def verify():
    """
    Use this when a system build has finished defining harnesses and should stop if any bus connector has no harness. system.build() calls it after the build instructions if they did not.

    Writes ``fileio.path("harnesses list")`` with every drawn and declared
    harness, then raises if a device connector that a bus ends on has no
    harness, or a harness declared with ``harnesses.define()`` has no
    connectors.

    **Raises:**
    - `ValueError`: Listing every problem found.
    """
    system.harnesses_verified = True
    rows = fileio.read_tsv("system connector list")

    def connectors_of(refdes):
        return [
            row
            for row in rows
            if (row.get("mating_harness_refdes") or "").strip() == refdes
        ]

    design_of_drawn = {
        (row.get("device_refdes") or "").strip(): row
        for row in fileio.read_tsv("bom")
        if (row.get("harness") or "").strip().upper() == "TRUE"
    }
    out = []
    for refdes in sorted(set(system.drawn_harness_buses) | set(system.code_harnesses)):
        on = connectors_of(refdes)
        entry = {
            "harness_refdes": refdes,
            "device_connectors": ", ".join(
                f"{row.get('device_refdes')}.{row.get('device_connector')}" for row in on
            ),
        }
        if refdes in system.code_harnesses:
            fields = system.code_harnesses[refdes]
            entry.update(
                {
                    "defined_in": "build instructions",
                    "mpn": fields["mpn"],
                    "rev": fields["rev"],
                    "lib_repo": fields["lib_repo"],
                    "lib_subpath": fields["lib_subpath"],
                    "design_exists": "TRUE" if fields["design_exists"] else "",
                    "build_instructions_line": fields["line"] or "",
                }
            )
        else:
            bom_row = design_of_drawn.get(refdes, {})
            entry.update(
                {
                    "defined_in": "block diagram",
                    "mpn": bom_row.get("MPN", ""),
                    "rev": bom_row.get("rev", ""),
                    "lib_repo": bom_row.get("lib_repo", ""),
                    "lib_subpath": bom_row.get("lib_subpath", ""),
                    "design_exists": bom_row.get("design_exists", ""),
                }
            )
        out.append(entry)
    with open(fileio.path("harnesses list"), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, delimiter="\t", restval="")
        writer.writeheader()
        writer.writerows(out)

    # The block diagram editor flags unnamed mating connectors only on drawn
    # harnesses with a part number. Do the same for declared harnesses here.
    for refdes in sorted(system.code_harnesses):
        if not system.code_harnesses[refdes]["mpn"]:
            continue
        unnamed = [
            f"{row.get('device_refdes')}.{row.get('device_connector')}"
            for row in connectors_of(refdes)
            if not (row.get("mating_harness_asserted_connector_name") or "").strip()
        ]
        if unnamed:
            cli.warn(
                f"Harness {refdes} has mating connectors with no name: "
                f"{', '.join(unnamed)}. Name them on the system block diagram "
                f"before importing its design."
            )

    problems = []
    unclaimed = [
        f"{row.get('device_refdes')}.{row.get('device_connector')}"
        for row in rows
        if (row.get("mating_bus") or "").strip()
        and (row.get("mating_harness_refdes") or "").strip()
        == system_utils.UNMATED_HARNESS_REFDES
    ]
    if unclaimed:
        problems.append(
            "These device connectors are mated to a bus, but no harness ends there: "
            + ", ".join(unclaimed)
            + ". Add each one to a harness with harnesses.add_connector()."
        )
    empty = [
        f"{refdes} (line {system.code_harnesses[refdes]['line']})"
        if system.code_harnesses[refdes]["line"]
        else refdes
        for refdes in sorted(system.code_harnesses)
        if not connectors_of(refdes)
    ]
    if empty:
        problems.append(
            "These harnesses are declared with harnesses.define() but end on no "
            "connectors: " + ", ".join(empty) + ". Add connectors with "
            "harnesses.add_connector(), or remove the harnesses.define() call."
        )
    if problems:
        raise ValueError("\n".join(problems))
