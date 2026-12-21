---
name: cad
description: >-
  Write a Harnice device body and arrange those bodies in a system. Use when
  the user asks for a physical model, body.step, a device node, a rack
  chassis or enclosure, cad.new, sketch, extrude, or a system assembly.
  A device pinout uses the device-signals-list skill. A catalog of device
  part numbers uses the device-family skill. System build.py uses the
  system-build skill. Follow this skill when it is the best match. Do not
  ask which skill to follow. If the request is not clear, ask for
  clarification.
---

# Mechanical CAD for Building Physical Models

Follow this skill when it is the best match for what I asked. Do not ask which skill to follow. If it is not clear what I am asking, ask me to clarify.

Before you follow the rest of this skill, pull the latest `main` from the skills repository, https://github.com/harnice/harnice-cli. Check out `main` in that clone and pull. Read this file again after the pull. If you cannot pull, stop and tell me to pull that repository to the latest `main`. Wait until I have, then read this file again from that `main`.

When you write a path to reference material, write it with respect to the library folder if one is available. Use library locations to establish where you are, then write `(url)/path/file`. Library locations are `repository_locations.csv`. The first column is the library URL. The second column is the local checkout. `url` is the URL of the checkout that contains the file. `path/file` is the path under that checkout. A file outside every checkout keeps the path I gave you.

This file is the procedure for a device solid and for posing those solids
in a system. A catalog of device part numbers is
`skills/device-family/SKILL.md`. When that family includes a body, each
device `build.py` contains the solid this skill describes. The page that
explains the frames, the macros, and the `cad` calls is `cad.md` in the
documentation folder.

    harnice --docs

That prints the folder. `cad.md` is in its `concepts` folder. If `harnice` is
not on PATH:

    python3 /path/to/harnice-cli/src/harnice/__main__.py --docs

A clone of https://github.com/harnice/harnice-cli keeps the same folder at
`src/harnice/docs/`, so the page is `src/harnice/docs/concepts/cad.md`. The same pages are at https://harnice.io/ when you
can reach the internet. The CAD page is `concepts/cad.md`. The arguments of the `cad` and
`physical_body` calls are in `schema/api/cad.json` and
`schema/api/physical_body.json` (`harnice --schema` prints the schema
folder; a clone keeps it at `src/harnice/schema/`).

Read `cad.md` before you sketch, before you choose a plane, and before you
edit `physical.json`. Do not invent a function, a plane normal, or a node
or mate field that page does not name. If you cannot read the page, say so and ask
me to paste it. The table under Pick the body names the shipped
macros. Copy the `run_macro` call from `cad.md`. Read that page before
a custom solid.


## What you are writing

A device body is `fileio.path("body")` (`body.step`). Its nodes are
`nodes` in `fileio.path("attributes")` (`attributes.json`). A
system arrangement is `fileio.path("physical assembly")` (`physical.json`).
The system page rewrites `fileio.path("assembly")` (`assembly.step`) from
that file. A placed subsystem is one solid there, from its own
`assembly.step`.

You do not hand-write `body.step`, `assembly.step`, or `signals.tsv`.
Distances you type are inches.


## Online chatbot or agent

**Online chatbot.** You cannot run the build. Say so. Write the `build.py`
lines, or the `physical.json` object, and tell me to click Build or to
open the physical model page and paste back what it reports.

**Agent on my computer.** Run the device build yourself after you change
`build.py`. From the device revision folder:

    harnice -b

If that command is missing, run
`python3 /path/to/harnice-cli/src/harnice/__main__.py -b` from that same
folder. A traceback is the review. Fix the script and run it again.

Opening the system physical model page is how `assembly.step` is rewritten.
If you change `physical.json`, tell me to open that page. Do not tell me
the assembly STEP is current until that page has been opened.


## Pick the body

Use a shipped macro when the shape is one of these. The calls are the
ones in `cad.md`. `lib_repo` is
`https://github.com/harnice/harnice-general-library`. `lib_subpath` is
`macros/device_artifacts`. `artifact_id` is `"body-1"`.

| Shape | Macro | Arguments |
| --- | --- | --- |
| Box | `build_rectangular_physical_model` | `params={"width", "height", "depth"}` inches, optional `images` |
| Rack chassis, ears on one face | `build_rackmount_physical_model` | `params={"u", "depth"}`, optional `images` |
| Rack shell, open front and back | `build_rackmount_enclosure` | `depth`, `units` |
| Vendor STEP file | `build_physical_model_from_step` | `path_to_step` |

One body macro per device. Ask me which shape, and ask for every dimension
I did not give. Do not invent a rack unit count, a depth, or a STEP path.
A blatantly stated size is not a question. Write it in a comment.

`images` on the rectangular and rack-chassis macros is how a face picture
survives the next build. Point each face at a PNG that already exists under
`body_images/`. A missing file makes `attach_png` raise. Omit `images` until
that file is there. A path stored in the STEP file cannot contain a space.
Pasting on the physical model page writes `body_images/{face}.png` and a
comment in the current `body.step`. The next `save_step` drops that comment
unless this run attaches the same file. Tell me to paste onto a face that
`images` names. A face that `images` does not name loses its link on the
next build. The PNG file stays.

`build_rackmount_enclosure` and `build_physical_model_from_step` take no
`images` argument. Each run replaces `body.step` and drops pasted face
links. The enclosure draws its own front and back picture and its
unit-number strips again on every run. After the first build that writes the solid I asked for, comment
out that `run_macro` before I paste. Tell me that. Leave the call in
`build.py` only when I still want the macro to replace the body.

The rectangular macro writes no nodes. The rack chassis macro writes `F1`
upward. The enclosure writes `F1` on the front and `B1` on the back. Those
ids are `source` `build`. Read `cad.md` for where they sit and which way +X
points.

Anything else is a custom solid in the device `build.py`, using `cad`.
Follow the example and the function table in `cad.md`. Then:

1. `cad.new()`, `cad.sketch`, `cad.extrude`. `extrude` distance is greater
   than zero, along the plane normal.
2. `cad.attach_png` only for a file that exists. A face I paste that this
   script does not attach loses its link on the next build. The PNG stays
   in `body_images/`.
3. `cad.save_step(model, fileio.path("body"))`.
4. `cad.node` for nodes this script owns.
5. `physical_body.load_body` and `cad.keep_gui_nodes` before
   `cad.save_nodes`, so a pose I set on the page survives the next build.
   `cad.save_nodes` raises when this script places, changes, or leaves out a
   node the page owns (`source` `gui`). Ask me who owns it before you change either one.
6. Call `cad.save_nodes` only when the model has at least one node.

A picture that is not on one of the six faces, such as a label sticking
out past the solid, is `cad.decal`: an id, a PNG, then the center, the
normal it faces, the up direction, the width and the height, in inches.
It does not change the solid. The viewers show it from both sides. Read
the Decals section of `cad.md` before you place one.

`cad.boolean_subtract` cuts rectangular prisms only. Both bodies are
axis-aligned boxes. Name that limit in a comment if you use it.

`cad`, `physical_body`, `fileio`, and `build_utils` are already bound in
`build.py`. Do not write `from harnice import ...` there. A new macro file
may import `harnice.utils.cad`, because that file is the macro.

A signals list is `skills/device-signals-list/SKILL.md`. Do not append
signals from this skill unless I asked for the pinout as well. Every signals-list `connector_id` needs a node with that id. The build
adds a missing one at the origin, including when `attributes.json` has
no `nodes` yet. `keep_gui_nodes` copies them back before
`save_nodes`, so a rebuild that writes its own nodes keeps them.


## Arrange a system

I place and fasten devices on the system **physical model** page. Do that
in the page when I am at the keyboard.

When I ask you to record an arrangement, edit `physical.json` only. The
shape is in `cad.md`: `placements`, `mates`, `fixed`. `mates[].a` stays.
`mates[].b` moves. `flip` true is face to face. A device is `b` of one
mate. A name in `fixed` is never `b`.

Use node ids that exist on those devices. Rack units are `F1` at the
front and `B1` at the back. A signals-list connector uses its
`connector_id`. Ask me which connector fastens to which unit when I have
not said.

Do not write `assembly.step`. Tell me to open the system physical model
page so Harnice solves the mates and writes it.


## Done

- [ ] The body is one shipped macro, or a `cad` script that matches `cad.md`
- [ ] Dimensions I did not give were asked, and the ones I gave are in a comment
- [ ] Face pictures on a rectangular or rack-chassis body are in `images`, and the PNG exists before the build that attaches it
- [ ] An enclosure or imported STEP that will take pasted faces has that `run_macro` commented out after the solid is written
- [ ] A custom script calls `keep_gui_nodes` before `save_nodes` when it saves nodes
- [ ] `body.step` and `assembly.step` were not written by hand
- [ ] An agent ran the device build after changing `build.py`, or said it could not
- [ ] A `physical.json` edit names real devices and real node ids, and I was told to open the system physical model page
