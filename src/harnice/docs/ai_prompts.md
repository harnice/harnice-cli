# Building with AI

Paste one of the prompts below into your AI tool. An agent clones the public command-line repository, [harnice-cli](https://github.com/harnice/harnice-cli), and follows a skill there. A chatbot reads the skill from the raw URL in the prompt.

File formats and project layout are in this documentation. `harnice --docs` prints the folder. The same pages are at [harnice.io](https://harnice.io/).

If you already use an AI app that supports MCP, you can [connect it to Harnice](#connect-your-ai-app-to-harnice-mcp) instead, and skip the pasting.

---

## Harnice skill for agents

Paste this into an agent such as Claude Code or Cursor with your project open, and it follows whichever Harnice skill matches your request.

<details class="prompt" markdown="1">
<summary>Harnice</summary>

````markdown
# Harnice

The skills are in the Harnice command-line repository. They are not in this message.

https://github.com/harnice/harnice-cli

Clone that repository. Read the description at the top of each `skills/*/SKILL.md`. Follow whichever skill you think is the best match for what I asked. If it is not clear what I am asking, ask me to clarify. Documentation is in that clone at `src/harnice/docs/`. Start with `index.md`.
````

</details>

---

## Prompts for chatbots

Paste one of these into a chatbot. The chatbot opens the raw URL in the prompt and reads the whole file.

1. [Device signals list](#device-signals-list-buildpy) — turn one pinout, ICD, or datasheet into device `build.py`
2. [Part family](#part-family-library-skus) — encode a catalog of parts (connectors, backshells, terminals) into library SKUs
3. [Cable family](#cable-family-library-skus) — encode a catalog of cables into library SKUs
4. [Device family](#device-family-library-skus) — encode a catalog of devices into library SKUs
5. [System build instructions](#system-build-instructions) — write or edit a system `build.py`
6. [Harness build instructions](#harness-build-instructions) — write or edit a harness `build.py`, including layout
7. [CAD](#cad) — write a device body, or arrange those bodies in a system

### Device signals list (`build.py`)

Paste this with one device's pinout, ICD, or datasheet attached, plus your channel types and library URL if you know them, to get that device's `build.py`.

<details class="prompt" markdown="1">
<summary>Harnice device signals list</summary>

````markdown
# Harnice device signals list

The procedure is a skill in the Harnice command-line repository. It is not in this message.

The pinout, ICD, datasheet, spreadsheet, screenshot, or a path to that file is already in this chat, or it is already in the device revision folder. If it is not, say so and stop. Do not read the skill until it is. A catalog of device part numbers is the device family prompt. This prompt is one device.

https://github.com/harnice/harnice-cli

Clone that repository. Follow `skills/device-signals-list/SKILL.md`. The documentation is in the same clone at `src/harnice/docs/`. Start with `index.md`.

If you cannot clone the repository, open this URL, read the entire file, and follow it:

https://raw.githubusercontent.com/harnice/harnice-cli/main/skills/device-signals-list/SKILL.md

If you cannot read the whole file, say so and ask me to paste it. Do not write `build.py` until you have read the skill.
````

</details>

### Part family (library SKUs)

Paste this with the datasheet, the how-to-order page, and pictures of the part attached, and one sentence on the family and target folder, to get a library part for every SKU.

<details class="prompt" markdown="1">
<summary>Harnice part family</summary>

````markdown
# Harnice part family

The procedure is a skill in the Harnice command-line repository. It is not in this message.

The datasheet, how-to-order page, drawing, photo, or a path to that file is already in this chat, or it is already in the library repository. If it is not, say so and stop. Do not read the skill until it is. A catalog of cables is the cable family prompt. A catalog of devices is the device family prompt.

https://github.com/harnice/harnice-cli

Clone that repository. Follow `skills/part-family/SKILL.md`. The documentation is in the same clone at `src/harnice/docs/`. Start with `index.md`.

If you cannot clone the repository, open this URL, read the entire file, and follow it:

https://raw.githubusercontent.com/harnice/harnice-cli/main/skills/part-family/SKILL.md

If you cannot read the whole file, say so and ask me to paste it. Do not write the part family until you have read the skill.
````

</details>

### Cable family (library SKUs)

Paste this with a cable catalog or how-to-order page attached and one sentence on the family and target folder, to get a library cable for every SKU.

<details class="prompt" markdown="1">
<summary>Harnice cable family</summary>

````markdown
# Harnice cable family

The procedure is a skill in the Harnice command-line repository. It is not in this message.

The how-to-order page, datasheet, or a path to that file is already in this chat, or it is already in the library repository. If it is not, say so and stop. Do not read the skill until it is. A catalog of parts is the part family prompt. A catalog of devices is the device family prompt.

https://github.com/harnice/harnice-cli

Clone that repository. Follow `skills/cable-family/SKILL.md`. The documentation is in the same clone at `src/harnice/docs/`. Start with `index.md`.

If you cannot clone the repository, open this URL, read the entire file, and follow it:

https://raw.githubusercontent.com/harnice/harnice-cli/main/skills/cable-family/SKILL.md

If you cannot read the whole file, say so and ask me to paste it. Do not write the cable family until you have read the skill.
````

</details>

### Device family (library SKUs)

Paste this with a device catalog or how-to-order page and the pinouts attached, and one sentence on the family and target folder, to get a library device for every SKU.

<details class="prompt" markdown="1">
<summary>Harnice device family</summary>

````markdown
# Harnice device family

The procedure is a skill in the Harnice command-line repository. It is not in this message.

The how-to-order page, pinout, ICD, spreadsheet, or a path to that file is already in this chat, or it is already in the library repository. If it is not, say so and stop. Do not read the skill until it is. One device pinout is the device signals list prompt. A catalog of parts is the part family prompt.

https://github.com/harnice/harnice-cli

Clone that repository. Follow `skills/device-family/SKILL.md`. The documentation is in the same clone at `src/harnice/docs/`. Start with `index.md`.

If you cannot clone the repository, open this URL, read the entire file, and follow it:

https://raw.githubusercontent.com/harnice/harnice-cli/main/skills/device-family/SKILL.md

If you cannot read the whole file, say so and ask me to paste it. Do not write the device family until you have read the skill.
````

</details>

### System build instructions

Paste this, naming the system revision and what the script should do, to write or edit a system `build.py`.

<details class="prompt" markdown="1">
<summary>Harnice system build instructions</summary>

````markdown
# Harnice system build instructions

The procedure is a skill in the Harnice command-line repository. It is not in this message.

This message says the revision is a system, and what the script should do, or that revision is already open. If it does not, say so and stop. Do not read the skill until it does. A harness is a different skill. A device signals list is a different skill. A part, cable, or device family is a different skill.

https://github.com/harnice/harnice-cli

Clone that repository. Follow `skills/system/SKILL.md`. The calls and how to use them are in the same clone at `src/harnice/docs/`. Start with `index.md`.

If you cannot clone the repository, open this URL, read the entire file, and follow the skill:

https://raw.githubusercontent.com/harnice/harnice-cli/main/skills/system/SKILL.md

If you cannot read a whole file, say so and ask me to paste it. Do not write `build.py` until you have read the skill.
````

</details>

### Harness build instructions

Paste this, naming the harness revision and what the script should do, to write or edit a harness `build.py`, including node moves and backshell clocking.

<details class="prompt" markdown="1">
<summary>Harnice harness build instructions</summary>

````markdown
# Harnice harness build instructions

The procedure is a skill in the Harnice command-line repository. It is not in this message.

This message says the revision is a harness, and what the script should do, or that revision is already open. If it does not, say so and stop. Do not read the skill until it does. A system is a different skill. A device signals list is a different skill. A part, cable, or device family is a different skill.

https://github.com/harnice/harnice-cli

Clone that repository. Follow `skills/harness/SKILL.md`. The calls and how to use them are in the same clone at `src/harnice/docs/`. Start with `index.md`.

If you cannot clone the repository, open this URL, read the entire file, and follow the skill:

https://raw.githubusercontent.com/harnice/harnice-cli/main/skills/harness/SKILL.md

If you cannot read a whole file, say so and ask me to paste it. Do not write `build.py` until you have read the skill.
````

</details>

### CAD

Paste this, naming the shape and dimensions or which connectors fasten together, to write a device body or pose devices in a system.

<details class="prompt" markdown="1">
<summary>Harnice CAD</summary>

````markdown
# Harnice CAD

The procedure is a skill in the Harnice command-line repository. It is not in this message.

This message says the device body to write, or which devices to fasten, or that revision is already open. If it does not, say so and stop. Do not read the skill until it does. A device signals list is a different skill. A catalog of device part numbers is the device-family skill. A system build.py is a different skill.

https://github.com/harnice/harnice-cli

Clone that repository. Follow `skills/cad/SKILL.md`. The documentation is in the same clone at `src/harnice/docs/concepts/cad.md`.

If you cannot clone the repository, open this URL, read the entire file, and follow it:

https://raw.githubusercontent.com/harnice/harnice-cli/main/skills/cad/SKILL.md

If you cannot read the whole file, say so and ask me to paste it. Do not write a body until you have read the skill.
````

</details>

---

## Connect your AI app to Harnice (MCP)

Install the command-line package (`pip install harnice`). Then tell your AI app to start `harnice mcp`. The app runs it in the background and reads the skills and documentation that match your installed version. Nothing is cloned, and nothing has to be pasted.

- **Claude Code:** run `claude mcp add harnice -- harnice mcp` once.
- **Claude Desktop:** Settings → Developer → Edit Config, add the block below, and restart the app.
- **Cursor:** add the same block to `.cursor/mcp.json`.

```json
{ "mcpServers": { "harnice": { "command": "harnice", "args": ["mcp"] } } }
```

If the app cannot find `harnice`, give the full path that `which harnice` (macOS, Linux) or `where harnice` (Windows) prints.

The server offers these tools: `list_skills`, `get_skill` (the full instructions of one skill), `get_doc` (one documentation page), `list_schemas`, and `get_schema` (the exact build functions and data file columns; see [Schema](getting_started/schema.md)). Each skill is also a prompt you can pick from the app's prompt menu. Run your builds with the command-line package as usual.
