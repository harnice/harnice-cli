---
name: build-api-updates
description: >-
  Update an existing Harnice build.py (harness, system, device, part, or any
  project) to the current build API: functions that moved, were renamed or
  removed, changed what they return, or gained arguments, and project file
  keys that were renamed. Use when a build fails with an AttributeError,
  NameError, or TypeError on a Harnice call, or with an error naming an old
  key, when I ask to upgrade or migrate build instructions or an old
  project, or when a build was written for an older Harnice. Writing new harness build instructions uses
  the harness-build skill. Follow this skill when it is the best match. Do
  not ask which skill to follow. If the request is not clear, ask for
  clarification.
---

# Update build instructions to the current build API

Follow this skill when it is the best match for what I asked. Do not ask which skill to follow. If it is not clear what I am asking, ask me to clarify.

Before you follow the rest of this skill, pull the latest `main` from the skills repository, https://github.com/harnice/harnice-cli. Check out `main` in that clone and pull. Read this file again after the pull. If you cannot pull, stop and tell me to pull that repository to the latest `main`. Wait until I have, then read this file again from that `main`.

## How to update a build.py

- Open the project's `build.py`. Search it for every call named in the
  change log below.
- Apply each matching entry, oldest first, so a call that changed twice
  ends up at its newest form.
- Some entries also rename a key in project files, such as
  `attributes.json`. Make those edits before you build, in every file the
  entry names, including the ones under `instance_data/`. This is the only
  time you edit a file under `instance_data/` by hand.
- Change only the calls an entry names. Keep my own rules, values,
  comments, and layout.
- For an entry marked **behavior**, read what changed and check that the
  script still does what I meant. Ask me before you change logic.
- Build the project. Fix any call the build still reports, then build
  again until it succeeds.
- Do not edit or commit generated files (`instances.json`, `networks/`,
  `instance_data/`, drawings) to make the build pass. Tell me which files
  the build changed.
- Tell me which entries you applied, and which **behavior** entries need my
  decision.

A function is in the public build API when a build script can call it by
name: anything without a leading `_` in `fileio`, `state`, `cli`, and the
list, utility, and channel-type modules that the build runner provides.
The stock build instructions in `src/harnice/defaults/` are part of it too.

## Change log

Newest first. Each entry has the date, the pull request, what changed, and
how to update a script.

### 2026-12-19 — branch 1702-release-ticket-updates: release ticket link

**Added** `release_ticket_url`, a revision history column for the web address
of the release ticket. `releaseticket` is still the text. Fill both in on the
revision history page: `rev_history.overwrite` raises on either one. The
`revision_history_table` macro has a TICKET column, and the cell is a link in
the PDF. The table is 0.75 in wider, so check that it still fits on its PDF
page.

**Added** `svg_utils.table` takes `{"text": "T-100", "url": "https://..."}` as
a cell. It prints as a link, and is clickable in a PDF made by the
`pdf_generator` macro.

No script needs an edit. An existing project keeps its own copy of each macro.
To get the ticket column and the link, delete `revision_history_table.py` and
`pdf_generator.py` from their folders under `instance_data/macro/` and build.
Ask me first if I changed either copy.

### 2026-12-18 — branch 1658-subsystem-trace-overlays: copied SVG groups keep their namespaces

**Behavior** `svg_utils.find_and_replace_svg_group` also declares the namespace
prefixes the copied content uses (such as `xlink`) on the destination file's
root tag. Before, a PDF page that held a physical drawing was not valid XML,
and the build printed `Namespace prefix xlink for href on image is not
defined`. No edit is needed.

### 2026-12-18 — branch 1658-subsystem-trace-overlays: subsystem symbols carry every trace overlay

**Behavior** The `subsystem_symbol` macro copies every overlay in
`trace_overlays/` into the symbol's system diagram, in place of the last
build's channel and circuit traces. One shows: `skinny-channels` when
`show_channel_traces` is True, else `skinny-circuits` when
`show_circuit_traces` is True, else none. When that overlay was not drawn, the
first one by name shows. While an overlay shows, the symbol hides its wires,
mating connectors and harness labels.

Trace overlay in the placed subsystem's properties sets what it shows in the
parent: adopt (the default), none, or one overlay by name. Adopt shows the
overlay the parent shows, in Analyze and on each sheet, or none when the symbol
does not have it. With none, the symbol's plain wires show.

**Added** `system_symbol_utils.adopt_trace_overlays(diagram_text, names)`. It
sets the subsystems in a block diagram to follow a sheet that shows the
overlays in `names`. `block-diagram-svg-exporter` calls it, so pull that macro
again in existing projects. A custom sheet macro should call it on the block
diagram text before drawing.

No call changes. Run `subsystem_symbol` after the `trace_overlays` calls, as the
stock build instructions do, or the symbol misses the overlays drawn after it.
The symbol also names each device inside it (`data-harnice-refdes`), so the
parent's Analyze view can open them one by one. Rebuild the subsystem, pull it
again and build the parent to get this.

A build that draws no overlays gives the same
symbol as before.

### 2026-12-18 — branch subsystems-in-physical-model: subsystems are in the physical model

**Behavior** A subsystem placed in a system is one rigid solid in that
system's physical model, from the `assembly.step` of its imported revision.
Before, it was left out.

- `physical_assembly.list_device_nodes(source)` also returns every node of
  each placed subsystem, named `<subsystem_refdes>.<node_id in that system>`
  (`AMP.MIC1.J1`, `AMP.N1`).
- `physical_assembly.list_segments(source)` also returns the segments routed
  inside each placed subsystem, named `<subsystem_refdes>.<segment_id>`. Those
  have a `subsystem` key with that refdes.
- `physical_assembly.sync_device_nodes()` writes both to the system's
  `available_network.json`.
- The `physical_model_drawing` macro draws subsystems. Add the refdes to
  `hidden_instances` to leave one out.
- A subsystem's row in the instances file has `3d_translate`.

The stock harness script needs no edit. A script that must route without a
subsystem skips it in both loops:

```python
if device_node["node_id"].startswith("AMP."):
    continue
```

A script that splits a node id at its first or last `.` must read the node's
`mate` (`{"device": "AMP", "mate": "MIC1.J1"}`) instead. A node where several
device nodes meet also has `mates`.

**Behavior** `physical_assembly.discover(revision)` takes the system's
revision folder. Change `discover(os.path.join(revision, "instance_data",
"device"))` to `discover(revision)`. `discover()` is the same call as before.
The list also has subsystems. Each item has `kind`, `"device"` or `"system"`:
check it in a script that wants devices only.

### 2026-12-17 — branch 1692-notes-should-wrap-in-the-table: table text wraps

**Behavior** `svg_utils.table` wraps cell text at spaces when it is wider than
its cell, and makes the row taller when the wrapped lines need it. Before, the
text ran past the cell border. This covers every table macro, such as
`build_notes_table`, `revision_history_table`, and `bom_table_bottom_up`.
`row_height` is now the smallest height of a row. Text that fits prints as
before, and a single word wider than its cell is not split. The arguments did
not change. A script that places something by adding up `row_height` values
must read the row positions from the finished SVG instead. A table with
wrapped text is taller, so check that it still fits on its PDF page.

### 2026-12-17 — #1685: malformed channel types are named in the error

**behavior** Every `chtype` function raises `ValueError: malformed channel
type: '...'` for text that is not a channel type, and for a malformed entry in
`compatible_channel_types`. Before, the error was a `TypeError`,
`SyntaxError`, `IndexError`, or an unrelated `ValueError`. `chtype.parse` still
returns `None` for a blank value. The other functions raise on one. Drawing a trace whose
channel type is malformed, or whose library cannot be found, now stops the
build unless the instance has its own `base_color`. Before, it drew the rainbow
placeholder. Correct the channel type where it is set. A script that catches
`TypeError` or `SyntaxError` from `chtype` must catch `ValueError`.

**behavior** `circuit_utils.squeeze_instance_between_ports_in_circuit` skips
instances with no `circuit_port_number` instead of failing on them. No change
is needed.

### 2026-12-16 — #1665: channel trace art follows the channel type direction

**behavior** A blank `channel_trace_device_endpoint_style` now reads from the
channel type's `direction` (`signals_list.CHANNEL_DIRECTION_DEVICE_STYLES`):
`in` (also `input`, `rx`, `sink`, `load`, ...) draws `input`, `out` (also
`output`, `tx`, `source`, `supply`, ...) draws `output`, and a both-ways
direction (`bidirectional`, `inout`, `i/o`, `duplex`, ...) or a blank one
draws `square`. An unlisted direction still draws `input`. Channels of `out` types used
to draw `input` unless the build set `output`.

A `build.py` that sets `channel_trace_device_endpoint_style="output"` on an
`out` channel, or `"input"` on an `in` channel, may drop that argument.
Keep any value that differs from what the direction now gives.

### 2026-12-15 — branch 1624-imaginary-passthrough-ids: imaginary passthrough channels get their own id

**Behavior** `passthrough_map.resolve()` numbers the imaginary channels it
adds per passthrough device. When several channels cross a full disconnect,
they now get `imaginary-satisfaction-1`, `-2`, `-3` instead of all getting
`imaginary-satisfaction-1`. Each new one takes the lowest number not yet
used on that device. The `satisfaction` column is unchanged: it is still the
step in the channel's route. Routing is unchanged.

A `build.py` that pasted `intended_channel_id='imaginary-satisfaction-1'`
for several channels on the same device from an old
`manual_map_passthrough_python_equiv` column should give each of those
`passthrough_map.route()` calls a different number. Copy the new values from
`maps/passthrough.tsv` after a rebuild.

### 2026-12-12 — #1656: part drawings and round CAD solids

**Added** `cad.revolve(model, stations)`, `cad.prism(model, x0, x1, profile)`,
and `cad.sweep(model, points, radii)`. Each adds a solid to a `cad` model, in
inches, and returns a `Body`. `revolve` spins `(x, radius)` stations about
the X axis. `prism` extrudes a `(y, z)` outline from `x0` to `x1`. `sweep`
runs a round tube along a polyline.

**Added** the `part_drawing` module: `new`, `rect`, `polygon`, `circle`,
`revolve`, `sweep`, `line`, `flagnotes`, and `save`. It draws a part's side
view in inches in the part frame and writes `drawing.svg`. `flagnotes`
returns flagnote `csys_children` aimed at the drawn outline.

No existing `build.py` needs a change. A part family generator that wrote
its own SVG helpers and called `step_utils.write_revolution_step` can keep
working. To move it over, replace those calls with `part_drawing` and
`cad`, convert millimetre stations to inches, and save the STEP with
`cad.save_step`.

### 2026-12-09 — branch 1618-adding-a-new-page-andor-changing-the-name-cleared-pdf-setup: PDF pages keep their drawings

**Behavior** `build_utils.run_macro("pdf_generator", …, page_setup=…)` now
moves each page's drawing file before the macro runs. The files live in
`instance_data/macro/<artifact_id>/page_svgs/` and are named
`<position>-<page name>-user-editable.svg`. A new file there,
`page_order.json`, lists the page names from the last build in order.

- A page that moved keeps its drawing under its new position.
- A renamed page takes the drawing of the page that was at the same
  position, when that old name is no longer in `page_setup`.
- An existing file at the new name is never overwritten.

No `build.py` edit is needed. Before this, renaming or reordering pages left
the old drawing behind and started the page blank. A script that copied or
renamed page files itself to work around that should drop that step.

### 2026-12-07 — branch 1633-ferrules-on-flying-leads-should-gather-cable-awg-automatically: ferrules on flying leads

**Added** a new section, "ADD FERRULES TO FLYING LEADS", in the default
harness build instructions, right after
`cable_utils.map_cables_and_conductors_to_segments()`. It runs after cables
are assigned because a ferrule's size depends on the conductor's AWG. Every
conductor end at a harness connector whose mpn is `"flying leads"` gets a
`terminal` instance named `"<cavity>.ferrule"`, picked by
`cable_utils.conductor_gauge` from `ferrule_mpn_by_awg`.

To get this in an older harness `build.py`, copy that section from
`src/harnice/defaults/harness_default_build_instructions.py` into the same
spot. If the script already adds terminals to those flying leads, set
`add_ferrules_to_flying_leads = False` or remove the old terminal loop, so a
cavity does not get both.

### 2026-12-03 — branch trace-overlays (#1602): trace overlays are drawn from build instructions

**Added** `trace_overlays`, a module for system builds. A script builds a
dict of what is drawn on each segment of the block diagram,
`{segment id: {instance name: {instance drawn inside it: {...}}}}`, and passes
it to `trace_overlays.draw(name, tree, ...)`, which writes
`trace_overlays/{name}.svg`. `trace_overlays.segments()` lists the
segment ids and `trace_overlays.on_segment(segment, item_type=..., ...)` lists
the instances routed over one (filters as in `trace_overlays.select`).
Harnesses, harness-channels, circuits and channels can be listed. Formatting
(`line_width`, `lane_width`, `font_size`, `min_label_length`,
`min_turn_radius`, in points, and `print_scale`) is passed to each call, and
`formats={item type: {...}}` sets it per item type;
`svg_utils.trace_overlay_style` is not read. `channels_tree()`,
`circuits_tree()` and `harnesses_tree()` return the dicts the console's
Analyze views showed; draw `channels_tree()` with `junctions=True` to add the
multi-channel junctions.

**Behavior** System build. The build empties `trace_overlays/` before the
build instructions run. When the build instructions draw any of
`skinny-channels`, `skinny-circuits` or `skinny-harnesses`, the block diagram's
`applied-traces` layers are those overlays, and `svg_utils.trace_overlay_style`
no longer affects them. A `build.py` that draws none of them is unchanged.
To move a `build.py` onto overlays, add, after the instances are final
(before `GENERATE OUTPUTS` in the stock script):

```python
trace_overlays.skinny_channels(style={"line_width": 1.5, "lane_width": 5, "font_size": 3, "min_label_length": 125 * 72 / 96, "min_turn_radius": 2.25})
trace_overlays.skinny_circuits(style={"line_width": 1, "lane_width": 4, "font_size": 1.8, "min_label_length": 125 * 72 / 96, "min_turn_radius": 2.25})
trace_overlays.skinny_harnesses(style={"line_width": 1.5, "lane_width": 5, "font_size": 3, "min_label_length": 125 * 72 / 96, "min_turn_radius": 2.25})
```

`style` is the only argument, and a key left out comes from
`trace_overlays.SKINNY_STYLE`. These are the stock script's sizes: 3 pt labels, only
on segments at least 125 diagram px long (`125 * 72 / 96` pt); circuits use
1.8 pt labels. Channel and harness lanes are 5 pt apart and circuit lanes 4 pt, so their
labels (a box 1.64 times the font size tall) do not overlap. The old default style drew 1.125 pt harnesses and 4 pt
labels.

On each segment, the traces listed straight under it sit side by side and
the traces listed under a trace are packed inside its lane, and so on down. A
trace is drawn over exactly the segments it is listed on, and may sit inside a
different trace (or none) on each. On each segment a parent is drawn wide enough
to hold what it carries there, tapering where that changes between segments.
Parents paint before what they carry, and when
anything is nested every trace turns on the same circles (the largest
`min_turn_radius`). An instance listed over its whole route is drawn as on its
own; listed over part of it, it is drawn over those segments, split at every
branch. Give an instance
`trace_overlays.combine("name", appearance=None)` in place of its inner dict and
it is not drawn on that segment; one trace with that name is drawn for every
instance so marked under the same parent. Where two or more of them end at one
connector, or one carries on through the device to its other connector, each has
its own trace and end label there, up to where it joins the combined trace.

When anything is nested, or a combined trace is broken out that way, a trace and
its end label start just past the end label of the trace it is drawn inside.
Harness and combined traces branch in curves instead of a dot, and passthrough
crossings are painted over the harness but under its end labels.

A harness whose design exists and that has a `bom_line_number` gets that number in
a circle on its refdes labels, when nothing is drawn inside anything. Call
`instances.assign_bom_line_numbers()` before drawing the overlays. An older
`build.py` may assign the numbers later; move that section up. A harness with no
segment as long as `min_label_length` still gets one refdes label, where it has the
most room.

**Behavior** Traces that share a route are ordered by channel, then by the
channel type's signal order, in the direction the signal flows (a channel mapped
from an input runs the other way). A channel's `pos` and `neg` circuits now sit
the same way round wherever they run. Before, they were ordered by name in each
circuit's own direction of travel.

**Added** `svg_utils.draw_segments_across_paths(..., lane_layout=None,
paths_out=None, end_labels_out=None)`: `paths_out` fills in each trace's segments without drawing,
`lane_layout` draws with lane offsets worked out by the caller, and
`end_labels_out` collects the end labels so the caller can layer them.

**Added** to the stock system build instructions: a `signal-flow` overlay for
the console's Analyze mode. On each segment, each harness (6 pt) carries the
harness channels it has there (3 pt); a harness channel with no harness on the
segment is drawn on its own. It too labels only segments at least 125 diagram
px long.

The stock `signal-flow` combines the harness channels of general library channel
type 2 into one trace per harness named "type 2 signals". Remove that `if` branch
to draw every channel.

**Added** to the stock system build instructions: a `harness-channel-circuit`
overlay (circuits inside their channels inside their harnesses), the
`print-channels`, `print-circuits` and `print-harnesses` overlays sized for a PDF
sheet, and four block diagram sheets: `block-diagram-1` to `-4` print channels,
circuits, harnesses and `signal-flow`. They hide the boundary, the harness lines
and the mating connectors. The stock script had one sheet, with channels and
circuits on it.

**Behavior** The stock system build instructions
(`system_default_build_instructions.py`) now make those three calls. They no
longer call `svg_utils.regenerate_trace_overlays` before the block diagram
sheet, or save and restore `svg_utils.trace_overlay_style` around the outputs.

**Behavior** On a system block diagram, when no minimum label length is set
(`min_label_length=None` in `trace_overlays`, `min_label_segment_length=None`
in `svg_utils.trace_overlay_style`), channel and circuit traces label only
segments twice as long as before: `2 × max(15, span / 80)` diagram units.
Harness traces, and harness projects, keep `max(15, span / 80)`.

**Behavior** Junction dots on harness traces are as wide as the harness trace
(they were twice as wide); channel junction dots stay twice the trace width.
Every junction dot is a plain circle filled with its traces' base color (blue
when they differ), with no outline. With
`harness_label_font_size=None`, harness label boxes are still two harness
trace widths tall.

**Behavior** The `block-diagram-svg-exporter` macro. When the build
instructions drew any `skinny-` overlay before the macro runs, the sheet's
channel, circuit and harness traces are those overlays, and
`svg_utils.trace_overlay_style` (including `regenerate_trace_overlays`) no
longer changes the sheet. To restyle the sheet, change the `style` of the
`trace_overlays.skinny_*` calls. A `build.py` that draws no `skinny-` overlay gets the same sheet as before.

**Added** `overlays=[...]` on `block-diagram-svg-exporter`: a list of overlay
names drawn earlier in the build instructions. The sheet draws exactly those,
first listed at the bottom, in place of the channel, circuit and harness traces.
Leave out `show_channel_traces`, `show_circuit_traces` and `show_harness_traces`
with it (passing one raises). Draw them with `print_scale` equal to the sheet's
`scale`.

```python
trace_overlays.draw("signal-flow", trace_overlays.channels_tree())
build_utils.run_macro(
    "block-diagram-svg-exporter",
    "macros/system_artifacts",
    "https://github.com/harnice/harnice-general-library",
    artifact_id="signal-flow-sheet",
    overlays=["signal-flow"],
)
```

**Behavior** Stock system build instructions: one block diagram sheet for
each trace overlay they draw (`block-diagram-1` to `-8`: print-channels,
print-circuits, print-harnesses, signal-flow, harness-channel-circuit and the
three skinny- overlays), from one loop over `sheet_overlays`. Sheets 1 to 4 are
as before. A `build.py` copied from them needs no edit.

**Added** `setback` on the `trace_layout_visualizer` macro: inches of harness,
at full size, to start each conductor or cable trace back from both of its
ends. Default 0. The stock harness build instructions pass `setback=3` to
`conductor_layout-1` and `cable_layout-1`; add it to those calls in an
existing `build.py` to match.

**Behavior** `block-diagram-svg-exporter` with `overlays=[...]`: the sheet
shows only the block diagram's devices under the overlays. `show_harnesses`,
`show_mating_connectors` and `show_harness_labels` are `False` unless set; pass
`True` to keep the wires, mating connectors or harness labels.

**Added** `setbacks={level: points}` on `trace_overlays.draw`: end traces
back from the device connectors they end at, along the trace, one distance for
each level of hierarchy (1 for traces listed straight under a segment, 2 inside
them, and so on), each measured from the connector. Every end of a level ends
on one line. A level not listed ends at the connector. An end lands where the
lanes run straight, on a run long enough for its label, and never past a
branch. Nothing changes for a script that does not pass it.

```python
trace_overlays.draw(
    "signal-flow",
    trace_construction,
    setbacks={1: 20, 2: 30},   # harnesses end 20 pt back; channels 30 pt back
)
```

**Behavior** Every trace overlay (`trace_overlays.draw`, the `skinny_*`
overlays, and any other trace drawn on the block diagram) draws the device side
of each trace end at a device connector. The trace ends flat on the connector
point, with connector art on each side of that mating line:
- Where a trace ends is its mating line. The harness's art is the end label,
  running back over the trace from it. Trace end labels are no longer boxes
  centered on the connector.
- The device's art, inside the device, holds what the device calls that end:
  its connector for a harness, its channel for a channel, its contact for a
  circuit. The two meet on a line square to the wire.
- The art is as wide as its trace, never narrower than its text.
- Every trace draws its own art at its own end. Traces drawn inside others end
  at the same line unless their level is set back further, and draw on top.

Blank styles take the defaults: device side and harness side `trapezoidal` and
`round` for harnesses, `input` and `none` for channels, `none` and `round`
for circuits. A `build.py` needs no edit; set the columns below to change them,
for example `output` on the device side of a channel that leaves the device.
Set a column only where the device breaks from the default; leave the rest out.

**Added** Nine optional signals list columns set that art, for each of
`harness`, `channel` and `circuit` traces:
`{type}_trace_device_endpoint_style`, `{type}_trace_device_endpoint_color` and
`{type}_trace_harness_endpoint_style`. Styles are `round`, `trapezoidal`
(chamfered back corners), `square` (a plain rectangle),
`input`, `output` (arrows the way the signal goes) or `none` (nothing drawn,
not even the text); colors are `#rrggbb` or a color name. Give
the harness values on every row of a connector and the channel values on every
signal of a channel endpoint, the same each time. `signals_list.validate()` and
`circuits_list.new()` raise when they differ, or for a value that is not a
style or a color.

```python
signals_list.append(
    channel_id="in1",
    signal="pos",
    connector_id="J1",
    cavity=2,
    channel_type=ch_type_ids["in"],
    device_connector_mpn="XLR3F",
    channel_trace_device_endpoint_style="output",     # same on every out1 row
)
```

### 2026-12-03 — #1625: BOM bubbles on the physical drawing

**Added** `bom_bubbles` argument on the `physical_model_drawing` macro. It
draws each device's BOM line number in a circle beside its name.

**Behavior** `physical_model_drawing`. `bom_bubbles` defaults to `True`, so an
existing call now draws bubbles.

- To keep a drawing without bubbles, add `bom_bubbles=False` to its
  `build_utils.run_macro` call.
- To get bubbles, `instances.assign_bom_line_numbers()` must run before the
  call. An older `build.py` may assign the numbers after the drawing. Move the
  loop that marks `bom_line_number` and the assignment up together. Until
  then, the build prints a warning and draws no bubbles.

The stock system build instructions pass `bom_bubbles=True`.

### 2026-12-02 — branch 1616-node-source-of-truth-dropdown-still-missing-in-device (#1616): a device build cannot overwrite GUI nodes

**Behavior** `cad.save_nodes(model, path)`. It now raises ValueError when the
script placed a node (`cad.node`) whose id is saved in `attributes.json` with
`source` `"gui"`. Before, the build silently replaced the pose set on the
physical model page. The rack macros (`build_rackmount_physical_model`,
`build_rackmount_enclosure`) call it, so they raise too.

It also raises when the model changes or leaves out a saved `"gui"` node.
Before, a script without `cad.keep_gui_nodes` silently wiped the nodes set on
the page. Add this before `cad.save_nodes(model, path)` when it is missing:

```python
saved = physical_body.load_body(path)
if saved:
    cad.keep_gui_nodes(model, saved["nodes"])
```

When a build stops because it also places a GUI node, ask me who owns it:

- The build instructions: on the device's physical model page, set the node's
  **Source of truth** to **Build instructions**, then build again.
- The physical model page: remove that `cad.node` call from the script. A rack
  macro always places its rack-unit nodes, so those ids stay with the build.

**Behavior** stock harness build instructions. A segment's Source of truth in
the available network editor is now a dropdown, like a node's. The error for a
source part segment whose id has a different source of truth now says to set
it back to "Source part", or rename it. Only the message changed. A `build.py`
that copied the old message still works.

### 2026-11-30 — #1609: adopted device nodes turn about Y, not Z

**Behavior** `bundle_network_utils.adopt_device_nodes(network, flip=True)`
now turns each adopted node 180° about its own Y axis. Before, it turned
about Z. The node's X and Z are reversed and Y is kept. Before, X and Y
were reversed and Z was kept.

No call changes. A script that checks the adopted node's rotation, or
that turned the node again about X to undo the old Z turn, must expect the
Y turn instead.

### 2026-11-28 — branch 1578-make-refdes-markers-go-away (#1578): harness refdes lives on its segments

A harness's refdes used to live on a hidden red dot on one of its segments,
a `circle.harness-refdes-marker`. The dot also held the harness's design
fields. Now each harness segment carries the refdes as `data-refdes` on its
own `<line>`, and the design fields live in one `<harness>` record per
refdes. Bus segments never carry a refdes.

Harnice does not read refdes markers. In a block diagram that still has them,
every harness reads as having no refdes: no harness rows on the BOM, and
`mating_harness_refdes` is blank in the system connector list. Update every
block diagram before the first build or the first save from the editor.

**Removed** `circle.harness-refdes-marker` and its group
`<g id="harness-refdes-markers">` in block diagram SVGs. Make these edits
in each `blockdiagram.svg` in the project. Do not edit the generated drawings
under `instance_data/macro/` or a subsystem's `symbol.svg`; the next build
rewrites them. A subsystem's copy under `instance_data/system/*/` comes from
that subsystem's own project: update the subsystem project itself, then pull
it again.

Edit each file as text. Change only the elements named here, and leave the
rest of the file as it is.

- Find the harness segments: every `<line>` whose `class` has
  `harness-wire`. A `<line>` whose `class` has `harness-bus` is a bus
  segment. It gets no refdes and is not part of any harness.
- Group the harness segments into harnesses. Two harness segments are in the
  same harness when they share an end point: `x1,y1` or `x2,y2` of one equals
  `x1,y1` or `x2,y2` of the other. Keep joining until no more segments join.
- For each marker with a non-empty `data-refdes`, find the segment nearest its
  `cx,cy`, harness or bus. Skip the marker if that segment is a bus segment
  or is more than 8 units away.
- Set `data-refdes` to the marker's `data-refdes` on every segment in that
  segment's harness. Put the attribute right after `class`.
- If one harness gets two different refdes from two markers, stop and ask
  me which one it keeps.
- For each refdes whose marker has any of `data-pn`, `data-mfg`,
  `data-lib-repo`, `data-lib-subpath`, `data-rev`, or `data-design-exists`,
  write one `<harness>` record. Rename the attributes like this:
  `data-pn` → `mpn`, `data-mfg` → `mfg`, `data-lib-repo` → `lib_repo`,
  `data-lib-subpath` → `lib_subpath`, `data-rev` → `rev`,
  `data-design-exists` → `design_exists`. If two markers have the same
  refdes, the first one in the file with a `data-pn` gives the fields.
- Put the records in a `<g id="harness-definitions">` inside
  `<g id="harnesses">`, where `<g id="harness-refdes-markers">` was:

  ```xml
  <g id="harness-definitions">
    <harness refdes="H1" mpn="test-harness-1" lib_repo="https://github.com/harnice/harnice" lib_subpath="tests/" rev="1" design_exists="TRUE" />
  </g>
  ```

  With no records, write the empty group as `<g id="harness-definitions" />`.
- Delete `<g id="harness-refdes-markers">` and every circle in it.
- A harness with no marker keeps no `data-refdes`. The editor shows it with
  "NO REFDES" bars until it gets one.

Then build the project and compare the new `bom` and system connector list
with the ones in git. The harness rows and every `mating_harness_refdes`
must match. Open the block diagram in the editor. There must be no
"NO REFDES" bars, except on harnesses that had no marker, and no red squares
with "!". Tell me about any that remain.

### 2026-11-28 — branch 1596-should-be-able-to-open-projects-that-are-released-just-not-build-them: released revisions open read-only

**Behavior** `fileio.verify_revision_structure()`. It no longer raises when
the open revision has a status (for example `"released"`). It also leaves
that revision's history row alone instead of updating `library_repo` and
`library_subpath`. The build (`harnice -b`) now refuses such a revision
instead, with the same "status is not clear" error. No call changes. A script
that called `verify_revision_structure()` to stop on a released revision must
check `rev_history.info(field="status") != ""` itself.

### 2026-11-27 — branch 1597-node-source-of-truth-should-actually-be-a-dropdown: "source part" source of truth, builds cannot touch GUI nodes

**Renamed** `available_network.SOURCE_SYSTEM_CONTEXT` →
`available_network.SOURCE_PART`. Replace the name in `build.py`.

**Behavior** its value changed from `"source physical model.step"` to
`"source part"`. `physical_assembly.list_device_nodes` and
`physical_assembly.list_segments` tag with it, and `source_of_truth` returns
it for a node with a `mate` tag. A script that compares `source_of_truth` to
the literal `"source physical model.step"` must compare to
`available_network.SOURCE_PART` instead. Old items in `available.json` keep
the old tag until the next build drops them with `keep_only_gui` and writes
them fresh. The console's `"source physical model.step"` routing context (the
3D model file) keeps its name.

**Behavior** `available_network.save(network)`. It now reads the saved
`available.json` first. Every node there whose `source_of_truth` is `"gui"`
must appear in `network` exactly once, unchanged. Otherwise it raises a
`ValueError` that names the node. No call changes. A script that moves,
renames, or deletes a `"gui"` node before saving must stop doing that.

**Behavior** stock harness build instructions. The available network editor's
Source of truth field is now a dropdown, so a node can be set to GUI. The
build still writes every source part node and segment fresh. An object
already in the available network with the same id and the same source of
truth is replaced. One with the same id and a different source of truth
raises a `ValueError`. A `build.py` that copies the stock network section
should replace its `list_device_nodes` loop with:

```python
for device_node in physical_assembly.list_device_nodes(rev_history.info()):
    kept_nodes = []
    for node in available["nodes"]:
        if node["node_id"] != device_node["node_id"]:
            kept_nodes.append(node)
            continue
        if available_network.source_of_truth(node) != available_network.source_of_truth(device_node):
            raise ValueError(f"Node {node['node_id']!r} has a different source of truth")
    available["nodes"] = kept_nodes
    available["nodes"].append(device_node)
```

and do the same for `list_segments`, keyed on `segment_id`.

### 2026-11-23 — branch bus-without-harness-warning: unharnessed bus connectors warn

**Behavior** `harnesses.verify()`. A device connector that a bus ends on,
with no harness, used to stop the build with a `ValueError`. It now prints a
warning and the build goes on. A harness declared with `harnesses.define()`
that ends on no connectors still raises. No call changes. A script that
caught the `ValueError` to find unharnessed bus connectors gets no
exception for them now; read the `Warning:` line in the build output
instead.

### 2026-11-21 — branch 1521-device-mating-connectors-are-nodes (#1521): device mating connectors are nodes

A device's connector points in the physical model were called "mate
connectors" or "mating connectors". They are now **nodes**. A device has a
connector `J1` (in `signals.tsv`) and a node `J1` (in `attributes.json`):
two objects with the same name. "Mate" now means only a link: a fasten in a
system's `physical.json` (`"mates"`, with `{"device", "mate"}` ends), and the
`"mate"` / `"mates"` tag on a network node. Those did not change.

Harnice does not read the old key and gives no error for it. An
`attributes.json` that still has `mate_connectors` reads as a device with no
nodes, and the next device build adds a node at the origin for each
signals-list connector, so every saved pose is lost. Update the project files
before the first build, then the scripts.

**Renamed** key in project files. In every `attributes.json` in the
project, including the copies under `instance_data/` (`instance_data/device/*/`
and their `lib/rev*/` folders in a system), rename the key
`"mate_connectors"` to `"nodes"`. Keep the list as it is. A file without
that key needs nothing. Do not touch `physical.json`: its `"mates"` and
each end's `"mate"` stay. Do not edit `instances.json` or
`instances_w_hrns.json` by hand; the next build rewrites them.

**Renamed** in `cad`. Replace the name and keep the arguments:

| Old call | New call |
| --- | --- |
| `cad.mate(model, ...)` | `cad.node(model, ...)` |
| `cad.keep_gui_mates(model, saved["mate_connectors"])` | `cad.keep_gui_nodes(model, saved["nodes"])` |
| `cad.save_mates(model, path)` | `cad.save_nodes(model, path)` |

`model.mates` is now `model.nodes`.

**Renamed** in `physical_body`:

| Old call | New call |
| --- | --- |
| `physical_body.save_mates(mates, path)` | `physical_body.save_nodes(nodes, path)` |
| `physical_body.load_csys_mates(path)` | `physical_body.load_csys_nodes(path)` |
| `physical_body.drop_build_mates()` | `physical_body.drop_build_nodes()` |
| `physical_body.require_saved_mates()` | `physical_body.require_saved_nodes()` |

`physical_body.load_body(...)` and `physical_body.empty_body()` return
`{"nodes": [...]}` instead of `{"mate_connectors": [...]}`. Replace
`body["mate_connectors"]` with `body["nodes"]`.

**Renamed** in `physical_assembly` and `bundle_network_utils`:

| Old call | New call |
| --- | --- |
| `physical_assembly.list_mating_connectors(source)` | `physical_assembly.list_device_nodes(source)` |
| `physical_assembly.mating_connector_nodes(discovered, placements)` | `physical_assembly.device_nodes(discovered, placements)` |
| `physical_assembly.sync_mating_connector_nodes()` | `physical_assembly.sync_device_nodes()` |
| `bundle_network_utils.adopt_mating_connector_nodes(...)` | `bundle_network_utils.adopt_device_nodes(...)` |

A harness `build.py` copied from the stock one has a loop variable named
`mating_connector`. Rename it to `device_node` along with the call; the
loop body is otherwise the same.

**Behavior:** each device returned by `physical_assembly.discover()` has
`"nodes"` and `"nodes_error"` instead of `"mates"` and `"mates_error"`. Each
device in `physical_assembly.context_markers(...)` has `"nodes"` instead of
`"mates"`. A script that reads those keys must use the new names.

Macros run from the project's own copy in `instance_data/macro/`. A copy of
`build_rackmount_physical_model` or `build_rackmount_enclosure` made before
this change still calls `cad.mate` and stops with an `AttributeError`.
Delete that copy so the build pulls the current one, or make the same
replacements in it.

### 2026-11-21 — #1561: the instances list is now the instances file (instances.json)

**Renamed** modules. Replace the import and every use of the module name;
the function names and arguments are the same:

| Old | New |
| --- | --- |
| `from harnice.lists import instances_list` | `from harnice.lists import instances` |
| `instances_list.read()`, `instances_list.modify(...)`, ... | `instances.read()`, `instances.modify(...)`, ... |
| `from harnice.lists import post_harness_instances_list` | `from harnice.lists import post_harness_instances` |
| `post_harness_instances_list.rebuild()` | `post_harness_instances.rebuild()` |

**Renamed** file keys. Replace the string:

| Old | New |
| --- | --- |
| `fileio.path("instances list")` | `fileio.path("instances")` |
| `fileio.read_tsv("post harness instances list")` | `fileio.read_tsv("post harness instances")` |

A script that names a variable `instances` or `post_harness_instances` now
replaces the module with that variable, and a later `instances.read()` or
`post_harness_instances.rebuild()` fails with `AttributeError: 'list'
object has no attribute ...`. Rename the variable, for example
`instance_rows = instances.read()` and
`post_harness_rows = fileio.read_tsv("post harness instances")`.

**Renamed** argument: `library_utils.pull(..., update_instances_list=False)`
is now `library_utils.pull(..., update_instances_file=False)`.

**Renamed** argument: the `instances` argument of
`bundle_network_utils.adopt_mating_connector_nodes`,
`cable_utils.mapped_segment_hops`, `cable_utils.conductor_od`, and
`cable_utils.conductor_gauge` is now `instance_rows`. Only a call that passes
it by name changes: `instances=...` becomes `instance_rows=...`.

Macros run from the project's own copy in `instance_data/macro/`, which a
build does not replace. A copy made before this change still imports
`instances_list` and stops the build with an `ImportError`. Delete that
copy so the build pulls the current one, or make the same replacements in it.

**Behavior:** the file is `instances.json` instead of `instances.tsv`, and
`instances_w_hrns.json` instead of `instances_w_hrns.tsv`. A script that
opens either file by path must use the new name, or better, the file key.
The old `.tsv` files are not read or deleted.

**Behavior:** columns that hold a dict or list come back as a real `dict` or
`list` from `instances.read()`, not as Python-literal text. Remove any
`ast.literal_eval(...)` or `json.loads(...)` around them, and compare with
`[]` instead of `"[]"`. Pass dicts and lists to `instances.modify` and
`new_instance` as they are, not wrapped in `str(...)`. `attributes_json`
must be a dict for `exclude_from_bom` to count.

**Behavior:** device symbol text is no longer run with Python's `eval`. It
can read `refdes`, `configuration`, and any name `build.py` assigned that
holds plain data (text, numbers, booleans, `None`, lists, tuples, dicts), and
use math, comparisons, `x if c else y`, indexing, a short list of functions
(`abs`, `bool`, `float`, `int`, `len`, `max`, `min`, `round`, `sorted`,
`str`, `sum`) and data methods (`str.upper`, `str.join`, `dict.get`, ...).
Modules such as `fileio`, other attributes, and names starting with `_` are
refused, and the text stays as written with a warning. A symbol that
showed a value worked out with a module must have `build.py` store that
value in a plain name, then show `{name}`. The full list is under "Showing
values on the symbol" in `docs/concepts/device_configurations.md`.

**Behavior:** a conductor's `appearance`, copied from its cable's
`conductors.tsv`, is a dict instead of Python-literal text. A segment
instance's `subdivisions` is a list of `{"percent", "angle", "constraint"}`
dicts instead of JSON text. Remove any parsing around either.

**Behavior:** `device_configuration` is a dict of configuration answers keyed
by field id, not JSON text. `instances.configuration_value(instance,
field_id)` works as before. A script that ran `json.loads` on
`instance["device_configuration"]` must use the dict as it is. A BOM
`configuration` cell that is not valid JSON now stops the build with a
`ValueError` naming the device. Before, `configuration_value` returned `""`
for every field of that device.

**Behavior:** a system pulls each harness with design exists ticked from
that harness's `instances.json`. A harness built before this change has
only `instances.tsv`, so the system build stops with `Required library file
'instances.json' not found`. Untick design exists on those harnesses, build
the system, build each harness, then tick design exists again and build the
system.

### 2026-11-20 — #1560: available network source of truth, chosen network helpers moved

**Moved** from `chosen_network` to `bundle_network_utils`. The old names are
gone. Replace the module name and keep the arguments:

| Old call | New call |
| --- | --- |
| `chosen_network.end_all_segments_in_nodes(...)` | `bundle_network_utils.end_all_segments_in_nodes(...)` |
| `chosen_network.ensure_nodes_exist(...)` | `bundle_network_utils.ensure_nodes_exist(...)` |
| `chosen_network.calculate_possible_sub_networks(...)` | `bundle_network_utils.calculate_possible_sub_networks(...)` |
| `chosen_network.find_network_with(...)` | `bundle_network_utils.find_network_with(...)` |

`chosen_network.save` did not move.

**Behavior:** `bundle_network_utils.calculate_possible_sub_networks` returns
an empty list when no route joins the required nodes. Before, it raised
`ValueError`. A missing required node still raises. Replace a
`try`/`except ValueError` around it with a check for `len(...) == 0`. The
stock check that exactly one solution came back still stops the build.

**Behavior:** the available network editor shows only what is in
`available.json`. It no longer adds the source system's mating connector
nodes by itself, and with no file it shows an empty network. Every node and
segment has a `source_of_truth`: `"gui"` or the routing context id it came
from (`"source physical model.step"` for the source system). A harness
build that adds source system nodes or segments only in memory leaves them
out of the editor. To show them, copy the network section of the stock
harness build (`src/harnice/defaults/harness_default_build_instructions.py`,
from `available = available_network.load()` to
`available_network.save(available)`) over the old section, then put my own
network rules back. Ask me before you replace that section.

**Behavior:** `bundle_network_utils.end_all_segments_in_nodes` leaves a
mating connector node that is alone at its location as it is. Before, it
rebuilt the node and named it from its `mate` tag, which undid a rename by
`adopt_mating_connector_nodes` and dropped `source_of_truth`. When mating
connector nodes share a location, the merged node keeps an adopted name
instead of `{A.J1+B.J2}`. No change is needed unless a script relied on the
old renaming.

**Added** argument: `bundle_network_utils.adopt_mating_connector_nodes(...,
replace_existing=True)`. The default does what it did before. `False`
renames without dropping a node that already has the connector's name, so
`bundle_network_utils.raise_on_duplicate_node_ids` reports the clash.

**Added** fields: `physical_assembly.list_mating_connectors` and
`physical_assembly.list_segments` return items with
`"source_of_truth": "source physical model.step"`. No change is needed.

**Added** calls, no change needed: `available_network.save`,
`available_network.source_of_truth`, `available_network.tag_source_of_truth`,
`available_network.keep_only_gui`, `available_network.GUI`,
`available_network.SOURCE_SYSTEM_CONTEXT`,
`bundle_network_utils.raise_on_duplicate_node_ids`,
`bundle_network_utils.average_location`.
