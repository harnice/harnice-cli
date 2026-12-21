import os

# ===========================================================================
#                HARNESSES DEFINED ON BUSES
# ===========================================================================
# Nominally, draw harnesses in the block diagram as the specific bundles you may
# need, using buses to bundle groups of harnesses into a similar route. However,
# sometimes it is useful to define harnesses themselves with build rules. Route
# buses to your connectors in the block diagram, and add the device mating connectors
# to specific harnesses via code.
#
# Block-diagram-drawn harnesses have their definitions saved in the SVG block diagram.
# Build-instructions-defined harnesses have their definitions saved here. Declare
# them with harnesses.define(). mpn, rev, lib_repo, lib_subpath and design_exists are
# optional; without mpn the build warns and the harness is not on the BOM.
# harnesses.define(
#     "H10",
#     mpn="HRN-0042",
#     rev="1",
#     lib_repo="https://github.com/your-org/your-library",
#     lib_subpath="harnesses",
#     design_exists=True,
# )
#
# End the harness at device connectors on one bus. A drawn harness can also be
# extended onto a bus its run touches.
# harnesses.add_connector([("MIC1", "J1"), ("PRE1", "J3")], "H10")
#
# Every harness has an instance (item_type "harness"). Its appearance colors its
# trace in the Analyze harnesses view: a drawn harness starts with its line
# color, a harness defined here with #808080. To change one:
# instances.modify("H10", {"appearance": {"base_color": "#E24B4A"}})

# stop the build if a device connector on a bus has no harness
harnesses.verify()

# ===========================================================================
#                CHANNEL AND PASSTHROUGH MAPPING
# ===========================================================================
print("Mapping channels between devices...")

# system.build() already called channel_map.new() - one row per channel endpoint.
#
# A patch is two endpoints. Each key is:
#   (device_refdes, channel_id)                        # one endpoint
#   (device_refdes, channel_id, repeat_channel_id)     # two endpoints (a face)
# 3-tuple on a single-instance channel is an error; omitting the repeat on a
# two-instance channel is an error.
# Both endpoints (and any route() hop) must be in the same group of connected
# harnesses. Unmated terminating connectors are in no group.
#
# channel_map.map(from_key, to_key=None, multi_ch_junction_key="")
#
# endpoint -> endpoint:
# channel_map.map(("MIC1", "out1"), ("PRE1", "in1"))
#
# map onto one passthrough face. That face must have no harness, or the
# last hop must be that harness that your channel is routed through
# channel_map.map(("MIC1", "out1"), ("X1", "ch0", "A"))
#
# dual-map: two map() calls to the two faces of the same passthrough.
# consumes both as patch ends; does not write a passthrough-map row.
# channel_map.map(("MIC1", "out1"), ("X1", "ch0", "A"))
# channel_map.map(("SNK1", "in1"), ("X1", "ch0", "B"))
#
# map a channel endpoint to a shared multi_ch_junction_key
# channel_map.map(("MIC1", "out1"), multi_ch_junction_key="jcn1")

# force a 1:1 patch regardless of channel-type compatibility.
# Same signal names compile by name (pos still meets pos).
# Different signal names stay pending until circuits_list.force()
# pairs every from-side signal and drops every unused to-side signal.
# The circuit keeps the from-side name. A from-side signal cannot be dropped;
# swap the endpoints so the extra name is on the to side, then drop it.
# channel_map.force(("MIC1", "out1"), ("PWR1", "in1"))
# circuits_list.force(
#     ("MIC1", "out1"),
#     {"pos": "live", "neg": "neutral"},
#     drop=["earth"],
# )

# remaining single-endpoint channels in the same group of connected harnesses,
# compatible types, alphabetical. Skips every channel with more than one endpoint.
channel_map.map_unmapped_compatibles_alphabetically()

# this system's channel map, plus the channel map imported with every child
# subsystem (recursive). Unmapped rows are omitted. A passthrough with both
# faces mapped as patch ends becomes one row between the outer devices.
# Inside a subsystem, refdes,
# harness groups, junction ids, and connector/harness chains are prefixed:
# subsystem.name, or subsystem.subsystem.name. Channel ids are not.
channel_map.flatten()

print("Routing mapped channels through passthroughs and harnesses...")

# one row per passthrough channel, plus routing context (availables per
# group / from->to type / directionality). Dual-mapped passthroughs are omitted.
passthrough_map.new()

# add manual hops here (after new, before resolve).
# passthrough_map.route(
#     to_from_channel_device_refdes,  # either end of an already-mapped patch
#     to_from_channel_id,
#     intended_device_refdes,         # the passthrough device
#     intended_channel_id=None,       # omit to pick any available channel
#     repeat_channel_id=None,         # face the from-side arrives on; omit to infer
# )
# passthrough_map.route("MIC1", "out1", "X1")
# passthrough_map.route(
#     "MIC1", "out1", "X1", intended_channel_id="ch0", repeat_channel_id="A"
# )

# shortest remaining path; writes chain_of_connectors / chain_of_harnesses
passthrough_map.resolve()

print("Building circuits and adding them to the instances file...")

# expand every mapped patch (and its passthrough path) into conductor circuits.
# multi-ch junction rows become from_channel.signal -> mcj.signal (first type's signals)
circuits_list.new()

# ===========================================================================
#        SEED THE INSTANCES FILE FROM CIRCUITS THAT EXIST SO FAR
# ===========================================================================
system_utils.create_instances_from_circuits_list()


# ===========================================================================
#                 RUN SYSTEM DESIGN CHECKS
# ===========================================================================
connector_list = fileio.read_tsv("system connector list")
circuits = circuits_list.read()

# check for circuits with no connectors
system_utils.find_connector_with_no_circuit(connector_list, circuits)

# check that each imported harness design has the system's connectors and
# carries every circuit the system requires of it. The post harness instances
# list is normally rebuilt after this script, so rebuild it here first.
post_harness_instances.rebuild()
post_harness_rows = fileio.read_tsv("post harness instances")
for bom_row in fileio.read_tsv("bom"):
    if bom_row.get("harness") == "TRUE" and bom_row.get("design_exists") == "TRUE":
        system_utils.verify_harness_conductors_against_circuits_list(
            bom_row["device_refdes"], post_harness_rows
        )

# A mismatch stops the build with system_utils.HarnessDesignError. To accept
# some kinds of problem and still stop on the rest, catch it and re-raise when
# anything unexpected is left. err.problems lists each problem with a "kind"
# and a "message"; the kinds are listed on system_utils.HarnessDesignError.
# For example, to allow circuits that end on a device connector with no cavity:
#
#     try:
#         system_utils.verify_harness_conductors_against_circuits_list(
#             bom_row["device_refdes"], post_harness_instances
#         )
#     except system_utils.HarnessDesignError as err:
#         unexpected = [
#             problem for problem in err.problems
#             if problem["kind"] != "circuit_end_has_no_cavity"
#         ]
#         if unexpected:
#             raise
#         cli.warn(str(err))  # still show the accepted problems
#
# To report every harness before stopping, collect the errors in the loop and
# raise after it instead of raising on the first one.

# ===========================================================================
#              ADD APPEARANCES TO CHANNEL TYPES AND CIRCUITS
# ===========================================================================
print("Assigning colors and recommended cables to channels and circuits...")

# Channel traces use channel_default_appearance from the channel type's
# channel_types.tsv. Circuit traces use signal_default_appearances for
# signal_of_channel_type. The maps below write an instance appearance, and
# an instance appearance that includes base_color replaces that default.
# color -> channel types that should use that color
channel_type_colors = {
    "#D59A10": [
        (1, "https://github.com/harnice/harnice-general-library"),
        (2, "https://github.com/harnice/harnice-general-library"),
    ],
    "#4039A1": [
        (5, "https://github.com/harnice/harnice-general-library"),
    ],
}

# channel type -> signal -> color
circuit_signal_colors = {
    (1, "https://github.com/harnice/harnice-general-library"): {
        "pos": "#E24B4A",
        "neg": "#2E6B9F",
    },
    (2, "https://github.com/harnice/harnice-general-library"): {
        "pos": "#E24B4A",
        "neg": "#2E6B9F",
    },
    (5, "https://github.com/harnice/harnice-general-library"): {
        "chassis": "#4039A1",
    },
}

# apply the above appearances in the instances file as a simple base-color.
for instance in instances.read():
    color = None
    channel_type = instance.get("this_channel_from_channel_type")
    if instance.get("item_type") == "circuit":
        for mapped_channel_type, signals in circuit_signal_colors.items():
            if channel_type == str(mapped_channel_type):
                color = signals.get(instance.get("signal_of_channel_type"))
                break
    if not color:
        for mapped_color, channel_types in channel_type_colors.items():
            if channel_type in [str(t) for t in channel_types]:
                color = mapped_color
                break
    if color:
        instances.modify(
            instance.get("instance_name"),
            {"appearance": {"base_color": color}},
        )

# If you need more specific appearances, you can assign a full appearance dict to an instance like this:
# {
#     "base_color": "#E24B4A",          # required fill
#     "outline_color": "black",         # optional path outline
#     "parallelstripe": ["white"],      # optional stripes along the path
#     "perpstripe": ["red", "white"],   # optional stripes across the path
#     "twisted": "RH",                  # optional "RH", "LH", or None
# }
# example: twisted red/white pos conductor for channel type 1
# circuit_signal_colors[(1, "https://github.com/harnice/harnice-general-library")]["pos"] = {
#     "base_color": "#E24B4A",
#     "outline_color": "black",
#     "parallelstripe": ["white"],
#     "twisted": "RH",
# }
# instances.modify(
#     instance.get("instance_name"),
#     {"appearance": circuit_signal_colors[(1, "https://github.com/harnice/harnice-general-library")]["pos"]},
# )

# ===========================================================================
#              RECOMMEND CABLES ON CIRCUITS
# ===========================================================================
# Write rules at the system level based on system metrics to suggest information that is later consumed by
# downstream harness projects about what cables to apply onto what conductors.

# this_channel_from_channel_type -> library cable fields for instances.modify
circuit_cable_mpns = {
    (1, "https://github.com/harnice/harnice-general-library"): {
        "mpn": "M27500-22SB2T23",
        "lib_repo": "https://github.com/harnice/harnice-aerospace-library",
        "lib_subpath": "M27500",
    },
    (2, "https://github.com/harnice/harnice-general-library"): {
        "mpn": "M27500-22SB2T23",
        "lib_repo": "https://github.com/harnice/harnice-aerospace-library",
        "lib_subpath": "M27500",
    },
}

# signal_of_channel_type -> cable identifier (must be unique in the cable JSON)
circuit_cable_identifiers = {
    "pos": "black",
    "neg": "white",
    "chassis": "drain_wire",
}

# modify the instances file per the above
cable_counter = 1
channel_to_cable = {}  # keep every channel inside its own sequentially-counted cable
for instance in instances.read():
    if instance.get("item_type") != "circuit":
        continue

    channel_type = chtype.parse(instance.get("this_channel_from_channel_type"))
    if channel_type in circuit_cable_mpns:
        channel_group = instance.get("channel_group")
        if channel_group not in channel_to_cable:
            channel_to_cable[channel_group] = f"cable-{cable_counter}"
            cable_counter += 1
        instances.modify(
            instance.get("instance_name"),
            {
                **circuit_cable_mpns[channel_type],
                "cable_group": channel_to_cable[channel_group],
                "cable_identifier": circuit_cable_identifiers.get(
                    instance.get("signal_of_channel_type")
                ),
            },
        )


# ===========================================================================
#                   ASSIGN BOM LINE NUMBERS
# ===========================================================================
# Placed devices, harnesses, and subsystems go on the system BOM. Circuits also
# carry an MPN (the recommended cable above) but belong to the harness BOMs.
for instance in instances.read():
    if instance.get("item_type") in ["device", "harness", "system"] and instance.get("mpn"):
        instances.modify(instance.get("instance_name"), {"bom_line_number": True})
instances.assign_bom_line_numbers()


# ===========================================================================
#                   DRAW TRACE OVERLAYS
# ===========================================================================
# Thin traces of every channel, circuit and harness; the console's Analyze mode
# opens on skinny-channels. Change how each one
# looks here. Every length is in points (125 * 72 / 96 is 125 diagram px).
#   line_width: trace thickness
#   lane_width: distance between neighbouring traces, center to center
#   font_size: label size. A label's box is 1.64 times as tall, so a lane_width
#     of at least that keeps neighbouring labels apart.
#   min_label_length: shortest segment that gets a label
#   min_turn_radius: smallest circle a trace turns on
trace_overlays.skinny_channels(
    style={
        "line_width": 1.5,
        "lane_width": 5,
        "font_size": 3,
        "min_label_length": 125 * 72 / 96,
        "min_turn_radius": 2.25,
    }
)
trace_overlays.skinny_circuits(
    style={
        "line_width": 1,
        "lane_width": 4,
        "font_size": 1.8,
        "min_label_length": 125 * 72 / 96,
        "min_turn_radius": 2.25,
    }
)
trace_overlays.skinny_harnesses(
    style={
        "line_width": 1.5,
        "lane_width": 5,
        "font_size": 3,
        "min_label_length": 125 * 72 / 96,
        "min_turn_radius": 2.25,
    }
)

# SIGNAL-FLOW; display channels over harnesses with channel type 2 combined into a single trace
# Shown in the console under View > Analyze. Each harness is drawn with the
# harness channels it carries inside it, as wide on each segment as what it
# carries there.

# 1. What to plot. {} plots the instance itself. combine() plots one trace for
#    every instance given the same name, in place of those instances.
instance_rows = {}
instances_to_plot = {}
for instance in instances.read():
    instance_rows[instance.get("instance_name")] = instance
    if (
        instance.get("item_type") == "harness-channel"
        and instance.get("this_channel_from_channel_type")
        == str((2, "https://github.com/harnice/harnice-general-library"))
    ):
        instances_to_plot[instance.get("instance_name")] = trace_overlays.combine("type 2 signals")
    elif instance.get("item_type") in ["harness", "harness-channel"]:
        instances_to_plot[instance.get("instance_name")] = {}

# 2. Where each one goes. Level 1 is drawn straight on the segment. "inside" is
#    the column that names the instance a trace is drawn inside; a trace whose
#    "inside" instance is not on the segment is drawn straight on the segment.
#    Everything picked above needs a rule here, and a segment cannot skip a
#    level: the build stops if a level has nothing to plot and something is left.
hierarchy_rules = {
    1: {"item_type": "harness", "inside": None},
    2: {"item_type": "harness-channel", "inside": "harness"},
}

# 3. On each segment, place everything level by level until nothing is left.
trace_construction = {}
for segment in trace_overlays.segments():
    trace_construction[segment] = {}
    placed = {}
    left_to_plot = []
    for name in trace_overlays.on_segment(segment):
        if name in instances_to_plot:
            left_to_plot.append(name)
    level = 1
    while left_to_plot:
        rule = hierarchy_rules.get(level, {})
        left_before = len(left_to_plot)
        for name in list(left_to_plot):
            if instance_rows[name].get("item_type") != rule.get("item_type"):
                continue
            placed[name] = dict(instances_to_plot[name])
            inside = instance_rows[name].get(rule["inside"])
            if inside in placed:
                placed[inside][name] = placed[name]
            else:
                trace_construction[segment][name] = placed[name]
            left_to_plot.remove(name)
        if len(left_to_plot) == left_before:
            raise ValueError(
                f"signal-flow: nothing on segment {segment} is at level {level} of "
                f"hierarchy_rules, but these are left to plot: {left_to_plot}"
            )
        level += 1

trace_overlays.draw(
    "signal-flow",
    trace_construction,
    formats={
        "harness": {"line_width": 6, "lane_width": 9, "font_size": 6 / 1.64, "min_turn_radius": 9},
        "harness-channel": {"line_width": 3, "lane_width": 4.5, "font_size": 3, "min_turn_radius": 4.5},
    },
    min_label_length=125 * 72 / 96,
    # End traces back from the connectors, in points along the trace, one
    # distance per level, each from the connector.
    # setbacks={1: 20, 2: 30},
)

# HARNESS-CHANNEL-CIRCUIT; display circuits over channels over harnesses
# Also under View > Analyze: circuits inside the channels they belong to, inside
# harnesses. No column names a circuit's channel, so work out what each trace is
# drawn inside first. A channel can pass through one harness more than once, so
# its ends have to match too.
columns_shared_with_channel = [
    "harness",
    "channel_group",
    "this_harness_from_device_refdes",
    "this_harness_from_device_connector_name",
    "this_harness_to_device_refdes",
    "this_harness_to_device_connector_name",
]
harness_channel_of = {}
for name, instance in instance_rows.items():
    if instance.get("item_type") == "harness-channel":
        key = tuple(instance.get(column) for column in columns_shared_with_channel)
        harness_channel_of[key] = name

drawn_inside = {}
for name, instance in instance_rows.items():
    if instance.get("item_type") == "harness":
        drawn_inside[name] = None
    elif instance.get("item_type") == "harness-channel":
        drawn_inside[name] = instance.get("harness")
    elif instance.get("item_type") == "circuit":
        # A circuit to a multi-channel junction has no harness channel. It goes
        # straight inside its harness.
        key = tuple(instance.get(column) for column in columns_shared_with_channel)
        drawn_inside[name] = harness_channel_of.get(key, instance.get("harness"))

# On each segment, place each trace once what it is drawn inside is placed, until
# nothing is left. One whose harness or channel is not on the segment is drawn
# straight on the segment.
trace_construction = {}
for segment in trace_overlays.segments():
    trace_construction[segment] = {}
    placed = {}
    left_to_plot = []
    for name in trace_overlays.on_segment(segment):
        if name in drawn_inside:
            left_to_plot.append(name)
    while left_to_plot:
        left_before = len(left_to_plot)
        for name in list(left_to_plot):
            if drawn_inside[name] in placed:
                inside = placed[drawn_inside[name]]
            elif drawn_inside[name] in left_to_plot:
                continue
            else:
                inside = trace_construction[segment]
            placed[name] = {}
            inside[name] = placed[name]
            left_to_plot.remove(name)
        if len(left_to_plot) == left_before:
            raise ValueError(
                f"harness-channel-circuit: on segment {segment}, these are drawn "
                f"inside each other: {left_to_plot}"
            )

trace_overlays.draw(
    "harness-channel-circuit",
    trace_construction,
    formats={
        "harness": {"line_width": 6, "lane_width": 9, "font_size": 6 / 1.64, "min_turn_radius": 9},
        "harness-channel": {"line_width": 3, "lane_width": 4.5, "font_size": 3, "min_turn_radius": 4.5},
        "circuit": {"line_width": 1.5, "lane_width": 2.25, "font_size": 2.25 / 1.64, "min_turn_radius": 2.25},
    },
    min_label_length=125 * 72 / 96,
)

# The PDF sheets print at scale 1 with 4 pt labels, heavier lines and wider turns.
# Only segments at least 150 diagram px long get a middle label.
# On print-harnesses (and skinny-harnesses) that label is the harness refdes, with
# its BOM line number in a circle when the harness design exists.
trace_overlays.draw(
    "print-channels",
    trace_overlays.channels_tree(),
    junctions=True,
    line_width=3,
    lane_width=6,
    min_label_length=150 * 72 / 96,
    min_turn_radius=9,
)
trace_overlays.draw(
    "print-circuits",
    trace_overlays.circuits_tree(),
    line_width=1.5,
    lane_width=6,
    min_label_length=150 * 72 / 96,
    min_turn_radius=9,
)
trace_overlays.draw(
    "print-harnesses",
    trace_overlays.harnesses_tree(),
    line_width=4.5,
    lane_width=9,
    min_label_length=150 * 72 / 96,
    min_turn_radius=9,
)


# ===========================================================================
#              GENERATE OUTPUTS
# ===========================================================================
generate_outputs = True  # change to False if you'd like to skip the outputs generation process
if generate_outputs:
    print("Drawing the subsystem symbol, physical view, block diagram, and PDF...")

    # Each run_macro call is one symbol (switch instances in the console to edit it).
    # scale is applied to the system block diagram primitive in the symbol.
    # Each build replaces that primitive's contents with a new copy of the
    # block diagram and leaves its position. Each show_* flag is one layer:
    # True draws it, False sets display="none".
    # Every trace overlay drawn above goes into the symbol, and one shows:
    # skinny-channels, or skinny-circuits when show_channel_traces is False, or
    # none when show_circuit_traces is False too. A system that places this one
    # sets its own under Trace overlay in the subsystem's properties.
    # Connector pins come from unique ICD connectors. The ICD is written after
    # build instructions, so a second build is required after ICD changes.
    # This macro also runs device signals-list / symbol-pin verification on the ICD.
    scale = 0.1

    build_utils.run_macro(
        "subsystem_symbol",
        "macros/system_artifacts",
        "https://github.com/harnice/harnice-general-library",
        artifact_id="subsystem-symbol-1",
        scale=scale,
        show_boundary=True,
        show_devices=True,
        show_subsystems=True,
        show_harnesses=True,
        show_mating_connectors=True,
        show_external_interface_flags=True,
        show_harness_labels=True,
        show_channel_traces=True,
        show_circuit_traces=True,
    )

    # Orthographic drawing of the physical assembly. One view per call.
    # scale is the drawing scale. lineweight is the sheet stroke in px.
    # bom_bubbles=True draws each device's BOM line number beside its name.
    build_utils.run_macro(
        "physical_model_drawing",
        "macros/system_artifacts",
        "https://github.com/harnice/harnice-general-library",
        artifact_id="physical-1",
        scale=1,
        lineweight=1,
        hidden_instances=[],
        orientation="front",
        bom_bubbles=True,
    )

    # Block diagram sheets: one for each trace overlay drawn above, in this
    # order (block-diagram-1, -2, ...). Each writes {artifact_id}-master.svg for
    # the PDF generator. scale is the drawing scale. Under its overlay a sheet
    # shows only the devices: wires, buses, mating connectors and harness labels
    # are hidden unless their show_* flag is True. Each show_* flag is one
    # layer: True draws it, False hides it.
    sheet_overlays = [
        "print-channels",
        "print-circuits",
        "print-harnesses",
        "signal-flow",
        "harness-channel-circuit",
        "skinny-channels",
        "skinny-circuits",
        "skinny-harnesses",
    ]
    for number, overlay in enumerate(sheet_overlays, start=1):
        build_utils.run_macro(
            "block-diagram-svg-exporter",
            "macros/system_artifacts",
            "https://github.com/harnice/harnice-general-library",
            artifact_id=f"block-diagram-{number}",
            scale=1,
            overlays=[overlay],
            show_boundary=False,
            show_devices=True,
            show_subsystems=True,
            show_external_interface_flags=True,
        )

    # Bill of materials. Each BOM line gets a total row. An instance listed
    # in bom_disclosure also gets its own row under it, with one column per key.
    bom_disclosure = {}
    for instance in instances.read():
        bom_disclosure[instance.get("instance_name")] = {
            "IP address": instances.configuration_value(instance, "ip_address"),
        }
    build_utils.run_macro(
        "bom_table_bottom_up",
        "macros/drawing_artifacts",
        "https://github.com/harnice/harnice-general-library",
        artifact_id="bom-1",
        per_instance_disclosure=bom_disclosure,
    )

    # Each run_macro call is one PDF file.
    build_utils.run_macro(
        "pdf_generator",
        "macros/drawing_artifacts",
        "https://github.com/harnice/harnice-general-library",
        artifact_id="pdf_drawing-1",
        page_setup={
            "pages": [
                {
                    "tblock_mpn": "harnice_tblock",
                    "tblock_lib_repo": "https://github.com/harnice/harnice-general-library",
                    "tblock_lib_subpath": "titleblocks/",
                    "page_size_in": [11.0, 8.5],
                    "tblock_anchor": "bottom-right",
                    "tblock_offset_px": [40.0, 40.0],
                    "text_replacements": {
                        "tblock-key-pagedesc": "block_diagram",
                        "tblock-key-desc": rev_history.info(field="desc"),
                        "tblock-key-pn": state.partnumber("pn"),
                        "tblock-key-drawnby": rev_history.info(field="drawnby"),
                        "tblock-key-rev": state.partnumber("R"),
                        "tblock-key-scale": scale,
                        "tblock-key-sheet": "autosheet",
                    },
                },
            ],
        },
    )


# ===========================================================================
#              FEATURES FOR RELATIVES
# ===========================================================================
# Any other harnice project can import and these functions using build_utils.run_instruction_from_relative().
# The following functions are defaults. Adjust, remove, duplicate them as needed. Features for relatives are
# intended to be used as a cohesive set of rules by any child part such that anything derived from this sytem
# follows the same set of rules.


def connector_chooser():
    # if the device-side connector MPN is x, assign mating connector y
    mating_connector_lookup_table = {
        #       x  :   y
        "XLR3M": {
            "mpn": "NC3FXX",  # Neutrik 3-pin female cable
            "lib_repo": "https://github.com/harnice/harnice-av-library",
            "lib_subpath": "neutrik",
            "lib_rev_used_here": None,
        },
        "XLR3F": {
            "mpn": "NC3MXX",  # Neutrik 3-pin male cable
            "lib_repo": "https://github.com/harnice/harnice-av-library",
            "lib_subpath": "neutrik",
            "lib_rev_used_here": None,
        },
        "DB25F": {
            "mpn": "M24308_4-3T",  # MIL-DTL-24308 25-pin crimp plug, nickel fluorocarbon
            "lib_repo": "https://github.com/harnice/harnice-aerospace-library",
            "lib_subpath": "dsub",
            "lib_rev_used_here": None,
        },
        "DB25M": {
            "mpn": "M24308_2-3T",  # MIL-DTL-24308 25-pin crimp receptacle, nickel fluorocarbon
            "lib_repo": "https://github.com/harnice/harnice-aerospace-library",
            "lib_subpath": "dsub",
            "lib_rev_used_here": None,
        },
    }

    # if the harness connector instance is named x, assign mating connector y
    # regardless of the device-side part number. leave empty unless you mean it.
    connector_by_instance_name = {
        #       x  :   y
        # "J1": {
        #     "mpn": "NC3FXX",
        #     "lib_repo": "https://github.com/harnice/harnice-av-library",
        #     "lib_subpath": "",
        #     "lib_rev_used_here": None,
        # },
    }

    for instance in instances.read():
        if instance.get("item_type") != "harness_connector":
            continue

        instance_name = instance.get("instance_name")

        mate = mating_connector_lookup_table.get(
            instance.get("device_side_connector_mpn")
        )
        if mate:
            instances.modify(
                instance_name=instance_name,
                instance_data=mate,
            )
            continue

        mate = connector_by_instance_name.get(instance_name)
        if mate:
            instances.modify(
                instance_name=instance_name,
                instance_data=mate,
            )
            continue

        # per-position rules (state.harness is the child's system position name):
        # if state.harness == "H01" and instance_name == "P1":
        #     instances.modify(
        #         instance_name,
        #         {
        #             "mpn": "NC3FXX",
        #             "lib_repo": "https://github.com/harnice/harnice-av-library",
        #             "lib_subpath": "neutrik",
        #             "lib_rev_used_here": None,
        #         },
        #     )
        #     continue

        # family choosers (D38999, Mighty Mouse, ...) are in the connector-choosing
        # examples ribbon - insert them here, then continue if they assign an mpn.

        # No rule matched. Keep the harness building with a placeholder.
        # Artwork goes in the general library at
        # connectors/example/EXAMPLE_CONNECTOR/rev1/drawing.svg.
        cli.warn(
            f"connector_chooser could not find a solution for {instance_name}; "
            "using EXAMPLE_CONNECTOR"
        )
        instances.modify(
            instance_name=instance_name,
            instance_data={
                "mpn": "EXAMPLE_CONNECTOR",
                "lib_repo": "https://github.com/harnice/harnice-general-library",
                "lib_subpath": "connectors/example",
                "lib_rev_used_here": None,
            },
        )

# ===========================================================================
#                  REMOVE UNUSED INSTANCE DATA
# ===========================================================================
# Drop instance_data folders whose refdes is no longer in this project.
build_utils.remove_unused_instance_data()
