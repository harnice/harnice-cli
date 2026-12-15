---
name: system-build
description: >-
  Write or edit Harnice system build.py: channel maps, passthroughs, circuits,
  cable recommendations, trace overlays, connector choosers that a harness
  will call, and the company file of connector and cable selection standards.
  Use when the user asks for system build instructions, a channel map, a
  passthrough route, a trace overlay or how traces are grouped or combined,
  or connector or cable selection rules. A harness revision uses the harness-build skill. A device
  pinout uses the device-signals-list skill. A catalog of library parts uses the
  part-family skill; cables, cable-family; devices, device-family. Follow this
  skill when it is the best match. Do not
  ask which skill to follow. If the request is not clear, ask for
  clarification.
---

# Harnice system build instructions

Follow this skill when it is the best match for what I asked. Do not ask which skill to follow. If it is not clear what I am asking, ask me to clarify.

Before you follow the rest of this skill, pull the latest `main` from the skills repository, https://github.com/harnice/harnice-cli. Check out `main` in that clone and pull. Read this file again after the pull. If you cannot pull, stop and tell me to pull that repository to the latest `main`. Wait until I have, then read this file again from that `main`.

When you write a path to reference material, write it with respect to the library folder if one is available. Use library locations to establish where you are, then write `(url)/path/file`. Library locations are `repository_locations.csv`. The first column is the library URL. The second column is the local checkout. `url` is the URL of the checkout that contains the file. `path/file` is the path under that checkout. A file outside every checkout keeps the path I gave you.

This file is the procedure for a **system** `build.py`. The pages you
may call are listed below. Each page is the list of calls and how to
use them. Read it before you call.

A harness revision follows `skills/harness/SKILL.md`. A device signals
list follows `skills/device-signals-list/SKILL.md`. A catalog of library
parts follows `skills/part-family/SKILL.md`. A catalog of cables follows
`skills/cable-family/SKILL.md`. A catalog of devices follows
`skills/device-family/SKILL.md`.
Arranging device solids
follows `skills/cad/SKILL.md`. This script does not write `physical.json`
or `assembly.step`.


## Why the script exists

The instances file is the source of truth for a harness or a system. It
records every piece of data about every item or idea in that project.
Build instructions build that list up. When an artifact has to describe
the project, the same script exports it from the list.


## What runs

The script is `fileio.path("build instructions")` in the system revision.
Do not run `build.py`. From that revision folder, `harnice -b` runs the
project. If this revision is a harness, stop and follow the harness skill.

Do not import anything. The names you need are already bound. The
exceptions are `import json` when this script reads a placed device's
configuration from the BOM, and `import importlib.util` and `import os`
when this script loads the company standards file. See "Connector and
cable selection".

Read the `build.py` already in the revision before you replace it. The
stock script is in the clone at:

    src/harnice/defaults/system_default_build_instructions.py

That script makes a new system build, and it shows the usual steps.
Remove a section the project does not need. The script has to succeed.
Code at module level runs on every build. `connector_chooser` and
`m85049_chooser` are `def`s on this system. A child harness calls them
with `build_utils.run_instruction_from_relative`. Do not put those part
numbers in the harness script.

Reach files with `fileio.path` and `fileio.dirpath`. The keys are in
`skills/fileio/SKILL.md`. Do not join folders into a path yourself.

Which endpoints are one patch, which connector mates, and which cable a
circuit uses are my decisions. Ask, and put the choice in front of me.
Record it in a comment. `cli.warn` prints a warning and continues.
Raising stops the build.


## Connector and cable selection

`connector_chooser` picks the mating connectors. The stock "RECOMMEND
CABLES ON CIRCUITS" section picks the recommended cables. In a company
file that section is `cable_chooser`. Before you write or change either
one, find out where the rules live.

### 1. Look for a company standards file

Search each local checkout in `repository_locations.csv`:

- A `.py` that is not a `build.py` and defines `def connector_chooser`
  or `def cable_chooser`.
- A system `build.py` with `def company_standards()`. Its
  `COMPANY_STANDARDS_REPO` and `COMPANY_STANDARDS_FILE` name the file.

If you find one, use it. Do not ask the question in step 2. Tell me the
path. A new rule I ask for goes in that file, not in this `build.py`,
unless I say it is for this project only. A change to that file changes
every system that calls it on its next build. Say so before you edit an
existing rule.

### 2. If there is none, ask me once

Ask this, with both choices:

> Do you want to define connector and cable selection for your whole
> company, or only for this project?
>
> - **Company (recommended):** I'll write one Python file in your
>   company library that holds `connector_chooser`, `cable_chooser`,
>   and any other selection rules. Every system calls that file, so
>   every project follows the same standards.
> - **This project only:** The rules go in this system's `build.py`.
>   You may have to define them all again in every new project, and
>   projects drift apart. One set of standards across the company is
>   better.

For company, ask which library in `repository_locations.csv` is the
company library. Do not write to `harnice-general-library` or another
public `github.com/harnice` library. If no company library is listed,
tell me to add one (`docs/getting_started/libraries.md`), or offer the
project choice.

For this project, give the warning above even when I already said
"project", then write the `def`s in this `build.py`.

### 3. The company file

- One file: `harnice_standards.py` at the library root unless I name
  another. Every selection rule goes in it as a module-level function:
  `connector_chooser`, `cable_chooser`, `m85049_chooser`, and any
  other. More files in more folders work but are harder to keep track
  of. Keep one file unless I ask.
- It is an ordinary Python module, not a build script, so no Harnice
  names are bound in it. Import what it uses at the top, from the same
  modules a build script sees, for example
  `from harnice.lists import instances`,
  `from harnice.project_types import chtype`, and `from harnice import cli`.
  Other `harnice` internals are blocked.
- Start from the stock `def connector_chooser` (end of the stock
  script). Then wrap the stock "RECOMMEND CABLES ON CIRCUITS" section in
  `def cable_chooser():`. Then apply what I said.
- The whole file runs each time it is loaded. Keep module-level code to
  imports, `def`s, and data.
- A rule reads the instances file. Do not write one system's refdes or
  harness name into a company rule unless I asked.
- Open the file with a comment that it is the company's Harnice
  selection standard. Comment each rule with the decision I made.

### 4. Load it from this system's `build.py`

Look up the library's local checkout with
`library_utils.get_local_path(repo_url)`. It reads
`repository_locations.csv`. Join the file name onto it with `os.path`,
then import the file with `importlib.util`. Put the imports at the top
of `build.py`, and put the rest above the first step that uses it:

```python
import importlib.util
import os

# Company Harnice selection standards. Every system uses this one file.
COMPANY_STANDARDS_REPO = "https://github.com/your-company/your-library"
COMPANY_STANDARDS_FILE = "harnice_standards.py"


def company_standards():
    path = os.path.join(
        library_utils.get_local_path(COMPANY_STANDARDS_REPO),
        COMPANY_STANDARDS_FILE,
    )
    spec = importlib.util.spec_from_file_location("company_standards", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
```

The load happens inside a `def`. A harness loads only this script's
imports, `def`s, and literal data, so a load at module level would not
run there. `COMPANY_STANDARDS_REPO` and `COMPANY_STANDARDS_FILE` stay
plain string literals for the same reason.

Replace the stock "RECOMMEND CABLES ON CIRCUITS" section with:

```python
company_standards().cable_chooser()
```

Replace the body of `connector_chooser` at the end of the file. It
stays a `def` because a harness calls it by that name:

```python
def connector_chooser():
    company_standards().connector_chooser()
```

Do the same for `m85049_chooser` and any other chooser in the file.

The file is read from the local checkout as it is now. After you
change it, tell me to commit and push the company library, so that
other people and machines build with the same rules.


## Call these pages only

Each page is a schema file that lists the module's public functions with
their parameters, types, defaults, return value, and errors. Read it
before you call. Do not call a function that is not in it. The files
are in the installed package (`harnice --schema` prints the folder) or,
in a clone of https://github.com/harnice/harnice-cli, at
`src/harnice/schema/`. Through the Harnice MCP server, read them with
`get_schema`, for example `get_schema("api/instances.json")`.

- `instances` — `schema/api/instances.json`
- `channel_map` — `schema/api/channel_map.json`. How mapping works: `docs/concepts/systems.md`.
- `passthrough_map` — `schema/api/passthrough_map.json`
- `circuits_list` — `schema/api/circuits_list.json`
- `rev_history` — `schema/api/rev_history.json`
- `build_utils` — `schema/api/build_utils.json`
- `system_utils` — `schema/api/system_utils.json`
- `fileio`, `state`, and `cli` — `schema/api/fileio.json`, `schema/api/state.json`, `schema/api/cli.json`
- `chtype` — `schema/api/chtype.json` and `docs/concepts/channel_types.md`. A channel type is electrical information only. It must not specify a connector type. The connector is on the device signals list.
- `trace_overlays` — `schema/api/trace_overlays.json`. How to build a tree and combine traces: "Trace overlays" below.
- Shipped macros `subsystem_symbol`, `bom_table_bottom_up`, and `pdf_generator` — `docs/concepts/macros.md`

Do not call bundle networks, cables, build notes, part libraries, or
post-harness instances. Those are the harness script.


## Order

`system.build()` already called `channel_map.new()` before this script
runs. One row per channel endpoint. Do not call `channel_map.new()` again.

1. `channel_map.map` or `channel_map.force` for patches I named. A key is
   `(device_refdes, channel_id)` for one endpoint, or
   `(device_refdes, channel_id, repeat_channel_id)` for one face of a
   passthrough. Both ends of a patch are in the same group of connected
   harnesses.
2. `channel_map.map_unmapped_compatibles_alphabetically()` only if I said
   to auto-map what is left.
3. `channel_map.flatten()`
4. `passthrough_map.new()`, then any `passthrough_map.route()` hops I
   named, then `passthrough_map.resolve()`
5. `circuits_list.new()`
6. `system_utils.create_instances_from_circuits_list()`
7. The design checks, channel-type colors, and cable recommendations
   already in the stock script. Change them from what I said. Cable
   rules follow "Connector and cable selection". Do not invent a cable
   MPN.
8. The stock BOM step: mark `device`, `harness`, and `system` instances
   with `bom_line_number` `True`, then
   `instances.assign_bom_line_numbers()`. Do not mark circuits.
   Their MPN is a cable recommendation for the harness BOM.
9. The trace overlays already in the stock script, then any overlay I
   asked for. See "Trace overlays". They come after
   `assign_bom_line_numbers()`, because a harness trace shows its BOM
   line number.
10. `subsystem_symbol`, then `bom_table_bottom_up` (from
   `"macros/drawing_artifacts"`), then `pdf_generator` (also from
   `"macros/drawing_artifacts"`). The ICD is written after
   build instructions, so a subsystem symbol needs a second build after
   an ICD change.
   `bom_table_bottom_up` takes `per_instance_disclosure`, a dict of
   `{refdes: {column header: value}}` built with a loop just before
   the call. The stock loop shows each device's `ip_address` answer
   (`instances.configuration_value(instance, "ip_address")`).
   - A value can be any instances-list column, a value read from a
     file in `instance_data/device/{refdes}/` (needs `import os`), or a
     number worked out in Python.
   - Only devices, harnesses, and subsystems are on the BOM. Entries
     for other instances are ignored.
   - The total row sums a column only when every value on that BOM
     line is a number. Recipes, with examples: "Disclosure recipes" in
     `docs/concepts/macros.md`.
11. `connector_chooser` and `m85049_chooser` at the end of the file, as
   module-level functions. A harness calls them by those names. Write
   the mating part here, or forward to the company file. See
   "Connector and cable selection".


## Trace overlays

A trace overlay draws instances as traces over the block diagram. The
console shows each one under View, and a PDF sheet can print it.
`trace_overlays.draw(name, tree, ...)` writes `trace_overlays/{name}.svg`.
The stock script draws `skinny-channels`, `skinny-circuits`,
`skinny-harnesses`, `signal-flow`, `harness-channel-circuit`, and three
`print-` overlays. Keep the ones the sheets use. Change `signal-flow`
when I ask how channels are grouped in Analyze.

### The tree

```python
{segment id: {instance name: {instance drawn inside it: {...}}}}
```

- `trace_overlays.segments()` lists every segment: each harness wire and
  each bus segment on the block diagram.
- `trace_overlays.on_segment(segment, item_type=...)` lists the instances
  routed over one segment. A harness-channel on a bus is routed over that
  bus's segments.
- Instances listed straight under a segment sit side by side on it.
  Instances listed under an instance are drawn inside its trace.
- A trace is drawn only on the segments it is listed on. List it on every
  segment of its route, or it is cut off.
- Only `harness`, `harness-channel`, `circuit`, and `channel` instances can
  be drawn. A parent must be one of those, or a combined trace. There is
  no grouping node that is not an instance.
- `formats={item type: {...}}` sets the line width, lane width, font size,
  and turn radius of each item type, in points.

The stock `signal-flow` section builds its tree in three steps. Follow
the same steps for a new rule:

1. `instances_to_plot`: for each instance, `{}` to draw it on its own, or
   `trace_overlays.combine(...)` to draw it as part of a combined trace.
2. `hierarchy_rules`: which item type is at each level, and which column
   names the instance it is drawn inside.
3. A loop over the segments that places each instance at its level.
   It copies each marker, so a marker is never shared between segments.

Change steps 1 and 2. Leave the loop as it is.

### Combining traces

Put `trace_overlays.combine("name")` where the instance's inner dict would
go. On that segment the instance is not drawn. One trace named `name` is
drawn instead.

- Instances give one combined trace only when they are marked with the
  same name **and** sit under the same parent on that segment. The same
  name under two different harnesses gives one trace in each harness.
- Marked at the top level (parent is the segment), the same name merges
  instances from different harnesses. This is how traces from different
  harnesses on one bus become one trace.
- Every instance in one combined trace must be the same item type. A
  harness and a harness-channel cannot be one trace. To show "these
  harnesses and their channels as one", combine the harnesses into one
  trace and their harness-channels into a second trace inside it.
- Instances listed inside a marker are drawn inside the combined trace.
- The combined trace takes the color of its first instance, in
  instances-file order. Pass `appearance={"base_color": "#RRGGBB"}` to
  set it.
- Passthrough crossings are not drawn for a combined trace.

### Example: group harnesses by the channels they carry

I asked: every harness whose channels are all channel type 3 or 4 is one
trace, and its channels are one trace inside it. Add this to step 1 of
`signal-flow`, above the other branches:

```python
# Harnesses whose every harness-channel is channel type 3 or 4.
types_3_and_4 = [
    str((3, "https://github.com/harnice/harnice-general-library")),
    str((4, "https://github.com/harnice/harnice-general-library")),
]
channel_types_of_harness = {}
for instance in instances.read():
    if instance.get("item_type") == "harness-channel" and instance.get("harness") != "<unmated>":
        channel_types_of_harness.setdefault(instance.get("harness"), []).append(
            instance.get("this_channel_from_channel_type")
        )
type_3_and_4_harnesses = [
    harness
    for harness, channel_types in channel_types_of_harness.items()
    if all(channel_type in types_3_and_4 for channel_type in channel_types)
]

# In the step 1 loop:
if instance.get("item_type") == "harness" and instance.get("instance_name") in type_3_and_4_harnesses:
    instances_to_plot[instance.get("instance_name")] = trace_overlays.combine("type 3+4 harnesses")
elif instance.get("item_type") == "harness-channel" and instance.get("harness") in type_3_and_4_harnesses:
    instances_to_plot[instance.get("instance_name")] = trace_overlays.combine("type 3+4 signals")
```

The harnesses are at level 1 with no parent, so the same name makes them
one trace. Each harness-channel goes inside its harness's marker, so on
each segment all of them sit under the one combined harness trace and
become one channel trace. A harness with no harness-channels is not in
the list. `<unmated>` is not a harness, so leave it out.

Compare channel types with `str((number, library url))`, as the instances
file stores them, or parse the cell with `chtype.parse`.


## Run the build

Do not run `build.py`. From the system revision folder:

    harnice -b

If `harnice` is not on PATH, and you already cloned
https://github.com/harnice/harnice-cli, stay in the revision folder and run:

    python3 /path/to/harnice-cli/src/harnice/__main__.py -b

If you can run that command, run it. A traceback is the review: fix
`build.py` and run it again.

If you cannot run a command, give me the script and tell me to click
Build and paste the error text back. Do not invent an exit code.


## Reading a placed device's configuration

This script does not receive a `configuration` dict. Harnice has already rebuilt each placed device. Read a placed device's answers for any reason, including a setup note the build would otherwise ignore. Choosing a `channel_map.map` is one example. Read the BOM row. The page is `docs/concepts/reading_device_configurations.md`, section "From the system build instructions".

    import json
    text = ""
    for row in fileio.read_tsv("bom"):
        if row["device_refdes"] == refdes:
            text = (row.get("configuration") or "").strip()
            break
    answers = json.loads(text) if text else {}
    value = answers.get(variable)

`value` is a string, a number, `True`, `False`, `None`, or a list of strings. A `json`, `yaml`, or `toml` field is still the document text. Parse that string again for the data inside it. An empty cell means that instance has no saved answers. The device's own build script is the other section of that page: there the name is `configuration["field_id"]`, and those structured fields are already parsed. A program outside Harnice uses the page section "From another program".


## Done

- [ ] The revision is a system, and you edited that `build.py`
- [ ] You did not write harness network code, a device signals list, or a part family
- [ ] A stock section you removed is one the project does not need, and `harnice -b` still succeeds
- [ ] Every Harnice call is on a page this skill lists, with arguments from that page
- [ ] Connector and cable rules are in the company standards file I chose, or in this `build.py` after the warning about project-level rules
- [ ] A trace overlay rule changes only what is plotted and the hierarchy rules, and each combined trace has one item type
- [ ] Decisions I made are comments in the file
- [ ] An agent build exited 0. A chatbot told me to click Build and paste the errors back
