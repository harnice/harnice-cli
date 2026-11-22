import json
import os
from contextlib import contextmanager
from threading import RLock

from harnice import fileio, state
from harnice.lists import cached_tsv

# Rows of an instances-list edit that several adds share. None between edits.
_pending = None

# Parsed instances files, so repeated reads skip the disk.
# Absolute path -> {"signature": (mtime_ns, size), "rows": [...]}
_lock = RLock()
_cache = {}

# One encoder for every value written; json.dumps with options builds a new one per call.
_encode_json = json.JSONEncoder(ensure_ascii=False, default=str).encode

COLUMNS = [
    "harness",  # the physical harness (harness refdes) that this instance is part of
    "instance_name",  # the unique name of this instance
    "print_name",  # the non-unique, human-readable name of this instance, used for printing on output documents
    "bom_line_number",  # if this instance represents a physical procurable good, it gets assigned a line number on a bill of materials
    "mfg",  # manufacturer of this instance
    "mpn",  # manufacturer part number
    "item_type",  # what this instance is: harness_connector, backshell, cable, conductor, node, segment, note, flagnote, macro, and so on
    "location_type",  # node or segment; a node is a point, a segment is a length between nodes
    "segment_group",  # the group of segments that this instance is part of
    "segment_order",  # the sequential id of this item in its segment group
    "connector_group",  # a group of co-located parts (connectors, backshells, nodes)
    "channel_group",  # other instances associated with this one because they are part of the same channel will share this value
    "circuit_id",  # which signal this component is electrically connected to
    "circuit_port_number",  # the sequential id of this item in its signal chain
    "node_at_end_a",  # end A: a node id on a segment, or a cavity instance name on a conductor
    "node_at_end_b",  # end B: a node id on a segment, or a cavity instance name on a conductor
    "print_name_at_end_a",  # human-readable name of this instance if needed, associated with 'node_at_end_a'
    "print_name_at_end_b",  # human-readable name of this instance if needed, associated with 'node_at_end_b'
    "parent_csys_instance_name",  # the other instance upon which this instance's location is based
    "parent_csys_outputcsys_name",  # the specific output coordinate system of the parent that this instance's location is based
    "2d_translate",  # dict {x, y, rotate} in the parent CSYS; used by flattened drawings
    "3d_translate",  # 6DOF dict {x, y, z, alpha, beta, gamma}; α about X, γ about Z, used by STEP
    "absolute_rotation",  # drawing heading in degrees; derive writes it on nodes and segments, flagnotes use 0
    "csys_children",  # imported csys children from library attributes file
    "cable_group",  # other instances associated with this one because they are part of the same cable will share this value
    "cable_identifier",  # which conductor in that cable this instance is assigned to (unique within the cable)
    "length",  # segment arc length from derive, or the routed length of a conductor or cable
    "length_tolerance",  # tolerance kept from the flattened CSV when derive rewrites a segment
    "diameter",  # apparent diameter of a segment, used when the segment is drawn
    "appearance",  # see harnice.utils.appearance for details
    "device_configuration",  # dict of filled configuration-setup answers by field id (from BOM)
    "note_type",  # build_note, rev_change_callout, bom_item, part_name, and other note kinds
    "note_number",  # if there is a counter involved (rev, bom, build_note, etc)
    "note_parent",  # the instance the note applies to. typically don't use this in the instances file, just note_utils
    "note_text",  # the content of the note
    "note_affected_instances",  # list of instances that are affected by the note
    "lib_repo",  # publicly traceable URL of the library this instance is from
    "lib_subpath",  # path to the instance within the library (directories between the project type and the part number)
    "lib_desc",  # description of the instance per the library's revision history
    "lib_latest_rev",  # the latest revision of the instance that exists in the remote library
    "lib_rev_used_here",  # the revision of the instance that is currently used in this project
    "lib_status",  # the status of the instance per the library's revision history
    "lib_releaseticket",  # release ticket on the library revision, when that library records one
    "lib_datestarted",  # the date this instance was first added to the library
    "lib_datemodified",  # the date this instance was last modified in the library
    "lib_datereleased",  # the date this instance was released in the library, if applicable, per the library's revision history
    "lib_drawnby",  # the name of the person who drew the instance, per the library's revision history
    "lib_checkedby",  # the name of the person who checked the instance, per the library's revision history
    "project_editable_lib_modified",  # a flag to indicate if the imported contents do not match the library's version (it's been locally modified)
    "lib_build_notes",  # recommended build notes that come with the instance from the library
    "lib_tools",  # recommended tools that come with the instance from the library
    "attributes_json",  # if an instance is imported with an attributes json attached, it's added here
    "device_side_refdes",  # if device_connector, refdes of the device it plugs into
    "device_side_connector_id",  # if device_connector, name of the connector it plugs into
    "device_side_connector_mpn",  # if device_connector, mpn of the connector it plugs into
    "device_side_from_cavity",  # if circuit, cavity on the from side (from circuits list harness_from_cavity)
    "device_side_to_cavity",  # if circuit, cavity on the to side (from circuits list harness_to_cavity)
    "harness_side_connector_id",  # asserted name of the mating harness connector (from system connector list)
    "this_harness_from_device_refdes",  # if this instance is a channel, circuit, conductor, etc, the refdes of the device it interfaces with, just within this harness
    "this_harness_from_device_channel_id",  # if this instance is a channel, circuit, conductor, etc, the channel id in the device it interfaces with, just within this harness
    "this_harness_from_device_connector_name",  # if this instance is a channel, circuit, conductor, etc, the name of the connector it interfaces with, just within this harness
    "this_harness_to_device_refdes",  # if this instance is a channel, circuit, conductor, etc, the refdes of the device it plugs into just within this harness
    "this_harness_to_device_channel_id",  # if this instance is a channel, circuit, conductor, etc, the channel id in the device it plugs into, just within this harness
    "this_harness_to_device_connector_name",  # if this instance is a channel, circuit, conductor, etc, the name of the connector it plugs into, just within this harness
    "this_channel_from_device_refdes",  # if this instance is a channel, circuit, conductor, etc, the refdes of the device it interfaces with, at the very end of the channel
    "this_channel_from_device_channel_id",  # if this instance is a channel, circuit, conductor, etc, the channel id in the device it interfaces with, at the very end of the channel
    "this_channel_to_device_refdes",  # if this instance is a channel, circuit, conductor, etc, the refdes of the device it plugs into, at the very end of the channel
    "this_channel_to_device_channel_id",  # if this instance is a channel, circuit, conductor, etc, the channel id in the device it plugs into, at the very end of the channel
    "this_channel_from_channel_type",  # if this instance is a channel, circuit, conductor, etc, the type of the channel it interfaces with, at the very end of the channel
    "this_channel_to_channel_type",  # if this instance is a channel, circuit, conductor, etc, the type of the channel it plugs into, at the very end of the channel
    "signal_of_channel_type",  # if this instance is a channel, circuit, conductor, etc, the signal of the channel it interfaces with, at the very end of the channel
]


def read():
    """
    Use this when a harness or system build needs every row of the instances file in the revision that is open.

    Return every row of the instances file.

    The file is ``fileio.path("instances")`` (``instances.json``). Every
    row has every column. A blank column is ``""``. A dict or list that was
    written comes back as a dict or list; every other value comes back as a
    string.
    """
    return read_file(fileio.path("instances"))


def rows_from_json_text(text):
    """
    Use this when code has the text of an instances JSON file (for example from git) and needs its rows.

    Return the rows in ``text``, in file order, each with every column filled in.
    Blank text returns ``[]``.
    """
    records = json.loads(text) if text.strip() else {}
    column_set = set(COLUMNS)
    extra_columns = sorted(
        {key for record in records.values() for key in record if key not in column_set}
    )
    columns = COLUMNS + extra_columns
    rows = []
    for name, record in records.items():
        row = {column: "" for column in columns}
        row.update(record)
        row["instance_name"] = name
        rows.append(row)
    return rows


def read_file(path):
    """
    Use this when a build needs every row of an instances file file, such as an imported harness's ``instances.json`` or the post harness instances file.

    Return every row of the instances JSON file at ``path``.

    The file is one JSON object keyed by ``instance_name``. Each value holds that
    instance's non-blank columns. The rows come back in file order with every
    column filled in, blank columns as ``""``.

    Rows are copies, so changing them does not change what the next read returns.

    **Raises:**
    - `FileNotFoundError`: If the file does not exist.
    """
    path = os.path.abspath(os.fspath(path))
    with _lock:
        stat = os.stat(path)
        signature = (stat.st_mtime_ns, stat.st_size)
        cached = _cache.get(path)
        if cached is None or cached["signature"] != signature:
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except OSError as exc:
                if cached_tsv.is_file_busy(exc):
                    raise RuntimeError(cached_tsv.file_busy_message(path)) from exc
                raise
            cached = {"signature": signature, "rows": rows_from_json_text(text)}
            _cache[path] = cached

    # Copy nested dicts and lists too, so a caller editing one in place cannot
    # change the cache.
    def copy_value(value):
        if isinstance(value, dict):
            return {key: copy_value(item) for key, item in value.items()}
        if isinstance(value, list):
            return [copy_value(item) for item in value]
        return value

    copies = []
    for row in cached["rows"]:
        row = dict(row)
        for key, value in row.items():
            if isinstance(value, (dict, list)):
                row[key] = copy_value(value)
        copies.append(row)
    return copies


def _records(rows):
    """Return ``{instance_name: {column: value}}`` as an instances file stores ``rows``.

    Blank (``None`` or ``""``) columns are left out. Dicts and lists stay as they
    are (tuples become lists). Every other value is stored as text, as the TSV did.
    """
    column_set = set(COLUMNS)
    records = {}
    for row in rows:
        name = row.get("instance_name")
        name = "" if name is None else str(name)
        if not name:
            raise ValueError(f"An instance has a blank instance_name: {row}")
        if name in records:
            raise ValueError(f"Two instances share the instance_name '{name}'")
        record = {}
        keys = COLUMNS + sorted(key for key in row if key not in column_set)
        for key in keys:
            value = row.get(key)
            if key == "instance_name" or value is None or value == "":
                continue
            if isinstance(value, tuple):
                value = list(value)
            if not isinstance(value, (dict, list)):
                value = str(value)
            record[key] = value
        records[name] = record
    return records


def write_file(path, rows):
    """
    Use this when a build writes a whole instances file, such as the post harness instances file.

    Replace the instances JSON file at ``path`` with ``rows``.

    Each row needs a unique, non-blank ``instance_name``. The file lists one
    instance per key, in row order, indented two spaces per level so every
    column and every key inside a dict or list is on its own line, and git
    diffs show only the values that changed. Blank columns are left out.
    Dicts and lists are stored as JSON; every other value is stored as text.

    **Raises:**
    - `ValueError`: If an ``instance_name`` is blank or repeated.
    """
    path = os.path.abspath(os.fspath(path))
    text = (
        json.dumps(_records(rows), indent=2, ensure_ascii=False, default=str) + "\n"
    )
    with _lock:
        cached_tsv.replace_file(path, text)
        stat = os.stat(path)
        _cache[path] = {
            "signature": (stat.st_mtime_ns, stat.st_size),
            "rows": rows_from_json_text(text),
        }


def as_tsv_text(rows):
    """
    Use this when the console needs instances file rows as the tab-separated text its list pages read.

    Return ``rows`` as tab-separated text: a header of ``COLUMNS`` then any other
    columns (sorted), then one line per row. Dict and list cells are written as
    compact JSON. Tabs and line breaks inside a cell become spaces.
    """
    column_set = set(COLUMNS)
    extra_columns = sorted({key for row in rows for key in row if key not in column_set})
    columns = COLUMNS + extra_columns
    lines = ["\t".join(columns)]
    for row in rows:
        cells = []
        for column in columns:
            value = row.get(column)
            if isinstance(value, (dict, list)):
                value = _encode_json(value)
            text = "" if value is None else str(value)
            cells.append(" ".join(text.replace("\t", " ").splitlines()))
        lines.append("\t".join(cells))
    return "\n".join(lines) + "\n"


@contextmanager
def _edit(allow_missing=False):
    """Yield the instances file rows; write the file when the block changed them."""
    path = os.path.abspath(fileio.path("instances"))
    with _lock:
        try:
            rows = read_file(path)
        except FileNotFoundError:
            if not allow_missing:
                raise
            rows = []
        # The cached rows are never handed out, so they still hold what was read.
        cached = _cache.get(path)
        before = cached["rows"] if cached is not None else None
        yield rows
        if before is None or rows != before:
            write_file(path, rows)


@contextmanager
def _one_write():
    """Apply every instances-list add and edit in this block as one file write."""
    global _pending
    if _pending is not None:
        yield
        return
    with _edit(allow_missing=True) as rows:
        _pending = {
            "rows": rows,
            "names": {row.get("instance_name") for row in rows},
        }
        try:
            yield
        finally:
            _pending = None


def new_instance(instance_name, instance_data, ignore_duplicates=False):
    """
    Use this when a harness or system build needs one new item added to the instances file.

    Add a new instance to the instances file.

    ## Usage
    `new_instance(instance_name, instance_data, ignore_duplicates=False)`

    ## Args
    - `instance_name`: String; must be unique within the list.
    - `instance_data`: Dict of column names to values. May include `instance_name`; if present it must match the `instance_name` argument or the code will fail.
    - `ignore_duplicates`: If True, does nothing when an instance with the same `instance_name` already exists. If False (default), raises an error on duplicate.

    ## Returns
    -1 on success. Raises on invalid input or duplicate (when `ignore_duplicates` is False).
    """
    if instance_name in ["", None]:
        raise ValueError(
            "Argument 'instance_name' is blank and reqired to idenitify a unique instance"
        )

    if (
        "instance_name" in instance_data
        and instance_data["instance_name"] != instance_name
    ):
        raise ValueError(
            f"Inconsistent instance_name: argument='{instance_name}' vs data['instance_name']='{instance_data['instance_name']}'"
        )

    def add(rows, names):
        if instance_name in names:
            if not ignore_duplicates:
                raise ValueError(
                    f"An instance with the name '{instance_name}' already exists"
                )
            return -1

        if instance_data.get("harness") is None:
            try:
                instance_data["harness"] = state.harness
            except AttributeError:  # no harness has been set
                pass

        # add argumet to data added
        instance_data["instance_name"] = instance_name

        rows.append(dict(instance_data))
        names.add(instance_name)

    if _pending is not None:
        return add(_pending["rows"], _pending["names"])

    with _edit(allow_missing=True) as rows:
        return add(rows, {row.get("instance_name") for row in rows})


def modify(instance_name, instance_data):
    """
    Use this when a harness or system build needs to change columns on an item already in the instances file.

    Update columns for an existing instance by name.

    ## Args
    - `instance_name`: The unique name of the instance to modify.
    - `instance_data`: Dict of column names to new values. Only provided keys are updated; others are unchanged.

    ## Raises
    ValueError if no instance with `instance_name` exists.
    """

    def change(rows):
        for row in rows:
            if row.get("instance_name") == instance_name:
                row.update(instance_data)
                return
        raise ValueError(f"Instance '{instance_name}' not found")

    if _pending is not None:
        change(_pending["rows"])
        renamed = instance_data.get("instance_name")
        if renamed not in (None, instance_name):
            _pending["names"].discard(instance_name)
            _pending["names"].add(renamed)
        return

    with _edit() as rows:
        change(rows)


def remove_instance(instance_to_delete):
    """
    Use this when a harness or system build needs one item removed from the instances file.

    Remove one instance from the instances file.

    ## Args
    - `instance_to_delete`: Instance row dict (or any dict) whose `instance_name` key identifies the instance to remove. Matching is done by `instance_name` only.
    """
    name = instance_to_delete.get("instance_name")

    def drop(rows):
        rows[:] = [
            instance for instance in rows if instance.get("instance_name") != name
        ]

    if _pending is not None:
        drop(_pending["rows"])
        _pending["names"].discard(name)
        return

    with _edit() as rows:
        drop(rows)


def new():
    """
    Use this when the project build is starting the instances file. Harness and system builds call this before the script and replace the file. A build script does not call it again.

    Create a new empty instances file file. Overwrites the existing file if present.
    """
    write_file(fileio.path("instances"), [])


def _excluded_from_bom(instance):
    """True when the instance's library attributes say ``exclude_from_bom``."""
    attributes = instance.get("attributes_json")
    return isinstance(attributes, dict) and attributes.get("exclude_from_bom") is True


def assign_bom_line_numbers():
    """
    Use this when a harness or system build needs sequential BOM line numbers on instances whose bom_line_number cell is "True".

    Assign sequential BOM line numbers to instances that have `bom_line_number` set to "True".

    Groups by MPN and assigns the same line number to all instances sharing an MPN. Requires every such instance to have a non-empty `mpn`. Line numbers are assigned in order of first occurrence of each MPN.

    A part whose library `attributes.json` has `"exclude_from_bom": true` (such as the general
    library's `flying leads`) never gets a line number; its `bom_line_number` is cleared.

    ## Raises
    ValueError if any instance marked for BOM has an empty `mpn`.
    """

    def apply(rows):
        bom = []
        for instance in rows:
            if _excluded_from_bom(instance):
                instance["bom_line_number"] = ""
                continue
            if instance.get("bom_line_number") == "True":
                if instance.get("mpn") == "":
                    raise ValueError(
                        f"You've chosen to add {instance.get('instance_name')} to the bom, but haven't specified an MPN"
                    )
                if instance.get("mpn") not in bom:
                    bom.append(instance.get("mpn"))

        if not bom:
            return

        mpn_to_line = {mpn: i for i, mpn in enumerate(bom, start=1)}
        for instance in rows:
            mpn = instance.get("mpn")
            if mpn in mpn_to_line:
                instance["bom_line_number"] = mpn_to_line[mpn]

    if _pending is not None:
        apply(_pending["rows"])
        return

    with _edit() as rows:
        apply(rows)


def attribute_of(target_instance, attribute):
    """
    Use this when a harness or system build needs one column of one item in the instances file.

    Return the value of one column for a single instance.

    Dicts and lists stored in the list come back as they are. A string that starts with `[` or `{` is read with `fileio.parse_jsonish` and returned as a list or dict when it parses; otherwise the string is returned.

    ## Args
    - `target_instance`: The `instance_name` of the instance to look up.
    - `attribute`: The column name to read (e.g. `"mpn"`, `"harness"`).

    ## Returns
    The value of that column for the matching instance, or None if not found or attribute missing. List/dict-like strings are returned as list/dict.
    """
    for instance in read():
        if instance.get("instance_name") == target_instance:
            raw = instance.get(attribute)
            if isinstance(raw, str) and raw.strip().startswith(("[", "{")):
                parsed = fileio.parse_jsonish(raw, (dict, list))
                if parsed is not None:
                    return parsed
            return raw


def configuration_value(instance, field_id):
    """
    Use this when a system build needs one saved configuration answer of a placed device.

    Return one field from an instance's `device_configuration` column, a dict of that device's saved configuration answers keyed by field `id`.

    ## Args
    - `instance`: One row of the instances file (a dict, e.g. from `instances.read()`).
    - `field_id`: The configuration field `id`, e.g. `"ip_address"`.

    ## Returns
    The saved value, or `""` if the instance has no saved answers or the field is not answered.
    """
    answers = instance.get("device_configuration")
    if not isinstance(answers, dict) or answers.get(field_id) is None:
        return ""
    return answers[field_id]


def instance_in_connector_group_with_item_type(connector_group, item_type):
    """
    Use this when a harness build needs the single connector, backshell, or other item type in one connector group.

    Return the single instance in a connector group with the given item type.

    ## Args
    - `connector_group`: The `connector_group` value to match.
    - `item_type`: The `item_type` value to match (e.g. connector, backshell).

    ## Returns
    The matching instance row dict, or 0 if no match.

    ## Raises
    ValueError if `connector_group` or `item_type` is blank, or if more than one instance matches.
    """
    if connector_group in ["", None]:
        raise ValueError("Connector group is blank")
    if item_type in ["", None]:
        raise ValueError("Suffix is blank")
    match = 0
    output = None
    for instance in read():
        if instance.get("connector_group") == connector_group:
            if instance.get("item_type") == item_type:
                match = match + 1
                output = instance
    if match == 0:
        return 0
    if match > 1:
        raise ValueError(
            f"Multiple instances found in connector_group '{connector_group}' with item type '{item_type}'."
        )
    return output


def seed_connector_nodes():
    """
    Use this when a harness build needs a node instance for each connector group, with that group's connectors parented to the node.

    Creates a node instance for each connector group and parents each connector to it.

    Intended for harness build instructions after connectors exist (for example after
    importing a harness from a system). For each ``harness_connector`` or
    ``device_connector`` with a non-blank ``connector_group``:

    - Ensures ``{connector_group}.node`` exists (``item_type`` / ``location_type``
      ``"node"``)
    - If the connector has no ``parent_csys_instance_name``, sets it to that node
      with ``parent_csys_outputcsys_name`` ``"origin"``

    Connectors that already have a parent coordinate system are left unchanged.
    """
    for instance in read():
        if instance.get("item_type") not in ["harness_connector", "device_connector"]:
            continue
        connector_group = instance.get("connector_group")
        if connector_group in ["", None]:
            continue
        node_name = f"{connector_group}.node"
        new_instance(
            node_name,
            {
                "harness": instance.get("harness"),
                "item_type": "node",
                "location_type": "node",
                "connector_group": connector_group,
                "print_name": node_name,
            },
            ignore_duplicates=True,
        )
        if instance.get("parent_csys_instance_name") in ["", None]:
            modify(
                instance.get("instance_name"),
                {
                    "parent_csys_instance_name": node_name,
                    "parent_csys_outputcsys_name": "origin",
                },
            )


def raise_error_on_unassigned_connectors(how_to_fix=None):
    """
    Use this when a harness build should stop because a harness connector still has no manufacturer part number.

    Raise if any ``harness_connector`` instance has no ``mpn`` assigned.

    Call this after connector assignment (parent ``connector_chooser`` and any
    local rules) and before ``library_utils.pull``.

    **Args:**
    - `how_to_fix` (str, optional): Extra sentence appended to the error.
      Defaults to guidance to edit the parent system's ``connector_chooser``
      or assign ``mpn``, ``lib_repo``, and ``lib_subpath`` from the
      connector-choosing examples ribbon before pull.

    **Raises:**
    - `ValueError`: If any harness connector has a blank ``mpn``. The message
      lists each instance name and its ``device_side_connector_mpn``.
    """
    unassigned_connectors = []
    for instance in read():
        if instance.get("item_type") != "harness_connector":
            continue
        if instance.get("mpn") not in [None, ""]:
            continue
        unassigned_connectors.append(
            f"{instance.get('instance_name')} "
            f"(device-side MPN {instance.get('device_side_connector_mpn')!r})"
        )
    if not unassigned_connectors:
        return
    if how_to_fix in [None, ""]:
        how_to_fix = (
            "Edit the parent system's connector_chooser, or assign mpn, "
            "lib_repo, and lib_subpath here (ribbon: connector-choosing "
            "examples) before library_utils.pull."
        )
    raise ValueError(
        "No mating connector assigned for: "
        + ", ".join(unassigned_connectors)
        + ". "
        + how_to_fix
    )


def list_of_uniques(attribute):
    """
    Use this when a harness or system build needs the distinct non-empty values in one column of the instances file.

    Return a list of unique non-empty values for one column across all instances.

    ## Args
    - `attribute`: The column name to collect (e.g. `"harness"`, `"item_type"`).

    ## Returns
    List of unique values; blanks and None are omitted. Order follows first occurrence in the instances file.
    """
    output = []
    for instance in read():
        if instance.get(attribute) not in output:
            if instance.get(attribute) not in [None, ""]:
                output.append(instance.get(attribute))
    return output
