---
name: device-family
description: >-
  Encode a Harnice device family from a how-to-order table into library SKUs:
  a chooser and a generator that writes one device project per catalog number, each with a build.py
  that writes its signals list. Use when the user asks for a catalog of
  devices, every hardware variant of a device, or device part numbers turned
  into a library. One device pinout is the device-signals-list skill. A
  catalog of parts is the part-family skill. A catalog of cables is the
  cable-family skill. Follow this skill when it is the best match. Do not ask
  which skill to follow. If the request is not clear, ask for clarification.
---

# Harnice device-family prompt

Follow this skill when it is the best match for what I asked. Do not ask which skill to follow. If it is not clear what I am asking, ask me to clarify.

Before you follow the rest of this skill, pull the latest `main` from the skills repository, https://github.com/harnice/harnice-cli. Check out `main` in that clone and pull. Read this file again after the pull. If you cannot pull, stop and tell me to pull that repository to the latest `main`. Wait until I have, then read this file again from that `main`.

When you write a path to reference material, write it with respect to the library folder if one is available. Use library locations to establish where you are, then write `(url)/path/file`. Library locations are `repository_locations.csv`. The first column is the library URL. The second column is the local checkout. `url` is the URL of the checkout that contains the file. `path/file` is the path under that checkout. A file outside every checkout keeps the path I gave you.

One pinout for one device is `skills/device-signals-list/SKILL.md`. A
catalog of device part numbers is this skill. The pinout rules inside each
`build.py` are that skill. A body on those devices is `skills/cad/SKILL.md`,
written into each `build.py`. A missing channel type is
`skills/channel-type/SKILL.md`, then come back here.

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


Encode a Harnice device family from the attached how-to-order page and
pinouts. Write Python that (1) chooses legal catalog part numbers and (2)
generates one Harnice device project per SKU.

Open every page and picture I gave you as an image, not only as extracted
text. Pinout drawings and connector face views are pictures. If you cannot
see one, say which and ask me for a screenshot. Never say you read or
checked something you did not.


## What I was going for

A device catalog is a how-to-order table: one device project per part
number, and a body only when I ask for one. If you encode the table as
Python, you can:

1. Refuse illegal combinations. The chooser raises on a part number the
   catalog does not sell.
2. Pick a real part number from intent, for Place device.
3. Emit a first-class device project per SKU: attributes, `build.py`, a
   signals list the build writes, and revision history. Same project
   contract as a hand-built device.


## OUTPUT FILES

    {family}_chooser.py         # CHOOSER — Place device's MPN comes from it. Imports the generator for the catalog
    {family}_generator.py       # GENERATOR — the catalog, and the script that writes every SKU

No CSV, no JSON catalog, no third file. Every table and part-number format
lives in the generator. The chooser imports the generator and holds no
table of its own. Importing the generator does nothing: its work is in
`main()`, under `if __name__ == "__main__":`.

Each SKU folder:

    {PN}/
      {PN}-revision_history.tsv
      rev{REVISION}/
        build.py                                # you write this; the signals list is the script
        attributes.json                         # default_refdes, plus family keys
        config.yaml                             # only when this SKU has setup that keeps the hardware
        signals.tsv                             # the device build writes this; you do not
        symbol.svg                              # the device build writes this; you do not
        body.step                               # only when I asked for a body; build.py writes it via cad

Filesystem-safe PNs: replace / with _. When a system needs the official
punctuation, keep it as an `official_pn` field in the configuration dict,
not the folder name.

Constants:

    REVISION = "1"
    DATE_STARTED = "<today>"
    LIBRARY_REPO = "https://github.com/<org>/<repo>"
    LIBRARY_SUBPATH = "<dir between library root and this family>"
    MANUFACTURER = "<name or ''>"


## PHASE 1 — CATALOG

1. Read the how-to-order / catalog page, and the pinout, ICD, or
   spreadsheet for each hardware variant.
2. List every axis that changes the part number: connector count, insert,
   range, or any other hardware the catalog sells as a different part
   number.
3. Write tables of only commercially sold values, at the top of the
   generator. Cite the source on each table in a comment.
4. In the generator, write:

    iter_part_configurations() -> yields one dict per legal SKU
    make_part_number(cfg) -> filesystem-safe PN
    description_from_cfg(cfg) -> ALL CAPS "DEVICE, ..." sentence

A setup that keeps the hardware is one device, and it belongs in that SKU's
`config.yaml`. Gain, a dip switch, and a preset are configurations. A
different connector, or any other hardware change, is a different part
number. If every row would be the same hardware, stop and follow
`skills/device-signals-list/SKILL.md` for that one device.

Stop and list the configuration count + a few sample PNs before writing
any `build.py`.

Every legal SKU, its fields, and its part number live in the generator
and nowhere else.


## PHASE 2 — QUESTIONS

Ask the engineering questions in `skills/device-signals-list/SKILL.md`
before the first `build.py`. Channel type, chassis ground, and which
connector a pin lands on are my decisions. One answer covers every SKU that
follows from it. Ask for the refdes prefix when the documentation does not
name one. Do not write the generator while a question is open. A blatantly
obvious mapping is a comment, the same way that skill says.


## PHASE 3 — CHOOSER (`{family}_chooser.py`)

- `import {family}_generator as catalog` at the top. The catalog is there.
- `choose_part(...)` is the main function and comes first. It returns the
  device PN a system places, from `catalog.iter_part_configurations()` and
  `catalog.make_part_number()`.
- It never builds a part number from fields itself and never holds a copy
  of a table. It does not flip gender.
- Raise ValueError naming the legal values when no row matches.
- Add find_mating_connector only when this device is a catalog mate of
  another family. The connectors on the device stay `device_connector_mpn`
  on the signals list, and those connector families keep their own
  choosers.

The module docstring shows the Place device fields, not instances.modify.
Place device stores these on the symbol:

    MPN          choose_part(...)
    lib_repo     LIBRARY_REPO
    lib_subpath  LIBRARY_SUBPATH
    rev          REVISION

A system build reads a placed device with
system_utils.mpn_of_device_refdes(refdes).


## PHASE 4 — ATTRIBUTES

    {"default_refdes": "U"}

The device build fills `nodes` from the signals-list `connector_id`s. Leave
that key to the build. Extra keys (mass, datasheet, family) may ride along.

Write `config.yaml` only when that SKU has setup that keeps the same
hardware. Field types are `docs/concepts/device_configurations.md`. Leave
the file out when there is no setup. The device build writes the empty
default.

Revision history via rev_history.part_family_append(row, path):

    {
        "project_type": "device",
        "mfg": MANUFACTURER,
        "pn": part_number,
        "rev": REVISION,
        "desc": description_from_cfg(cfg),   # ALL CAPS, "DEVICE, ..."
        "status": "",
        "datestarted": DATE_STARTED,
        "library_repo": LIBRARY_REPO,
        "library_subpath": LIBRARY_SUBPATH,
    }

part_family_append fills datemodified, drawnby, and harnice_version. It
reads `drawnby.json` the same way a device build does. The drawn-by steps
are under "Run the build" in `skills/device-signals-list/SKILL.md`.

Set state.set_project_type("device") and state.set_rev(REVISION) once at
the start of main().


## PHASE 5 — BUILD.PY AND EMIT LOOP

Each `build.py` is the signals list for that one SKU. Follow
`skills/device-signals-list/SKILL.md` for the script: straight-line code,
no helper, no class, no `from harnice` import. Bake that SKU's constants
into the file. Cite the pinout in a comment, and write the expected signal
count there. `signals_list.new()` then `signals_list.append`. The device
build writes `signals.tsv` and `symbol.svg`. Do not write those files
yourself.

A body is in that `build.py` only when I asked for one. The calls are
`skills/cad/SKILL.md`, with dimensions from `cfg`. `cad` is already bound
when the device build runs the script. Do not write `body.step` from the
generator.

`chtype.signals` reads `channel_types.tsv` from the library path in
`repository_locations.csv`. A missing channel type is
`skills/channel-type/SKILL.md`, then come back here.

The generator:

    import subprocess
    from harnice.lists import rev_history
    from harnice import state

    def build_device(rev_dir):
        # Always harnice -b. Do not call device.build() in-process.
        # Do not suppress errors: check=True, keep stderr, stop on failure.
        subprocess.run(["harnice", "-b"], cwd=rev_dir, check=True)

    def main(build=True):   # called under if __name__ == "__main__":
        state.set_rev(REVISION)
        state.set_project_type("device")
        family_dir = os.path.dirname(os.path.abspath(__file__))
        variants = list(iter_part_configurations())
        for i, cfg in enumerate(variants, start=1):
            pn = make_part_number(cfg)
            rev_dir = os.path.join(family_dir, pn, f"rev{REVISION}")
            os.makedirs(rev_dir, exist_ok=True)
            rev_history.part_family_append(revision_history_row(cfg), ...)
            # write attributes.json, build.py, and config.yaml when this SKU has setup
            if build:
                build_device(rev_dir)
            print(progress_bar(i, len(variants)))

Flags: `--no-build`, plus a filter flag when the catalog is large. No
`--step-only`. No `--svg-only`.

Build every SKU with `harnice -b` from its revision folder. If `harnice` is
not on PATH: `python3 /path/to/harnice-cli/src/harnice/__main__.py -b`. Do
not suppress errors. Do not skip the build, do not catch the failure and
keep going, and do not claim success when the exit code was nonzero. After
each SKU, the build prints `Wrote N signal rows.` N matches the count in
that `build.py` comment, and N is greater than 0. A mismatch is a fix of
that file and a rebuild of that SKU.

An online chatbot writes the chooser and the generator, and tells me to run
the generator. It does not claim a
build exited 0.


## HARD RULES

- Only SKUs the manufacturer sells.
- Chooser PNs must be a subset of generator PNs.
- A catalog axis is a part number. A setup that keeps the hardware is
  config.yaml on that one device.
- Do not write drawing.svg, model.step, signals.tsv, symbol.svg, or
  body.step by hand.
- Always build each emitted SKU with `harnice -b`. Do not suppress errors.
- Never say something happened when it did not.
- Do not invent Harnice APIs. Read the folder from `harnice --docs` first.
- Keep the chooser free of signals-list appends and its own copy of the
  catalog.
- Two files, no CSV. Every table and part-number format is in the generator.
- Importing the generator does nothing. Its work is in `main()`.
- Description voice: ALL CAPS, "DEVICE, ...".


## DONE CRITERIA

- [ ] The chooser's first function is choose_part, it reads the catalog from the generator, and it rejects illegal input with the legal values
- [ ] Two files, no CSV. Every table and part-number format lives in the generator
- [ ] choose_part returns PNs the generator emits
- [ ] Every device folder has revision history, attributes, and build.py. The build wrote signals.tsv and symbol.svg. config.yaml is present only when that SKU has setup. body.step is present only when I asked for a body
- [ ] The signals-list questions were asked before any build.py
- [ ] Each build printed a signal-row count that matches that file's comment
- [ ] connector_id and cavity names match the pinout
- [ ] lib_repo + lib_subpath on the revision row match the library
- [ ] The chooser docstring shows MPN, lib_repo, lib_subpath, and rev for Place device
- [ ] Every SKU built with `harnice -b` and no errors were suppressed

Reply with:
1. Configuration count and 5 example library PNs, with the signal-row count for each
2. Paths of the chooser and the generator
3. The Place device fields
4. Whether a body was written, and any pinout assumption you recorded in a comment
