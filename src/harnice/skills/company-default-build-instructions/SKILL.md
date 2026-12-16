---
name: company-default-build-instructions
description: >-
  Write or edit a company's default build instructions: a {name}-config.py
  of find-and-replace rules in a library's default_build_instructions/ folder
  that turns an official Harnice default (system, harness or device) into
  {name}-build.py. Use when the user asks for company standards, company
  defaults, a house style for build.py, or to change what every new project
  starts from. Editing one project's build.py uses the harness-build,
  system-build or device-signals-list skill instead. Follow this skill when
  it is the best match. Do not ask which skill to follow. If the request is
  not clear, ask for clarification.
---

# Company default build instructions

Follow this skill when it is the best match for what I asked. Do not ask which skill to follow. If it is not clear what I am asking, ask me to clarify.

A company default is a copy of an official Harnice default build script with
the company's changes applied. It is kept as rules, not as a hand-edited
copy, so the company default can be rebuilt when Harnice updates its default.

## Where the files live

Each library in library locations (`repository_locations.csv`: first column
the library URL, second column the local checkout) may hold one folder:

```
<library checkout>/default_build_instructions/
    {name}-config.py    the rules. You write this file.
    {name}-build.py     what Build writes. Never edit it by hand.
```

- Put company defaults only in this folder, one folder per library. Do not
  make a second defaults folder anywhere else.
- `{name}` uses letters, digits, dash, dot or underscore, and starts with a
  letter or digit. Leave `-config` and `-build` off the name.
- Commit both files. Projects read `{name}-build.py`.

## The config file

A config is plain Python. Harnice runs it with two functions already defined.
Do not import anything.

```python
# Company default build instructions: acme-harness
source_project_type("harness")

find_and_replace(
    find=r"""import os
import random""",
    replace=r"""import os
import random

ACME_DRAWN_BY = 'ACME ENGINEERING'""",
)
```

- `source_project_type("system" | "harness" | "device")` names the official
  Harnice default to start from. Call it once, near the top.
- `find_and_replace(find=..., replace=...)` replaces every match of `find`
  in the text so far with `replace`.
- Rules run top to bottom. Each rule sees the output of the rules above it.
- `find` must match exactly, whitespace and blank lines included. Copy it
  from the Harnice default. Do not retype it.
- A `find` that matches nothing stops the build with the config line number.
  That usually means the Harnice default changed. Read the new default and
  fix the `find` text.
- Use raw triple-quoted strings (`r"""..."""`) so backslashes and newlines
  stay as written.
- Keep each `find` short but unique: a few whole lines, not one common word.
  A `find` that matches in more than one place changes all of them.
- Do not use `find_and_replace` to write a whole new script. If almost
  everything changes, the company default should be its own project script.

## Reading the official defaults

The Harnice defaults are in the Harnice source at
`src/harnice/defaults/{type}_default_build_instructions.py`. Read the one
named by `source_project_type` before you write a `find`.

## Building

- In the Harnice console: Library locations, then **Default builds** on the
  library's row. The page shows the company default itself, with a
  yellow/blue diff against the Harnice default. The user edits that code, and
  each save writes `{name}-config.py` from it (one rule per change, with
  unchanged lines around it so the find matches one place) and then
  `{name}-build.py`. The rules are never shown on the page.
  - The column beside the sidebar has, from the top: the **Project type**
    dropdown (starts the default from another Harnice default; changes that
    still fit are kept, the rest are listed for review), the **Diff against official Harnice** switch
    (off shows plain code), a bar, then every change. Changes to review come
    first. Click a change to jump to it; right-click to put back the Harnice
    text.
  - A config with anything other than `source_project_type` and plain
    `find_and_replace` calls (written by hand or by you) opens read-only.
    Saving from the page rewrites the rules, so hand-written comments
    between rules are not kept.
- After a Harnice update, a rule whose `find` no longer matches is never
  rewritten for you. The Library locations row shows "Default builds ⚠", the
  build.py menus mark the default, and the page lists each one with what
  Harnice changed and what the change was. The user redoes the change in the
  code if they still want it, then clicks **Done**, which drops the old rule.
  Until every rule matches, `{name}-build.py` keeps its last good version.
- Without the console, from the Harnice source checkout:

```
PYTHONPATH=src python3 -c "from harnice.gui import company_defaults as c; print('\n'.join(c.build('<library URL>', '<name>')['log']))"
```

The log has one line per rule with how many matches it replaced.

## Using a company default in a project

In a project's build.py editor:

- **Rewrite from a default** replaces the whole build.py with an
  official Harnice default or a company default. The user loses uncommitted
  changes to build.py.
- **Diff against a default** shows the build.py against an official
  Harnice default or a company default: yellow lines are added in the
  project, blue lines are removed.

## Checklist

- The config calls `source_project_type` once.
- Every `find` was copied from the current Harnice default or from the
  output of the rules above it.
- Build succeeds, and the log shows at least one match for every rule.
- `{name}-build.py` was written by Build, not by hand.
- Both files are committed in the library.
