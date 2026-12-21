# CAD

A device build writes a solid. A system poses those solids and fastens their nodes. Distances in the model are inches. `body.step` and `assembly.step` are millimetres, which is what the viewer reads.

The build writes the solid. The **physical model** page places nodes on it, and pastes a picture on a face. A pasted picture stays through the next build when that build attaches the same file, or when the macro that rewrites `body.step` is commented out.

---

## Give a device a body

Call one macro from the device `build.py`. All four live in `macros/device_artifacts` on `https://github.com/harnice/harnice-general-library`. Each saves with `fileio.path("body")`, the device's `body.step`, and uses `artifact_id="body-1"`.

`cad`, `physical_body`, `fileio`, and `build_utils` are already in the build namespace. A device `build.py` uses those names as they stand. Import `os` when a path is joined. A macro file may import `harnice.utils.cad`.

### Rectangular box

`width`, `height`, and `depth` are inches. The sketch is a height-by-width rectangle on the `front` plane, centered on the origin. Extrude grows the solid along +Y by `depth`. The face at y = 0 is the surface `front`, which is also the viewer's front face.

```python
import os

images = {
    "front": os.path.join(fileio.dirpath("body_images"), "front.png"),
}
build_utils.run_macro(
    "build_rectangular_physical_model",
    "macros/device_artifacts",
    "https://github.com/harnice/harnice-general-library",
    artifact_id="body-1",
    params={"width": 4, "height": 2, "depth": 6},
    images=images,
)
```

This macro writes no nodes. Place those on the physical model page, or add them with `cad.node` in your own script.

### Rack chassis

`u` is the rack height in units. `depth` is inches. The faceplate is the model's front face, y = 0. +Z points up, and +X points to the right when looking at that front. The chassis extends along +Y.

The ears are 19 inches wide and 1/16 inch thick. The chassis behind them is 17 inches wide. A depth shallower than the ear is only that plate. Height is `u × 1.75` inches, starting at z = 0.

Each unit gets a node on the faceplate, centered on that unit. `F1` is the bottom unit, at `[0, 0, 0.875]` for a full unit, with gamma −90 so the node's +X points out of the front. Those nodes have `source` `build`, so the next build places them again.

```python
import os

images = {
    "front": os.path.join(fileio.dirpath("body_images"), "front.png"),
}
build_utils.run_macro(
    "build_rackmount_physical_model",
    "macros/device_artifacts",
    "https://github.com/harnice/harnice-general-library",
    artifact_id="body-1",
    params={"u": 2, "depth": 10},
    images=images,
)
```

`images` keys are surface names. `front` is the faceplate, and the viewer paints that y = 0 face under the same name. `back` is the face at y = depth. `bottom` stays the sketch face at z = 0.

### Rack enclosure

`depth` and `units` are separate arguments, not a `params` dict. The front of the rack is the model's front face, y = 0. The shell is 21 inches wide (19 plus 1 inch of wall on each side) and `units × 1.75` tall plus 1 inch of wall on the top and the bottom. It extends along +Y by `depth`. A 17 inch wide opening, exactly `units × 1.75` tall, is cut through that depth. The front and the back are both open.

The opening starts 1 inch above z = 0. `F1` is the center of the bottom unit on the front face, so a full unit puts it at `[0, 0, 1.875]`, with gamma −90 so its +X points out the front and +Z points up. `B1` is the center of that unit on the back, at y = depth, with gamma 90 so its +X points out the back and +Z still points up. Both are `build` nodes.

This macro takes no `images` argument. It draws its own pictures into `body_images/` on every run, sized to `units` and `depth`:

- `rack_face.png` is on the `front` and `back` faces. The 1 inch wall around the opening is opaque dark grey, with a tick at the edge of each unit on the rails. The opening is clear, so gear mounted in the rack shows through it.
- `u_strip.png` is on eight [decals](#decals), two at each vertical corner of the shell. Each strip is 1.5 inches wide and as tall as the shell, with the unit numbers in black on #EEEEEE, `1` at the bottom unit. The `u-face-*` strips are in the plane of the front or back, hanging off the sides past x = ±9.5. The `u-side-*` strips are in the plane of a side wall, sticking out past the front or back.

Each run replaces `body.step` and those pictures. A picture pasted on this body is dropped on the next run. Comment the call out after the enclosure is the size you want if you paste face pictures. See [Face pictures](#face-pictures).

```python
build_utils.run_macro(
    "build_rackmount_enclosure",
    "macros/device_artifacts",
    "https://github.com/harnice/harnice-general-library",
    artifact_id="body-1",
    depth=10,
    units=2,
)
```

### An existing STEP file

`build_physical_model_from_step` copies `path_to_step` onto `body.step`. The bytes stay as they are. The copy is not a `cad` model, so this macro attaches no images. A vendor file that already contains Harnice image comments keeps those comments, because the bytes are copied unchanged. A picture pasted on the physical model page is a comment in the device `body.step`, not in the vendor file. The next run copies the vendor file again and drops that comment. After the import looks right, comment out this `run_macro`, then paste. Later builds leave `body.step` alone. Put the call back only when you mean to replace the body.

```python
build_utils.run_macro(
    "build_physical_model_from_step",
    "macros/device_artifacts",
    "https://github.com/harnice/harnice-general-library",
    artifact_id="body-1",
    path_to_step="vendor/chassis.step",
)
```

---

## Frames

`cad.new()` starts a model with three datum planes through the origin. A plane's name is its normal. Sketch coordinates are inches along u and v, and u × v is that normal.

| Plane | Normal | u | v |
| --- | --- | --- | --- |
| `top` | `[1, 0, 0]` (+X) | `[0, 1, 0]` (+Y) | `[0, 0, 1]` (+Z) |
| `front` | `[0, 1, 0]` (+Y) | `[0, 0, 1]` (+Z) | `[1, 0, 0]` (+X) |
| `right` | `[0, 0, 1]` (+Z) | `[1, 0, 0]` (+X) | `[0, 1, 0]` (+Y) |

`extrude` grows the solid along the plane normal by a distance greater than zero. The sketch stays the face at distance 0. Sketch coordinates can be negative. A rack chassis and a rack enclosure both sit with the faceplate at y = 0 and the body along +Y. The enclosure opening is extruded along +Y through the shell.

The viewer paints six faces. Each picture covers the solid on that side of the bounding box. A rectangular body fills the box. A rack chassis is 19 inches across the ears and 17 inches across the rear panel, so the back picture is 17 inches wide and does not include the ears. Those names are independent of the datum planes, except where a macro stores an image under a viewer name.

| Viewer face | Side of the bounding box |
| --- | --- |
| `front` | minimum Y, normal −Y |
| `back` | maximum Y, normal +Y |
| `right` | maximum X, normal +X |
| `left` | minimum X, normal −X |
| `top` | maximum Z, normal +Z |
| `bottom` | minimum Z, normal −Z |

A rectangular body grows along +Y from y = 0, so its sketch surface `front` is the viewer's front face. A rack chassis faceplate and a rack enclosure faceplate are both y = 0, so that face is the viewer's front.

A node uses the same pose as a harness 3D node: location `[x, y, z]` in inches, and `alpha`, `beta`, `gamma` in degrees. The rotation is `R = Rx(α) · Ry(β) · Rz(γ)`. Angles 0 leave the node frame aligned with the device frame.

---

## Nodes

Nodes are stored in `fileio.path("attributes")` (`attributes.json`) under `nodes`. Other keys in that file stay.

```json
{
    "id": "J1",
    "location": [0.0, 0.0, 0.875],
    "alpha": 0,
    "beta": 0,
    "gamma": 0,
    "source": "gui"
}
```

`source` is `build` or `gui`. The **Source of truth** dropdown on the physical model page changes it: **GUI** is `gui`, and **Build instructions** is `build`.

- A build starts by removing every saved node whose `source` is `build`. A node whose `source` is `gui` stays, with the same pose.
- `cad.node` marks that node `build`. The page can select it and cannot move it.
- The build script then adds this run's build nodes. A build node the script does not add is already gone.
- A node saved without `source` is `build` when its id is `U` plus digits, and `gui` otherwise. A `U` id with no `source` is removed at the start of the next build, the same as any other build node.

Every `connector_id` on the signals list needs a node with that same id. The build adds a missing one at the origin with `source` `gui`, and that writes `nodes` when the key is absent. A device with no signals-list connectors is left unchanged. The physical model page reads those nodes. It does not add them. Those ids stay tied to the signals list. Other nodes can be added, renamed, and deleted.

The shipped macros that write nodes call `cad.keep_gui_nodes` before `cad.save_nodes`. That copies saved `gui` nodes this run did not place. When this run placed a node with the same id as a saved `gui` node, `cad.save_nodes` raises and the build stops. Set that node to **Build instructions** on the page, or stop placing it in the script. A custom script that calls `cad.save_nodes` calls `cad.keep_gui_nodes` first, the same way. A `save_nodes` that skips `keep_gui_nodes`, or that changes a saved `gui` node, raises too. `attributes.json` is left as it was.

On the device page, **Selection filter** chooses whether a click can select the solid or a node. Select a node this page owns and drag its triad, or type the numbers. Each of those selected nodes has a triad, and dragging one moves every selected node this page owns. A node the build instructions own can be selected and has no triad. For a node this page owns, the properties card edits the id and the pose. An id another node already has is not applied. The field turns red, and a dashed line runs from the top right of the view to that node while the field shows that id. **Source of truth** is a dropdown of who places the node. Pick **GUI** to move it here. Pick **Build instructions** to hand it back: the next build removes it, and the script has to place it again. A signals-list connector the script does not place goes back to the origin. A signals-list connector id cannot be renamed or deleted, and neither can a node the build instructions own. **Add node** creates another node at the origin.

---

## Face pictures

On the physical model page, click a face and paste a screenshot. The PNG is stored under `body_images/` (for example `body_images/front.png`) and linked from the current `body.step` as a comment. **Clear image** removes that link and deletes the file when it lives in `body_images/`. Select two faces to read the distance between them, in inches, when they are parallel, or the angle between them when they are not. Pasting shows a reminder: comment out the macro that built this body before rebuilding, when that macro would replace `body.step`.

The PNG file stays when the body is rebuilt. The comment in `body.step` does not, unless that run attaches the file again. `cad.save_step` writes a new STEP file and links only the surfaces this run passed to `cad.attach_png`.

`images` on `build_rectangular_physical_model` and `build_rackmount_physical_model` is that attachment. It maps a surface uuid to a file, usually under `fileio.dirpath("body_images")`. A file inside the revision is stored relative to that folder. The path cannot contain a space. Paste on the page fills the file. The next run links every face named in `images`. A face you paste that `images` does not name loses its link. Omit `images`, or omit a face, until that PNG exists. A missing file fails the build.

Both macros name all six faces the page paints: `front`, `back`, `left`, `right`, `top`, and `bottom`. On `build_rackmount_physical_model`, `left` and `right` are the chassis sides, 17 inches apart, not the ear ends.

`build_rackmount_enclosure` and `build_physical_model_from_step` take no `images` argument. Each run replaces `body.step`, so a pasted face link is gone afterward. `build_rackmount_enclosure` links its own pictures again. After the solid is the one you want, comment out that `run_macro`. Later builds leave `body.step` in place, and pastes stay.

A custom script does the same. Call `cad.attach_png` for each face that should survive `cad.save_step`. `cad.keep_gui_nodes` keeps node poses. It does not keep face pictures.

A picture can have clear pixels. The 3D views draw them see-through, and the solid or the gear behind shows there. A picture whose border is clear is cropped to the part of it more than about 80% opaque (alpha above 200 of 255) before it is stretched onto the face, so a pasted screenshot with a clear margin fills the face. A picture meant to have clear areas keeps an opaque border, as `rack_face.png` does, or keeps every pixel at alpha 200 or under.

---

## Decals

A decal is a picture on its own rectangle. It does not have to lie on a face of the solid, and it does not change the solid or its bounding box. The rack enclosure's unit numbers are decals.

```python
cad.decal(
    model,
    "u-side-front-left",
    os.path.join(fileio.dirpath("body_images"), "u_strip.png"),
    [-9.5, -0.75, 37.75],  # center, inches
    [-1, 0, 0],             # normal: the side the picture faces
    [0, 0, 1],              # up: the top of the picture
    1.5,                    # width, inches
    75.5,                   # height, inches
)
```

The picture's right edge is toward `up` × `normal`, so it reads the right way looking against `normal`. The 3D views and the physical drawing also show it from the other side, turned so it still reads the right way. `normal` and `up` are normalized, and `up` cannot be parallel to `normal`. The id cannot be one of the six face names. The image path follows the same rules as `cad.attach_png`. A decal is not cropped.

`cad.save_step` stores each decal as a comment in `body.step`, next to the face links: `/* harnice-body-decal <id> <path> <center> <normal> <up> <width> <height> */`, numbers in inches. `physical_body.read_decals` reads them back. A paste on the physical model page rewrites only the face links, so decals stay. The next `cad.save_step` keeps only the decals that run placed.

In the physical drawing, a decal has no #EEEEEE surface under it. One seen edge-on, such as a strip in a side-wall plane in the front view, is left out.

---

## A solid that is not one of the macros

Sketch a closed profile, extrude it, save the STEP file, and save nodes if this script owns any.

```python
import os

model = cad.new()
cad.sketch(
    model,
    "front",
    "front",
    {
        "a": (-1, -2),
        "b": (1, -2),
        "c": (1, 2),
        "d": (-1, 2),
    },
    [("a", "b"), ("b", "c"), ("c", "d"), ("d", "a")],
)
cad.extrude(model, "front", 6)
cad.attach_png(
    model,
    "front",
    os.path.join(fileio.dirpath("body_images"), "front.png"),
    0,
)
cad.save_step(model, fileio.path("body"))

cad.node(model, "J1", [0, 0, 0])
saved = physical_body.load_body(fileio.path("attributes"))
if saved:
    cad.keep_gui_nodes(model, saved["nodes"])
cad.save_nodes(model, fileio.path("attributes"))
```

`extrude` returns a body. `cad.boolean_subtract(tools, targets)` cuts tool bodies out of target bodies. Both have to be rectangular prisms, axis-aligned boxes. Targets are updated in place. Tools are removed from the model they were extruded onto. A body cannot be both a tool and a target.

`extrude` names the far face `"{uuid}-end"` and each side `"{uuid}-{start}-{end}"` from the sketch edge. `attach_png` and a later `extrude` use those ids. `cad.decal` takes its own id and rectangle. See [Decals](#decals). A surface uuid and a vertex name cannot contain a space or `*/`. The sketch is one closed loop of at least three vertices, and every vertex is on that loop.

`cad.save_nodes` raises when the model has no nodes, or when it places, changes, or leaves out a node the page owns. `cad.save_step` raises when the model has no solid.

---

## Functions

The `cad` and `physical_body` calls are in the build API schema. See [Schema](../getting_started/schema.md).

---

## Arrange devices in a system

Open **physical model** on the system. Every placed device that has `body.step` is one solid. A device with no body is listed and left out of the assembly. Build that device, then come back.

Poses, fasten mates, and grounded devices are stored in `physical.json` (`fileio.path("physical assembly")`). The page rewrites `assembly.step` (`fileio.path("assembly")`) from that file. Edit the page. Leave `assembly.step` to the page. The next time the page opens, it leaves a device that no longer has a body out of the assembly, places a new body, solves the mates it can, and writes the STEP file again.

A fasten whose device or node is gone stays in `physical.json`. The list flags it `could not solve, device MIC-1 not found` or `node J1 of device MIC-1 not found`. The pose of each device that fasten names is kept. When that refdes and node are both back, the next open solves the fasten and the moving device takes that pose.

A new body is placed 24 inches further along +X than the bodies already there.

### Subsystems

A subsystem placed on the block diagram is one rigid solid. Its body is the `assembly.step` of the revision imported under `instance_data/system/{refdes}/lib/`. Pose it, fasten it, and fix it the way you do a device. To rearrange what is inside, edit that system's own project, then build this one to import it. A subsystem with no `assembly.step` is listed and left out of the assembly, along with its nodes and segments. Build that system first.

Every node in the subsystem comes with it, named by the path to it:

- `AMP.MIC1.J1` — node `J1` of device `MIC1` inside subsystem `AMP`. This is also the name the subsystem's interface gives that connector, so a harness that plugs into it finds the node.
- `AMP.N1` — a node drawn in Route mode inside `AMP`.
- `RACK.AMP.MIC1.J1` — a subsystem inside a subsystem.

Its routed segments come with it as `AMP.S1`. In Route mode they follow the subsystem and cannot be edited here. The system build writes them to `available_network.json` with `"subsystem": "AMP"`, and replaces them on the next build. You can route your own segments to any of these nodes.

Pictures and decals on the devices inside a subsystem show on it too: on the 3D page, in a harness's physical model context, and on the physical drawing.

### Place

Click a device or a node to add it to the selection. Shift-click removes it. Drag a device's triad to move it, or type the pose. **Fix** grounds the selected devices: the pose stays put, and dragging the triad does nothing. **Fix** again releases them.

**Mate** fastens two nodes. Pick one node on each of two devices. The card asks which device moves onto the other. The device that moves is `b` in `physical.json`. The device that stays is `a`. **Face to face** turns the fixed node's target 180° about its Z axis, so the two X axes point opposite ways and the parts sit face to face. A device node's +X points out of its device face. Without that, the moving node occupies the same frame as the one it fastens to.

A device can be the moving side of one mate. A grounded device cannot be the one that moves. A chain is solved from the grounded device outward: a device moves only after the device it fastens to has been placed. A cycle is rejected. **de-mate** on the card removes the constraint that holds that device.

```json
{
    "placements": {
        "RACK-1": {"x": 0, "y": 0, "z": 0, "alpha": 0, "beta": 0, "gamma": 0},
        "MIC-1": {"x": 0, "y": 0, "z": 0, "alpha": 0, "beta": 0, "gamma": 0}
    },
    "mates": [
        {
            "a": {"device": "RACK-1", "mate": "F1"},
            "b": {"device": "MIC-1", "mate": "J1"},
            "flip": true
        }
    ],
    "fixed": ["RACK-1"]
}
```

`placements` are inches and the same ZYX Euler angles as a device node. After a fasten, the moving device's placement is the solved pose. The mate is the constraint. The next open solves it again.

The **Context** menu shows a STEP file dropped in the system's `contexts/` folder. That file is a reference in the viewport. It is not a device in the assembly.

Writing `assembly.step` reads each device body through OpenCascade. If OpenCascade fails to load, the page reports that STEP files cannot be read or written. A device `body.step` can still be written without it.

### Route

**Mode: Route** edits this system's available network in the same viewport: select, add a node, add a segment. That network is `available_network.json`. Place mode is the assembly.

A harness whose source system has `assembly.step` can show that assembly while you route the harness. The harness keeps a reference. It does not copy the assembly into the harness folder.
