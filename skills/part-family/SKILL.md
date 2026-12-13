---
name: part-family
description: >-
  Encode a Harnice part family from a datasheet and reference pictures into
  library SKUs: a chooser and a generator that writes one part project per
  catalog number. A part is a drawing, a model, and attributes, with no
  build.py and no signals list: connectors, backshells, terminals, plugs,
  accessories. Use when the user asks for a family of parts, catalog SKUs of
  parts, or a how-to-order table turned into a library of parts. A catalog
  of cables is the cable-family skill. A catalog of devices is the
  device-family skill. One device pinout is the device-signals-list skill.
  Follow this skill when it is the best match. Do not ask which skill to
  follow. If the request is not clear, ask for clarification.
---

# Harnice part-family prompt

Follow this skill when it is the best match for what I asked. Do not ask which skill to follow. If it is not clear what I am asking, ask me to clarify.

Before you follow the rest of this skill, pull the latest `main` from the skills repository, https://github.com/harnice/harnice-cli. Check out `main` in that clone and pull. Read this file again after the pull. If you cannot pull, stop and tell me to pull that repository to the latest `main`. Wait until I have, then read this file again from that `main`.

When you write a path to reference material, write it with respect to the library folder if one is available. Use library locations to establish where you are, then write `(url)/path/file`. Library locations are `repository_locations.csv`. The first column is the library URL. The second column is the local checkout. `url` is the URL of the checkout that contains the file. `path/file` is the path under that checkout. A file outside every checkout keeps the path I gave you.

A catalog of cables is `skills/cable-family/SKILL.md`. A catalog of devices
is `skills/device-family/SKILL.md`. This skill is parts only.

## Documentation is in the package

The `harnice` command-line package includes the Harnice documentation.
Read those files for file formats, project layout, and functions. Use that
folder when you cannot open a website. This file is the procedure.

    harnice --docs

That prints the folder. If the `harnice` command is not on PATH:

    python3 /path/to/harnice-cli/src/harnice/__main__.py --docs

A clone of https://github.com/harnice/harnice-cli keeps the same folder at
`src/harnice/docs/`, next to `__main__.py`.

Start with `index.md`. An include-markdown directive (opening `{%`,
the words include-markdown, a quoted path such as "some/path.md",
closing `%}`) means that file continues the page, under the same folder.

The same pages are at https://harnice.io/ when you can reach the internet.


## What you are making

Two Python files in the family folder of a library repository:

- `{family}_generator.py` holds the whole catalog: every legal SKU, its
  part number, and every datasheet number. Run with Python, it draws each
  SKU with `part_drawing`, models it with `cad`, and writes one valid
  Harnice part project per SKU, in its own folder.
- `{family}_chooser.py` is what harness scripts import to pick a part
  number. It reads the catalog from the generator. It holds no table of its
  own.

No CSV, no JSON catalog, no third file. Two sources of truth confused
people before. The generator is the only one.

The hard part of a part family is knowing what to draw. The datasheet text
gives numbers. The pictures say what those numbers are. Look at every
picture before you plan, guess, or write anything.


## Your first reply

Start your first reply with this agenda, so I know where we are:

1. Look: open every datasheet page and every picture as an image. Say what
   the part is made of and which dimension goes with which feature.
2. Catalog: list every legal SKU. Give the count and five sample PNs.
3. Questions: anything about the part you would have to guess.
4. Preview: draw one SKU, look at it next to the reference, show it to me,
   and wait for my OK.
5. Family: write the chooser and the rest of the generator. Build every SKU
   and check every drawing.

Then do phases 1 and 2 and ask phase 3's questions in that same reply.
Stop there. Do not draw until I answer.


## What I was going for

Harnice should not make you draw ten thousand SKUs.

A catalog is a how-to-order table plus a few geometry envelopes. If you
encode the table as Python, you can:

1. Refuse illegal combinations. A chooser is a gate. If the spec does not sell
   that finish / insert / gender, the function raises. The library is the list
   of things that exist.
2. Pick a real part number from intent. Harness build instructions should say
   "mate this D38999" or "I need a 25-pin crimp D-sub, finish T" and get back a
   filesystem-safe MPN that library_utils.pull() can import.
3. Emit a first-class Harnice part project per SKU: attributes, a side-view
   drawing, a low-fidelity STEP, and revision history. Same project contract
   as a hand-built part.
4. Keep drawings and models honest. These are catalog envelopes, not vendor
   CAD. Tabulated dimensions get a source. Estimates say so.
5. Put mating and accessory logic next to the catalog. D38999.find_backshell()
   exists so a harness rule can stay six lines long.

The point of a part family is not pretty 3D. It is deterministic selection
plus a drawing that looks like the part, at the right size, so a drawing and
a formboard stay consistent.


## Reference libraries

These public libraries already did this the hard way. Keep their intent.
They predate this skill: they keep catalog CSVs, local SVG helpers, and
millimetre stations. Do not copy those parts.

- https://github.com/harnice/harnice-aerospace-library
  MIL-DTL-38999, Glenair Series 800, MIL-DTL-24308 / 83513, M85049 banding
  backshells, ASTM E1129 thermocouple plugs.
- https://github.com/harnice/harnice-av-library
  Neutrik XLR, etherCON, powerCON, TRS, speakON cable connectors.
- https://github.com/harnice/harnice-general-library
  NEMA WD-6 plugs, generic ring terminals.


## What every family has

- A closed catalog. Legal SKUs live in tables in the generator: finishes,
  shell styles, insert arrangements, NEMA configs. The generator iterates
  only those rows. It does not invent a 17-pin D-sub because the math would
  allow it.
- One chooser function. A harness calls `choose_part(...)` at build time.
  Library PNs are filesystem-safe: D38999_26FG16SN, M24308_2-3T, OST-RS-M.
- One configuration dict per SKU. The generator does not special-case part
  numbers in the emit loop:
  `make_part_number(cfg) -> attributes(cfg) -> drawing(cfg) -> model(cfg)`.
  The same dict drives the revision-history description.
- One envelope, two projections. The same stations, prisms, or sweep feed
  `part_drawing` and `cad`. If the drawing and the STEP disagree, the
  family is wrong. Iconic extras (latch tongue, key, blades, clamp saddles)
  are features on the envelope, not a second model.
- Attributes Harnice already reads: `tools`, `build_notes`,
  `csys_children`, `contacts`.
- Every SKU built with `harnice -b`.


## Do not repeat

- One file. Neutrik's chooser and generator are one file. Always two.
- A second copy of the catalog. Older families keep tables in a CSV, in the
  chooser, and again in the generator. The catalog lives in the generator
  only.
- Helpers no harness calls: parse_*, list_*, return_divider.
- Hand-written SVG and STEP code. Use `part_drawing` and `cad`. Do not
  write `<rect>` strings, a `px()` function, or a STEP writer.
- Millimetres in the geometry. Every station, size, and csys value is
  inches. A datasheet in millimetres is converted once, where the number
  enters the table: `"A": 32.5 / 25.4,  # datasheet A, 32.5 mm`.
- A second origin. The origin is the drawing contract in phase 4.
- Polar and Cartesian on one csys child. part.py currently ADDS x/y to
  angle/distance. Emit one or the other.
- Harness imports other than sys.path.append. There is no installable
  package layout yet.


## OUTPUT FILES

In the family directory of the target library repo:

    {family}_chooser.py         # CHOOSER — harness scripts import it. Imports the generator for the catalog
    {family}_generator.py       # GENERATOR — the catalog, and the script that writes every SKU

Each SKU folder, written by the generator:

    {PN}/
      {PN}-revision_history.tsv
      rev{REVISION}/
        attributes.json
        drawing.svg
        model.step

Filesystem-safe PNs: replace / with _. When a harness needs the official
punctuation, keep it as an `official_pn` field in the configuration dict,
not the folder name.


## PHASE 1 — LOOK (before anything else)

Do this before you read the how-to-order table for part numbers, and
before you write any code. Dimensions are useless until you know what
each one points at.

### Open every page as a picture

- Open every page of every PDF I gave you as an image, and every PNG,
  JPG, or screenshot. Use your file reader if it shows PDF pages as
  pictures. Otherwise render the pages first, for example
  `pdftoppm -r 150 -png datasheet.pdf pages/page` or PyMuPDF, and open
  each PNG.
- Text pulled out with `pdftotext` or a PDF text library is not looking.
  Use it to copy table numbers after you have looked, never instead.
- If you cannot see a page or a picture as an image, stop. Tell me which
  pages you could not see and ask me for screenshots of them. Do not carry
  on from the text alone.
- Never say you looked at, read, compared, or checked something you did
  not. If you only read the text of a page, say "I read the text of page 3,
  not the picture." If a check did not run, say it did not run.

### Dimensioned drawings first

1. Find every dimensioned drawing in the datasheet: side views, section
   views, the dimension table, the how-to-order figure.
2. For each one, say how it is oriented: which end is the mating face,
   which end the cable enters, and whether it is drawn face-on or from the
   side.
3. Match every dimension letter or callout to the feature it points at:
   "A is overall length, cable-entry face to coupling-nut face. C is the
   clamp opening. G is the thread."
4. These numbers are the sizes. They win over anything you measure.

### Then pictures for the features the drawings skip

1. Look at the photos, renders, and other pictures for the features that
   make the part recognizable but have no dimension: clamp saddles and
   screws, a coupling nut's flats or knurl, a strain relief, a latch, a
   key, a color band.
2. Estimate each one's size by scaling the picture against a feature
   whose size the datasheet does give.
3. You may estimate from a picture without asking me when both are true:
   - The picture shows the feature clearly, from a known angle: a side or
     front view, not a perspective photo.
   - The same picture shows a feature whose size the datasheet gives, so
     you have a scale.
   If either is not true, it is a question for me (phase 3).
4. Write each estimate down with the picture it came from and the
   feature you scaled from: "Clamp saddle width ≈ 0.31 in, scaled from
   photo p.2 against dimension A (1.25 in)."

### What you tell me

In your first reply, after the agenda:

- The part, feature by feature, rear to front: what each piece is, its
  size, and where the size came from (datasheet letter or estimate with
  its picture).
- Which way the reference drawings face, and how they turn into the
  drawing frame in phase 4: "Reference has the mating face on the left;
  mirrored so the cable is at x = 0."
- Anything you could not tell from any page or picture.


## PHASE 2 — CATALOG

1. Read the how-to-order / catalog page.
2. List every axis that changes the part number: series / slash sheet /
   shell style, size (shell, insert, AWG, amps), gender / contact type,
   finish / plating / housing color, keyway, termination (crimp, solder,
   pigtail, screw), accessory options (entry size, orientation, detent).
3. Write tables of only commercially sold values, at the top of the
   generator. If the spec matrix is huge, curate a default PERMUTATIONS
   subset AND keep a legality filter.
4. Cite the source on each table in a comment. A file inside a library
   folder is `(url)/path/file`. A page on the web stays a URL. An estimate
   from phase 1 says `# estimate:` and names the picture and the scale.
5. In the generator, write:

    iter_part_configurations() -> yields one dict per legal SKU
    make_part_number(cfg) -> filesystem-safe PN
    description_from_cfg(cfg) -> ALL CAPS catalog sentence

Every table, dimension, and part-number format lives in the generator and
nowhere else. A catalog change is one edit, then a rerun.

List the configuration count and five sample PNs in your first reply.


## PHASE 3 — QUESTIONS

Ask in your first reply, all at once, any of these that the pages and
pictures did not make plain. Do not pick an answer yourself, and do not
draw until I answer. An answer I give covers every SKU it applies to.

- Where x = 0 is, when the part has no obvious cable-entry face and I did
  not mark or name one.
- Which end is the mating end, and whether the part gets a `3d-mate` at all.
- Whether the part gets `contacts`, when it is not a connector with
  cavities.
- A dimension the drawing needs that neither the datasheet nor a picture
  with a scale gives you (phase 1).
- The manufacturer, when the datasheet does not name one.
- Anything else where you would have to guess about the part itself.

A blatantly plain answer is not a question. Write it in a comment.
An online chatbot asks the same questions and waits.


## PHASE 4 — GEOMETRY AND PREVIEW

### Drawing contract

Every part drawing and STEP uses this one frame. A harness places the part
by its origin and points it along +X. A drawing that breaks the frame puts
the part in the wrong place, or backwards, on every harness that uses it.

    part frame (inches, +Y up)
                     +Y
                      ^
       cable ===[=====|============]> mating face
                ^     O------> +X
                |     origin: cable-entry face, on the axis
                anything may extend into -X

- x = 0 is where I mark or say it is. When I have not, it is the
  cable-entry face: the rear accessory face, the knurl end, or the
  cable-entry insulator. Most of a part is in +X, but threads, knurl,
  or anything else may extend into -X by any amount. Pin and mating cups
  stay at the mating face. They do not move x = 0.
- +X points from the cable toward the mating face. The mating face is the
  largest x in the drawing. A connector's `3d-mate` x is that same number.
  A terminal's `3d-mate` is where its stud goes.
- The axis is y = 0. A round part is symmetric about it. A latch or a tab
  may stand off one side.
- Side view only. The mating face is not drawn face-on.
- Colors come from a palette dict keyed by role (body, knurl, insulator,
  rim, seal). Only the finish table holds hex values. Take the colors from
  the pictures.

`part_drawing` keeps the rest of the contract for you: it converts inches
to pixels, flips Y, writes the drawing group, and never writes a transform.
Do not edit the SVG it writes.

### Pictures are for features and proportions

- Draw the features you listed in phase 1, in the colors the pictures
  show, at the sizes you listed.
- Datasheet numbers win. A picture-scaled estimate fills only a size the
  datasheet does not give.
- Never copy raw pixel coordinates from a picture into the drawing. Scale
  them to inches first, the way phase 1 says, and give them a name.
- When I mark the origin on a reference, or say where it is, that is x = 0.
  It wins over the cable-entry face. Do not ask.

### Write the geometry

Read `part_drawing` and `cad` in the documentation folder before you write
a call. The functions:

- `part_drawing.new(pn)`, then `rect`, `polygon`, `circle`, `revolve`,
  `sweep`, and `line`, then `flagnotes`, then `save(drawing, path)`.
- `cad.new()`, then `revolve`, `prism`, `sweep`, or `sketch` + `extrude`,
  then `cad.save_step(model, path)`.

`part_drawing.revolve` and `cad.revolve` take the same `(x, radius)`
stations. `part_drawing.sweep` and `cad.sweep` take the same points and
radii. Pass the same list to both. That is what keeps the drawing and the
STEP the same part.

Write the origin in one comment before any geometry: "Cable enters at
x = 0 on the left. Mating face at x = L on the right. Key at +Y." Then:

1. Name the stations. One block of x positions along the axis, before any
   shape, each with its datasheet letter or `# estimate: <picture>`:

       x_rear   = 0.0                          # origin: cable-entry face
       x_flange = cfg["K"]                     # datasheet K
       x_mate   = x_flange + FLANGE + cfg["G"]  # datasheet G
       assert x_rear <= x_flange < x_mate

   Every shape, every csys child, and the STEP read these names. `3d-mate`
   x is `x_mate`. Do not work out the same position a second way.
2. Build the envelope from those names:
   - Round part: `stations = [(x, radius), ...]`. `part_drawing.revolve`
     and `cad.revolve`.
   - Angled part (45° or 90° backshell): centerline points and radii.
     `part_drawing.sweep` and `cad.sweep`. Put two or three points around
     the bend, and keep the bend radius larger than the tube radius.
   - Rectangular part: `(x0, x1, outline)` segments. `cad.prism` for each,
     and `part_drawing.rect` or `polygon` for its side view.
3. Add the features a human uses to recognize the part (phase 1): a
   `polygon` for a clamp saddle, `line`s for knurl inside the body.
   Knurl is lines, not a pattern.
4. Draw the outline you want on top last.

Do not model threads, knurl as 3D, or contacts as pins unless the family is a
plug whose mating face IS the project (NEMA, TRS).
Do not trace a vendor STEP into a pretty model. Low fidelity that matches the
datasheet overall length and max diameter is the contract.

### Preview one SKU

Before you write the rest of the family, draw one SKU from the middle of
the catalog and show it to me.

1. Write the drawing code in the generator, with an `--only {PN}` flag
   that writes one SKU. Run it for that SKU with `--no-build`.
2. Check it, with the datasheet's overall length and max diameter for
   that SKU:

       harnice --check-drawing {PN}/rev{REVISION}/drawing.svg --length 1.28in --height 0.75in

   It prints PASS or FAIL and the path of one PNG.
3. Open that PNG. Open the reference picture next to it. Compare them
   feature by feature, and say one line each:
   - Each feature from phase 1 is there, in the right order rear to front.
   - Proportions match: the long parts are long, the wide parts are wide.
   - Colors match.
   - The origin cross is on the cable-entry face, and +X runs to the
     mating face.
4. Fix what does not match, regenerate, and look again. Do not say it
   matches until you have opened both pictures after the last change.
5. Show me: the PNG path, your feature-by-feature lines, and what you
   estimated. Stop and wait for my OK before you write the rest.

If you cannot open the PNG as a picture, say so and ask me to look at it.
Do not describe a picture you did not see.

An online chatbot cannot run the check. It writes the generator, tells me
to run the two commands above, and asks me to paste back what they print
and a screenshot of the PNG.


## PHASE 5 — ATTRIBUTES AND CSYS

The generator writes `attributes.json` for each SKU:

    tools: list[str]
    build_notes: list[str]
    csys_children: dict
    contacts: list[{"name": <cavity>, "size": <awg|termination>}]   # connectors

- tools: recommended tools; pulled onto the instance.
- build_notes: sparingly. Only when a technician must take a specific action
  when assembling this part, or the part needs a specific value (torque).
  Assume beginner or intermediate workmanship knowledge.
- contacts: cavity names from the spec (1..n, A/B/C, L/N/PE, T/R/S).
- Optional but preferred: mass + mass_source URL, datasheet URL, mfg,
  family, series, voltage, cable_od range, finish name. These ride along.
  They do not replace the keys above.

### csys_children

Inches and degrees.

Flagnotes come from `part_drawing.flagnotes(drawing)`, called after the
shapes are drawn. It returns `leader_center`, `flagnote-N`, and
`flagnote-N-leader_dest` as cartesian x/y, each leader on the outline and
each balloon clear of the part. Merge that dict into `csys_children`. For
an L-shaped part, pass `center=(x, y)` at a point inside the body. Do not
write your own ray casting.

When the family mates to a connector, accessory, or cable, add:

    "3d-mate": {"x": x_mate, "y": 0, "z": 0, "rx": 0, "ry": 0, "rz": 0}   # connectors: mating face
    "3d-connector": { ... }   # accessories: coupling face in 3D
    "connector": {"x": ..., "y": ..., "rotation": 180}   # accessories: coupling face in 2D

Emit cartesian `x`/`y` or polar `angle`/`distance` on one child, never both.

### Revision history

    rev_history.part_family_append(
        {
            "project_type": "part",
            "mfg": MANUFACTURER,
            "pn": pn,
            "rev": REVISION,
            "desc": description_from_cfg(cfg),   # ALL CAPS, "CONNECTOR, ..." / "BACKSHELL, ..."
            "status": "",
            "datestarted": DATE_STARTED,
            "library_repo": LIBRARY_REPO,
            "library_subpath": LIBRARY_SUBPATH,
        },
        os.path.join(family_dir, pn, f"{pn}-revision_history.tsv"),
    )

part_family_append fills datemodified, drawnby, and harnice_version. Same
rev updates the existing row. It needs `state.set_project_type("part")`
and `state.set_rev(REVISION)` first, inside `main()`.


## PHASE 6 — GENERATOR (`{family}_generator.py`)

The chooser imports this file for its catalog, so importing it must do
nothing: no files written, no `state` calls, no build. All of that is in
`main()`, under `if __name__ == "__main__":`.

    """{Family} generator: the catalog, and the script that writes every SKU.

    Every legal SKU, part number, and datasheet number lives in this file.
    Run it by hand when the catalog changes:  python3 {family}_generator.py
    {family}_chooser.py imports this file for the catalog. Harness scripts
    import the chooser, not this file.
    """
    import argparse
    import json
    import os
    import subprocess

    from harnice import state
    from harnice.lists import rev_history
    from harnice.utils import cad, part_drawing

    REVISION = "1"
    DATE_STARTED = "<today>"
    LIBRARY_REPO = "https://github.com/<org>/<repo>"
    LIBRARY_SUBPATH = "<dir between library root and this family>"
    MANUFACTURER = "<name or 'mil spec' or ''>"

    # Catalog tables, each with its source.
    SHELLS = {...}      # datasheet table 2, https://...
    FINISHES = {...}    # how-to-order page, https://...


    def iter_part_configurations():
        ...


    def make_part_number(cfg):
        ...


    def description_from_cfg(cfg):
        ...


    def write_sku(cfg, family_dir, build):
        pn = make_part_number(cfg)
        rev_dir = os.path.join(family_dir, pn, f"rev{REVISION}")
        os.makedirs(rev_dir, exist_ok=True)
        rev_history.part_family_append({...}, os.path.join(family_dir, pn, f"{pn}-revision_history.tsv"))

        # Stations: the one geometry source for the drawing and the STEP.
        x_rear = 0.0                      # origin: cable-entry face
        ...
        stations = [(x_rear, ...), ..., (x_mate, ...)]

        drawing = part_drawing.new(pn)
        part_drawing.revolve(drawing, stations, fill=PALETTE["body"])
        ...
        csys = part_drawing.flagnotes(drawing)
        csys["3d-mate"] = {"x": x_mate, "y": 0, "z": 0, "rx": 0, "ry": 0, "rz": 0}
        part_drawing.save(drawing, os.path.join(rev_dir, "drawing.svg"))

        model = cad.new()
        cad.revolve(model, stations)
        cad.save_step(model, os.path.join(rev_dir, "model.step"))

        with open(os.path.join(rev_dir, "attributes.json"), "w", encoding="utf-8") as f:
            json.dump({"tools": [...], "build_notes": [], "csys_children": csys, ...}, f, indent=4)

        if build:
            # Always harnice -b. Do not suppress errors.
            subprocess.run(["harnice", "-b"], cwd=rev_dir, check=True)


    def main():
        parser = argparse.ArgumentParser()
        parser.add_argument("--only", help="write one part number")
        parser.add_argument("--no-build", action="store_true")
        args = parser.parse_args()
        state.set_project_type("part")
        state.set_rev(REVISION)
        family_dir = os.path.dirname(os.path.abspath(__file__))
        configs = [c for c in iter_part_configurations()
                   if args.only is None or make_part_number(c) == args.only]
        if args.only and not configs:
            raise SystemExit(f"{args.only} is not in the catalog")
        for i, cfg in enumerate(configs, start=1):
            write_sku(cfg, family_dir, build=not args.no_build)
            print(f"[{i}/{len(configs)}] {make_part_number(cfg)}")


    if __name__ == "__main__":
        main()

Add a filter flag when the catalog is large (`--24-only`, ...). Keep the
generator boring: plain functions, no classes, no framework.

### Build every SKU

Build each SKU with `harnice -b` from its revision folder. If `harnice` is
not on PATH:

    python3 /path/to/harnice-cli/src/harnice/__main__.py -b

Do not call part.build() in-process as the check. Do not suppress errors:
`check=True`, stdout and stderr visible, stop on a nonzero exit. A failed
build is the review. Fix the generator and rerun. Do not claim success when
the exit code was nonzero.

### Check every drawing

From the family folder:

    harnice --check-drawing */rev{REVISION}

It fails a drawing that breaks the drawing contract: the origin not on the
part along X, the axis off y = 0, a shape with zero size, a color an SVG
reader cannot use, `3d-mate` off the part, a flagnote leader off the
outline, a balloon on the part, or polar and Cartesian on one csys child.
It exits 1 when any drawing fails. A failure is a fix in the generator and
a rerun. Do not edit a `drawing.svg` by hand.

Then look at three sizes: the smallest, the middle one you previewed, and
the largest. A parameter that is fine at one size breaks at another:

    harnice --check-drawing {smallest PN} {middle PN} {largest PN}

Open the PNG it prints, and the reference picture. Say, for each part, one
line each:

- The ORIGIN cross is on the cable-entry face, or where I told you x = 0 is.
- It runs along the +X arrow to the mating face.
- The `3d-mate` dot sits on the mating face, or where the stud goes on a
  terminal.
- The gray leader lines end on the outline. The balloons sit clear of it.
- The features from phase 1 are all there, and nothing sticks out or
  overlaps where it should not at that size.
- It still looks like the reference picture.

Fix what you see, rerun, and look again. The image shows at most 12
drawings, failed ones first.

An online chatbot cannot run the checks. It tells me to run both commands
and paste back what they print and a screenshot of the PNG. It does not
claim a check passed.


## PHASE 7 — CHOOSER (`{family}_chooser.py`)

The chooser is what harness build scripts import. Write it for them:
short, plain, and obviously about one function. It gets every legal SKU
from the generator and holds no table of its own.

    """{Family} chooser. Harness build scripts import this file.

    Call choose_part(...) to get a library part number that exists.
    The catalog lives in {family}_generator.py.

    <one harness-build snippet: instances.modify with lib_repo + lib_subpath>
    """
    import {family}_generator as catalog

    LIBRARY_REPO = catalog.LIBRARY_REPO
    LIBRARY_SUBPATH = catalog.LIBRARY_SUBPATH


    def choose_part(gauge, pins, gender, finish="F"):
        ...  # clean up aliases
        for cfg in catalog.iter_part_configurations():
            if <cfg matches>:
                return catalog.make_part_number(cfg)
        raise ValueError(f"No {family} part for ... Legal finishes: ...")

Rules:
- `choose_part(...)` is the main function. It comes first, right after the
  constants. It takes what a harness author knows (gauge, pins, gender,
  finish, cable diameter) and returns a part number from
  `catalog.iter_part_configurations()` and `catalog.make_part_number()`.
- It never builds a part number from fields itself and never holds a copy
  of a table, a dimension, or a part-number format.
- Inline everything. Alias cleanup (spaces, dash vs underscore vs slash,
  `#18`, `18AWG`, male/plug/P, MS vs MIL-DTL) and the match go inside
  `choose_part`. A helper stays only when two public functions call it.
- Raise ValueError naming the legal values when nothing matches. Never
  silently coerce.
- No other public function, unless the family has a catalog mate
  (`find_mating_connector(part_number, **overrides)`), a paired accessory
  (`find_backshell(...)`), or mating that is not 1:1
  (`compatible_mates(part_number)`). Each one is a lookup in the same
  catalog. No parse_*, list_*, or official_pin here.
- Default mate: reverse gender, keep insert/finish/key, apply the family's
  shell-style map (26 -> 24). Every default must be overridable.

How a harness uses it:

    import sys
    sys.path.append(os.path.join(library_utils.get_local_path(LIBRARY_REPO), LIBRARY_SUBPATH))
    import D38999_chooser

    for instance in instances.read():
        if instance.get("item_type") != "harness_connector":
            continue
        device_mpn = instance.get("device_side_connector_mpn") or ""
        if not device_mpn.startswith("D38999"):
            continue
        instances.modify(
            instance.get("instance_name"),
            {
                "mpn": D38999_chooser.find_mating_connector(device_mpn),
                "lib_repo": "https://github.com/harnice/harnice-aerospace-library",
                "lib_subpath": "D38999",
            },
        )

A later loop library_utils.pull()s every connector that has lib_repo set.
The chooser only has to return a PN that exists under lib_subpath.

Check it: from the family folder, call `choose_part` with two legal inputs
and one illegal one. Each legal answer is a folder the generator wrote.
The illegal one raises ValueError naming the legal values.

If this family is a mate or accessory of an existing family, add
find_mating_connector / find_backshell on THAT chooser as well, the way
D38999 find_backshell returns an M85049-... PN.


## HARD RULES

- Look at every page and picture as an image before you plan. Text
  extraction is not looking. If you cannot see one, ask me for a
  screenshot.
- Never say something happened when it did not: a page you looked at, a
  picture you compared, a build that passed, a check that ran.
- Show me one previewed SKU and wait for my OK before you write the family.
- Two files: `{family}_generator.py` and `{family}_chooser.py`. No CSV or
  other catalog file.
- Every table, dimension, and part-number format lives in the generator.
  The chooser reads them from it.
- Importing the generator does nothing. Its work is in `main()`.
- Only SKUs the manufacturer sells.
- Drawings with `part_drawing`, models with `cad`, from the same stations.
  No hand-written SVG or STEP code.
- Inches everywhere. Millimetres are converted where they enter a table.
- The origin is always the cable side. Mating-face cups do not move it.
- `harnice --check-drawing` passes on every SKU.
- Always build each SKU with `harnice -b` from its revision folder. Do not
  use in-process part.build() as the check. Do not suppress errors.
- No secrets, no scraped paywalled HTML dumps — use the attached datasheet.
- Do not invent Harnice APIs. Read the folder from `harnice --docs` before
  you guess a function.
- Description voice: ALL CAPS, "CONNECTOR, ..." / "BACKSHELL, ...".


## DONE CRITERIA

- [ ] The first reply had the agenda, the phase 1 feature list with sources, the SKU count and five PNs, and every open question
- [ ] Every page and picture was opened as an image, or I was asked for a screenshot of it
- [ ] Every size is a datasheet callout or an estimate that names its picture and its scale
- [ ] One SKU was previewed, compared to the reference by eye, and I said OK
- [ ] Two files, no CSV. Every table, dimension, and part-number format is in the generator
- [ ] Importing the generator writes nothing and sets no state
- [ ] Drawings use `part_drawing`, models use `cad`, both from the same stations, in inches
- [ ] Every part folder has revision history, attributes, drawing, and model
- [ ] `harnice --check-drawing */rev{REVISION}` exited 0, and you opened the image for the smallest, middle, and largest SKU and said what you saw
- [ ] Every SKU built with `harnice -b` from its revision folder, with no errors suppressed. An online chatbot told me to run the generator and did not invent exit codes
- [ ] choose_part's legal answers are folders the generator wrote, and an illegal input raises with the legal values
- [ ] contacts match the spec cavity names
- [ ] lib_repo + lib_subpath on the revision row match the library
- [ ] The chooser docstring shows instances.modify
- [ ] Datasheet URLs sit on tables and on datasheet / mass_source fields

Final reply:
1. Configuration count and 5 example library PNs
2. Origin convention (one sentence: cable side, +X toward mate), the `--check-drawing` result, and your one line per SKU from the image
3. Paths of the chooser and the generator, as `(url)/path/file` when they sit in a library folder
4. How a harness script should import and call the chooser
5. Every size that is an estimate rather than a callout, with the picture it came from
