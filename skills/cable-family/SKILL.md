---
name: cable-family
description: >-
  Encode a Harnice cable family from a datasheet or how-to-order page into
  library SKUs: a chooser and a generator that writes one cable project per
  catalog number. A cable
  SKU is attributes with a conductor tree, a conductor list, and revision
  history. Use when the user asks for a family of cables, cable catalog
  SKUs, or a cable how-to-order table turned into a library. A catalog of
  parts (connectors, backshells, terminals) is the part-family skill. A
  catalog of devices is the device-family skill. Follow this skill when it
  is the best match. Do not ask which skill to follow. If the request is not
  clear, ask for clarification.
---

# Harnice cable-family prompt

Follow this skill when it is the best match for what I asked. Do not ask which skill to follow. If it is not clear what I am asking, ask me to clarify.

Before you follow the rest of this skill, pull the latest `main` from the skills repository, https://github.com/harnice/harnice-cli. Check out `main` in that clone and pull. Read this file again after the pull. If you cannot pull, stop and tell me to pull that repository to the latest `main`. Wait until I have, then read this file again from that `main`.

When you write a path to reference material, write it with respect to the library folder if one is available. Use library locations to establish where you are, then write `(url)/path/file`. Library locations are `repository_locations.csv`. The first column is the library URL. The second column is the local checkout. `url` is the URL of the checkout that contains the file. `path/file` is the path under that checkout. A file outside every checkout keeps the path I gave you.

A catalog of parts is `skills/part-family/SKILL.md`. A catalog of devices is
`skills/device-family/SKILL.md`. This skill is cables only.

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


Encode a Harnice cable family from the attached datasheet / how-to-order page.
Write Python that (1) chooses legal catalog part numbers and (2) generates one
Harnice cable project per SKU.

Open every page and picture I gave you as an image, not only as extracted
text. Color code tables and cross-section drawings are pictures. If you
cannot see one, say which and ask me for a screenshot. Never say you read
or checked something you did not.


## What I was going for

Harnice should not make you type ten thousand cables.

A cable catalog is a how-to-order table. If you encode the table as Python,
you can:

1. Refuse illegal combinations. If the spec does not sell that gauge /
   conductor count / jacket, the chooser raises.
2. Pick a real part number from intent: "I need a 2-conductor shielded 22
   AWG, white jacket" returns a filesystem-safe MPN that
   library_utils.pull() can import.
3. Emit a first-class Harnice cable project per SKU: attributes, a
   conductor list, and revision history. Same project contract as a
   hand-built cable.


## Reference libraries

- https://github.com/harnice/harnice-aerospace-library
  MIL-DTL-27500 cable. The full spec space is huge, so PERMUTATIONS is a
  curated subset, then is_legal_configuration() still filters against
  Table II.
- https://github.com/harnice/harnice-general-library
  Portable power cable.


## OUTPUT FILES

    {family}_chooser.py         # CHOOSER — harness scripts import it. Imports the generator for the catalog
    {family}_generator.py       # GENERATOR — the catalog, and the script that writes every SKU

No CSV, no JSON catalog, no third file. Every table, part-number format,
and datasheet number lives in the generator. The chooser imports the
generator and holds no table of its own. Importing the generator does
nothing: its work is in `main()`, under `if __name__ == "__main__":`.

Each SKU folder:

    {PN}/
      {PN}-revision_history.tsv
      rev{REVISION}/
        attributes.json
        (the build writes the conductor list)

Filesystem-safe PNs: replace / with _. When a harness needs the official
punctuation, keep it as an `official_pn` field in the configuration dict,
not the folder name.

Constants:

    REVISION = "1"
    DATE_STARTED = "<today>"
    LIBRARY_REPO = "https://github.com/<org>/<repo>"
    LIBRARY_SUBPATH = "<dir between library root and this family>"
    MANUFACTURER = "<name or 'mil spec' or ''>"


## PHASE 1 — CATALOG

1. Read the how-to-order / catalog page.
2. List every axis that changes the part number: gauge, conductor count,
   shield, jacket material, jacket color, color code, voltage rating.
3. Write tables of only commercially sold values, at the top of the
   generator. If the spec matrix is huge, curate a default PERMUTATIONS
   subset AND keep a legality filter.
4. Cite the source on each table in a comment.
5. In the generator, write:

    iter_part_configurations() -> yields one dict per legal SKU
    make_part_number(cfg) -> filesystem-safe PN
    description_from_cfg(cfg) -> ALL CAPS catalog sentence

Stop and list the configuration count + a few sample PNs before writing
the generator. Ask, all at once, anything about the cable you would have
to guess: color code, shield construction, OD per gauge. Do not pick an
answer yourself.

Every legal SKU, its fields, its part number, and every datasheet number
live in the generator and nowhere else.


## PHASE 2 — CHOOSER (`{family}_chooser.py`)

    """{Family} chooser. Harness build scripts import this file.

    Call choose_part(...) to get a library part number that exists.
    The catalog lives in {family}_generator.py.

    <one harness-build snippet: instances.modify with lib_repo + lib_subpath>
    """
    import {family}_generator as catalog

- `choose_part(...)` is the main function and comes first. It takes what a
  harness author knows and returns a part number from
  `catalog.iter_part_configurations()` and `catalog.make_part_number()`.
- It never builds a part number from fields itself and never holds a copy
  of a table.
- Inline alias cleanup (`#18`, `18AWG`, `18 awg`) and the match. A helper stays only when two public functions call it.
- Raise ValueError naming the legal values when no row matches. Never
  silently coerce.
- No other public function. No parse_*, list_*, or make_part_number here.

A harness imports it today via:

    import sys
    sys.path.append(os.path.join(library_utils.get_local_path(LIBRARY_REPO), LIBRARY_SUBPATH))
    import {family}_chooser


## PHASE 3 — ATTRIBUTES

`compile_cable_attributes(cfg)` writes a nested member tree:

- each container key holds an object
- conductors have "conductor": true, "properties", "appearance"
- identifier (the conductor key) is unique across the whole cable
- properties use inch strings where dimensional ("0.064in", "16AWG")
- appearance uses base_color / parallelstripe / perpstripe / outline_color

If two conductors would share a color name, namespace the key (pair_1_black).

    {
        "jacket": {
            "properties": {"material": "neoprene", "od": "0.430in", "voltage": "600 V AC"},
            "black": {
                "conductor": True,
                "properties": {"gauge": "16AWG", "od": "0.111in", "material": "copper"},
                "appearance": {"base_color": "black"},
            },
            "white": {
                "conductor": True,
                "properties": {"gauge": "16AWG", "od": "0.111in", "material": "copper"},
                "appearance": {"base_color": "white", "outline_color": "black"},
            },
        }
    }

Harnice walks that tree into a conductor list. Optional but preferred:
mass + mass_source URL, datasheet URL, mfg, family, voltage, cable_od.

Revision history via rev_history.part_family_append(row, path):

    {
        "project_type": "cable",
        "mfg": MANUFACTURER,
        "pn": part_number,
        "rev": REVISION,
        "desc": description_from_cfg(cfg),   # ALL CAPS, "CABLE, ..."
        "status": "",
        "datestarted": DATE_STARTED,
        "library_repo": LIBRARY_REPO,
        "library_subpath": LIBRARY_SUBPATH,
    }

part_family_append fills datemodified, drawnby, and harnice_version. Same
rev updates the existing row. Cache fileio.harnice_version and
fileio.drawnby once per run.

Set state.set_project_type("cable") and state.set_rev(REVISION) once at the
start of main().


## PHASE 4 — EMIT LOOP (`{family}_generator.py`)

Start it with a docstring: "The catalog, and the script that writes every
SKU. Run by hand when the catalog changes. {family}_chooser.py imports this
file for the catalog."

    def build_sku(rev_dir):
        # Always harnice -b. Do not call cable.build() in-process.
        # Do not suppress errors: check=True, keep stderr, stop on failure.
        subprocess.run(["harnice", "-b"], cwd=rev_dir, check=True)

Loop over iter_part_configurations(): make the PN, make the revision
folder, append the revision-history row, write attributes, then
`build_sku`. Print a text progress bar. Flags: `--no-build`, plus a filter
flag when the catalog is large. `state.set_project_type("cable")`,
`state.set_rev`, and every file write are inside `main()`.

Build every SKU with `harnice -b` from its revision folder. If `harnice` is
not on PATH: `python3 /path/to/harnice-cli/src/harnice/__main__.py -b`. Do
not suppress errors and do not claim success when the exit code was
nonzero. A failed build is the review.

An online chatbot writes the files and tells me to run the generator. It
does not claim a build exited 0.


## HARD RULES

- Only SKUs the manufacturer sells.
- Chooser PNs must be a subset of generator PNs.
- Conductor identifiers are unique across the cable.
- Always build each emitted SKU with `harnice -b`. Do not suppress errors.
- Never say something happened when it did not.
- Do not invent Harnice APIs. Read the folder from `harnice --docs` first.
- Two files, no CSV. Every table and part-number format is in the generator.
- Importing the generator does nothing. Its work is in `main()`.
- Description voice: ALL CAPS, "CABLE, ...".


## DONE CRITERIA

- [ ] The chooser's first function is choose_part, it reads the catalog from the generator, and it rejects illegal input with the legal values
- [ ] Two files, no CSV. Every table and part-number format lives in the generator
- [ ] choose_part returns PNs the generator emits
- [ ] Every cable folder has revision history, attributes, and a conductor list
- [ ] Conductor identifiers match the spec and are unique
- [ ] lib_repo + lib_subpath on the revision row match the library
- [ ] Datasheet URLs sit on tables and on datasheet / mass_source fields
- [ ] Every SKU built with `harnice -b` and no errors were suppressed

Reply with:
1. Configuration count and 5 example library PNs
2. Paths of the chooser and the generator
3. How a harness script should import and call the chooser
4. Any value that is an assumption rather than from the datasheet
