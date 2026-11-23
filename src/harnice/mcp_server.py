"""Serve the Harnice skills and docs to an AI app over MCP.

An AI app (Claude Code, Claude Desktop, Cursor) starts ``harnice mcp`` and
talks to it on stdin and stdout. Each line is one JSON-RPC message. Anything
printed to stdout that is not a message breaks the connection, so logs go to
stderr.

The skills and docs come from this install, so they match the installed
version of Harnice.
"""

import json
import os
import sys

import yaml

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")


def skills_dir():
    """Folder of agent skills that ships with this install.

    The command-line package keeps it next to this file. A full checkout
    keeps it at the repository ``skills/`` folder.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (
        os.path.join(here, "skills"),
        os.path.abspath(os.path.join(here, os.pardir, os.pardir, "skills")),
    ):
        if os.path.isdir(path):
            return path
    return None


def list_skills():
    """Each skill as a dict: id (folder name), name, description, path."""
    root = skills_dir()
    if root is None:
        return []
    skills = []
    for folder in sorted(os.listdir(root)):
        path = os.path.join(root, folder, "SKILL.md")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            text = f.read()
        meta = {}
        if text.startswith("---"):
            end = text.find("\n---", 3)
            if end != -1:
                meta = yaml.safe_load(text[3:end]) or {}
        skills.append(
            {
                "id": folder,
                "name": str(meta.get("name") or folder),
                "description": " ".join(str(meta.get("description") or "").split()),
                "path": path,
            }
        )
    return skills


def handle(message):
    """Answer one JSON-RPC message. Returns the reply, or None for a notification."""
    from harnice.cli import bundled_docs_dir

    def find_skill(name):
        name = name.strip().replace("\\", "/")
        if name.startswith("skills/"):
            name = name[len("skills/"):]
        if name.endswith("/SKILL.md"):
            name = name[: -len("/SKILL.md")]
        wanted = name.lower().replace("_", "-")
        for skill in list_skills():
            if wanted in (skill["id"].lower().replace("_", "-"), skill["name"].lower().replace("_", "-")):
                return skill
        return None

    def get_skill(name):
        skill = find_skill(name)
        if skill is None:
            known = ", ".join(s["id"] for s in list_skills())
            raise ValueError(f"No skill named {name!r}. Skills: {known}")
        with open(skill["path"], encoding="utf-8") as f:
            return f.read()

    def get_doc(path):
        root = bundled_docs_dir()
        if root is None:
            raise ValueError("This install has no bundled documentation.")
        rel = path.strip().replace("\\", "/").lstrip("/")
        for prefix in ("src/harnice/docs/", "harnice/docs/", "docs/"):
            if rel.startswith(prefix):
                rel = rel[len(prefix):]
                break
        if rel in ("", "."):
            rel = "index.md"
        full = os.path.realpath(os.path.join(root, rel))
        if os.path.commonpath([full, os.path.realpath(root)]) != os.path.realpath(root):
            raise ValueError(f"{path!r} is outside the documentation folder.")
        if not os.path.exists(full) and os.path.isfile(full + ".md"):
            full += ".md"
        if os.path.isdir(full):
            names = []
            for dirpath, _dirs, files in os.walk(full):
                for file in files:
                    if file.endswith(".md"):
                        names.append(os.path.relpath(os.path.join(dirpath, file), root).replace("\\", "/"))
            return "Pages in this folder:\n" + "\n".join(sorted(names))
        if not os.path.isfile(full):
            raise ValueError(f"No documentation page {rel!r}. Call get_doc with 'index.md' to see the pages.")
        with open(full, encoding="utf-8") as f:
            return f.read()

    def schema_files():
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema")
        names = []
        for dirpath, _dirs, files in os.walk(root):
            for file in files:
                if file.endswith(".json"):
                    names.append(os.path.relpath(os.path.join(dirpath, file), root).replace("\\", "/"))
        return root, sorted(names)

    def instructions():
        lines = [
            "Harnice is electrical system CAD. Its projects are built by build.py scripts.",
            "Before you write or edit Harnice build.py files, library parts, or project data, "
            "call get_skill for the skill whose description best matches the request and follow it. "
            "Do not ask the user which skill to follow. If the request is not clear, ask the user to clarify.",
            "A skill names documentation pages such as docs/concepts/systems.md. Read them with get_doc.",
            "The exact calls and columns are in the schema, not in the docs. get_schema('index.json') lists the files. "
            "get_schema('api/<module>.json') returns the public functions of one module with their parameters, "
            "for example api/instances.json. Do not call a build function that is not in the schema. "
            "get_schema('data/<list>.schema.json') returns the columns of one data file.",
            "The skills here match the installed Harnice. Skip any step that tells you to clone or pull "
            "the harnice-cli repository to read skills or docs.",
            "",
            "Skills:",
        ]
        for skill in list_skills():
            lines.append(f"- {skill['id']}: {skill['description']}")
        return "\n".join(lines)

    tools = [
        {
            "name": "list_skills",
            "description": "List the Harnice skills with the description of when to use each.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "get_skill",
            "description": (
                "Return the full instructions of one Harnice skill. Follow them. "
                "Pass the skill id from list_skills, for example 'harness', or a path like 'skills/harness/SKILL.md'."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Skill id or skills/<id>/SKILL.md"}},
                "required": ["name"],
            },
        },
        {
            "name": "get_doc",
            "description": (
                "Return one page of the Harnice documentation that matches the installed version. "
                "Pass a path like 'docs/concepts/systems.md' or 'index.md'. A folder path lists its pages."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Page path under the docs folder"}},
                "required": ["path"],
            },
        },
        {
            "name": "list_schemas",
            "description": "List the machine-readable Harnice schema files that match the installed version.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "get_schema",
            "description": (
                "Return one Harnice schema file. 'index.json' lists them all. 'api/<module>.json' is the public "
                "functions of one build module with parameters, types, defaults, return value, and errors. "
                "'data/<list>.schema.json' is the columns of one data file. 'project_layout.json' is the files "
                "of each project type."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Path from list_schemas, for example 'api/instances.json'"}},
                "required": ["name"],
            },
        },
    ]

    method = message.get("method")
    params = message.get("params") or {}
    if "id" not in message:
        return None

    def reply(result):
        return {"jsonrpc": "2.0", "id": message["id"], "result": result}

    def error(code, text):
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": code, "message": text}}

    if method == "initialize":
        asked = params.get("protocolVersion")
        try:
            from importlib.metadata import version

            harnice_version = version("harnice")
        except Exception:
            harnice_version = "0"
        return reply(
            {
                "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {}, "prompts": {}},
                "serverInfo": {"name": "harnice", "version": harnice_version},
                "instructions": instructions(),
            }
        )

    if method == "ping":
        return reply({})

    if method == "tools/list":
        return reply({"tools": tools})

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        # get_skill and get_schema name their input "name", get_doc names it "path". Models mix them up.
        wanted = str(args.get("name") or args.get("path") or "").strip()
        try:
            if name in ("get_skill", "get_schema") and not wanted:
                example = "harness" if name == "get_skill" else "api/instances.json"
                raise ValueError(f"{name} needs a 'name' argument, for example {example!r}.")
            if name == "list_skills":
                text = "\n".join(f"{s['id']}: {s['description']}" for s in list_skills()) or "No skills found."
            elif name == "get_skill":
                text = get_skill(wanted)
            elif name == "get_doc":
                text = get_doc(wanted)
            elif name == "list_schemas":
                text = "\n".join(schema_files()[1]) or "This install has no schema files."
            elif name == "get_schema":
                root, names = schema_files()
                rel = wanted.replace("\\", "/").split("schema/")[-1].lstrip("/")
                if not rel.endswith(".json"):
                    rel += ".json"
                if rel not in names:
                    # A bare file name such as 'cable_utils.json' finds 'api/cable_utils.json'.
                    same_file = [n for n in names if n.rsplit("/", 1)[-1] in (rel, rel[: -len(".json")] + ".schema.json")]
                    if len(same_file) > 1:
                        raise ValueError(f"{wanted!r} could be {' or '.join(same_file)}. Pass the full path.")
                    if not same_file:
                        raise ValueError(f"No schema named {wanted!r}. Schemas: {', '.join(names)}")
                    rel = same_file[0]
                with open(os.path.join(root, rel), encoding="utf-8") as f:
                    text = f.read()
            else:
                return error(-32602, f"Unknown tool {name!r}")
        except Exception as exc:
            return reply({"content": [{"type": "text", "text": str(exc)}], "isError": True})
        return reply({"content": [{"type": "text", "text": text}], "isError": False})

    if method == "prompts/list":
        return reply(
            {
                "prompts": [
                    {"name": s["id"], "title": f"Harnice: {s['name']}", "description": s["description"]}
                    for s in list_skills()
                ]
            }
        )

    if method == "prompts/get":
        skill = find_skill(str(params.get("name", "")))
        if skill is None:
            return error(-32602, f"Unknown prompt {params.get('name')!r}")
        with open(skill["path"], encoding="utf-8") as f:
            text = f.read()
        return reply(
            {
                "description": skill["description"],
                "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
            }
        )

    return error(-32601, f"Method not found: {method}")


def serve(stdin=None, stdout=None):
    """Read JSON-RPC messages line by line until stdin closes."""
    if stdin is None:
        stdin = sys.stdin
        stdin.reconfigure(encoding="utf-8")
    if stdout is None:
        stdout = sys.stdout
        stdout.reconfigure(encoding="utf-8", newline="\n")
    # A stray print anywhere in Harnice would corrupt the message stream.
    real_stdout = sys.stdout
    sys.stdout = sys.stderr
    try:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            else:
                try:
                    response = handle(message)
                except Exception as exc:
                    print(f"harnice mcp: {exc!r}", file=sys.stderr)
                    response = None
                    if isinstance(message, dict) and "id" in message:
                        response = {
                            "jsonrpc": "2.0",
                            "id": message["id"],
                            "error": {"code": -32603, "message": str(exc)},
                        }
            if response is not None:
                stdout.write(json.dumps(response) + "\n")
                stdout.flush()
    finally:
        sys.stdout = real_stdout
