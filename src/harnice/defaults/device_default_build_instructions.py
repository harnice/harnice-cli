import os

# configuration is a dict keyed by field id from config.yaml.
# Read one answer with configuration["field_id"].
# A standalone build uses the setup defaults. A system rebuild passes that instance's answers.
# json, yaml, and toml fields are already parsed.
# print(configuration["field_id"])

# ---------------------------------------------------------------------------
# Device example: four XLR channels (two in, two out).
# Each channel has one instance, so repeat_channel_id stays blank.
# ---------------------------------------------------------------------------

ch_type_ids = {
    "in": (1, "https://github.com/harnice/harnice-general-library"),
    "out": (4, "https://github.com/harnice/harnice-general-library"),
    "chassis": (5, "https://github.com/harnice/harnice-general-library")
}

xlr_pinout = {
    "pos": 2,
    "neg": 3,
    "chassis": 1
}

connector_mpns = {
    "XLR3F": ["in1", "in2"],
    "XLR3M": ["out1", "out2"]
}

def mpn_for_connector(connector_name):
    for mpn, conn_list in connector_mpns.items():
        if connector_name in conn_list:
            return mpn
    return None

signals_list.new()

for connector_name in ["in1", "in2", "out1", "out2"]:
    if connector_name.startswith("in"):
        channel_type = ch_type_ids["in"]
    elif connector_name.startswith("out"):
        channel_type = ch_type_ids["out"]
    else:
        continue

    channel_name = connector_name
    connector_mpn = mpn_for_connector(connector_name)

    for signal in chtype.signals(channel_type):
        signals_list.append(
            channel_id=channel_name,
            signal=signal,
            connector_id=connector_name,
            cavity=xlr_pinout.get(signal),
            channel_type=channel_type,
            device_connector_mpn=connector_mpn
        )

    signals_list.append(
        channel_id=f"{channel_name}-shield",
        signal="chassis",
        connector_id=connector_name,
        cavity=xlr_pinout.get("chassis"),
        channel_type=ch_type_ids["chassis"],
        device_connector_mpn=connector_mpn
    )


# A passthrough is the same channel_id on exactly two connectors. Every row
# needs a repeat_channel_id, and the two repeats must differ. Use
# harness_connector_mpn when the harness owns that face.
#
#
# How to use the relevant signals list functions:
# signals_list.append(
#     channel_id="ch0",
#     repeat_channel_id="A",
#     signal="pos",
#     connector_id="A",
#     cavity=2,
#     channel_type=ch_type_ids["in"],
#     harness_connector_mpn="XLR3F",
# )
# signals_list.append(
#     channel_id="ch0",
#     repeat_channel_id="B",
#     signal="pos",
#     connector_id="B",
#     cavity=2,
#     channel_type=ch_type_ids["out"],
#     harness_connector_mpn="XLR3M",
# )
#
# How trace overlays draw trace ends at this device: leave these out unless
# the device breaks from the default (harness trapezoidal/round, channel
# from its channel type direction (in: input, out: output, both ways or blank: square)
# and none, circuit none/round). Styles: round, trapezoidal, square, input, output
# (arrows the way the signal goes), none. Give harness_* the same on every
# row of a connector and channel_* the same on every signal of a channel
# endpoint. For example, a channel whose art should not follow its direction:
#     channel_trace_device_endpoint_style="square",
# or a disconnect's faces, which have no device-side art:
#     harness_trace_device_endpoint_style="none",
#     channel_trace_device_endpoint_style="none",
#
# Define the physical model of your device in this section. Choose from
# default macros or import your own STEP file. 
# Each macro saves with fileio.path("body"), the device's body.step.
# A paste on the physical model page writes body_images/<face>.png and a
# comment in body.step. The next macro run rewrites body.step. Rectangular
# and rack-chassis macros link again only the faces named in images=.
# The enclosure and STEP-import macros take no images argument. Comment
# that call out after the body is right, then paste. Leaving it in build.py
# drops those face links on the next run. The PNG files stay either way.
# Rectangular sketch surface "front" is the face at y = 0.
# images = {
#     "front": os.path.join(fileio.dirpath("body_images"), "front.png"),
# }
# build_utils.run_macro(
#     "build_rectangular_physical_model",
#     "macros/device_artifacts",
#     "https://github.com/harnice/harnice-general-library",
#     artifact_id="body-1",
#     params={"width": 4, "height": 2, "depth": 6},
#     images=images,
# )
# Rack sketch surface "bottom" is the face at z = 0. The front ears are "front".
# images = {
#     "bottom": os.path.join(fileio.dirpath("body_images"), "bottom.png"),
# }
# build_utils.run_macro(
#     "build_rackmount_physical_model",
#     "macros/device_artifacts",
#     "https://github.com/harnice/harnice-general-library",
#     artifact_id="body-1",
#     params={"u": 2, "depth": 10},
#     images=images,
# )
# Rack enclosure. depth and units are the macro arguments. The front panel is
# 19 inches wide and the body is 19 inches wide. 1U is 1.75in tall.
# No images argument. Comment this call out before pasting face pictures.
# build_utils.run_macro(
#     "build_rackmount_enclosure",
#     "macros/device_artifacts",
#     "https://github.com/harnice/harnice-general-library",
#     artifact_id="body-1",
#     depth=10,
#     units=2,
# )
# Imported STEP. No images argument. Comment this call out after the copy
# looks right, then paste face pictures. The next run recopies the vendor
# file and drops those links.
# build_utils.run_macro(
#     "build_physical_model_from_step",
#     "macros/device_artifacts",
#     "https://github.com/harnice/harnice-general-library",
#     artifact_id="body-1",
#     path_to_step="vendor/chassis.step",
# )

# Drop instance_data folders whose refdes is no longer in this project.
build_utils.remove_unused_instance_data()
