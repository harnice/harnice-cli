import ast
import os
import os.path
import datetime
import shutil
import csv
import json
import re
import subprocess
import sys
import tempfile
from harnice import state

# standard punctuation:
#  .  separates between name hierarchy levels
#  _  means nothing, basically a space character
#  -  if multiple instances are found at the same hierarchy level with the same name,
# this separates name from unique instance identifier

# Read-only copy of the library revision a pull used, inside an instance folder.
LIBRARY_USED_DIR = "lib"


def harnice_root():
    """
    Use this when a build needs the Harnice user-data folder, where repository locations and drawnby.json live.

    Return the Harnice user-data directory on this computer.
    """
    from harnice.runtime import user_data_dir

    return str(user_data_dir())


# ``rev1``, ``rev11``, ``revA``. Avoid matching ordinary names like ``review``.
_SHORT_REV_FOLDER_RE = re.compile(r"^rev([0-9]+|[A-Za-z])$")


def revision_folder_parts(path=None):
    """Return ``(pn, rev_suffix)`` if ``path`` is a ``rev{rev}`` folder, else ``None``.

    Part number is the parent folder name.
    """
    from harnice.runtime import long_path

    folder = os.path.normpath(long_path(os.path.abspath(path or os.getcwd())))
    name = os.path.basename(folder)
    parent = os.path.basename(os.path.dirname(folder))
    match = _SHORT_REV_FOLDER_RE.fullmatch(name)
    if match:
        return parent, match.group(1)
    return None


def revision_folder_name(rev):
    """Directory name for a revision: ``rev{rev}``."""
    return f"rev{rev}"


def list_revision_folders(part_dir):
    """Return ``{rev_suffix: abs_path}`` for revision folders under ``part_dir``."""
    found = {}
    try:
        names = os.listdir(part_dir)
    except OSError:
        return found
    for name in names:
        folder = os.path.join(part_dir, name)
        if not os.path.isdir(folder):
            continue
        parts = revision_folder_parts(folder)
        if parts is None:
            continue
        _pn, suffix = parts
        found[str(suffix)] = os.path.normpath(os.path.abspath(folder))
    return found


def _parse_revision_history_date(value):
    """Parse a revision-history date (``M/D/YY``), or return ``None``."""
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    for fmt in ("%m/%d/%y", "%m/%d/%Y", "%Y-%m-%d", "%m-%d-%y", "%m-%d-%Y"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _rev_cell_suffix(value):
    """Revision label from a history cell: ``1``, ``A``, or ``rev1`` → ``1``."""
    text = "" if value is None else str(value).strip()
    if len(text) >= 4 and text[:3].lower() == "rev":
        rest = text[3:].strip()
        if rest:
            return rest
    return text


def _folder_for_rev_suffix(folders, suffix):
    """Return the on-disk revision folder for ``suffix``, if one exists."""
    if suffix in folders:
        return folders[suffix]
    from harnice.lists import rev_history

    for key, path in folders.items():
        if rev_history._revs_equivalent(key, suffix):
            return path
    return None


def _most_recent_revision_in_part_folder(part_dir):
    """Return the latest edited ``rev*`` folder, or ``None`` if this is not a part folder.

    A part folder is a real Harnice project when ``{part}-revision_history.tsv``
    names this folder in ``pn`` and at least one of those revisions exists on
    disk. Among those rows, the latest ``datemodified`` wins. A later row wins
    when dates tie or are blank.
    """
    part_name = os.path.basename(part_dir)
    if not part_name or part_name in (".", ".."):
        return None
    history_path = os.path.join(part_dir, f"{part_name}-revision_history.tsv")
    if not os.path.isfile(history_path):
        return None
    folders = list_revision_folders(part_dir)
    if not folders:
        return None
    try:
        with open(history_path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            names = reader.fieldnames
            if not names:
                return None
            reader.fieldnames = [str(name or "").strip() for name in names]
            required = {"pn", "rev", "project_type"}
            if not required.issubset(set(reader.fieldnames)):
                return None
            rows = list(reader)
    except (OSError, csv.Error, UnicodeError):
        return None

    best = None
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        pn = str(row.get("pn") or "").strip()
        if pn != part_name:
            continue
        suffix = _rev_cell_suffix(row.get("rev"))
        if not suffix:
            continue
        rev_folder = _folder_for_rev_suffix(folders, suffix)
        if not rev_folder:
            continue
        edited = _parse_revision_history_date(row.get("datemodified"))
        # Missing or unreadable dates sort before any real date. Later rows
        # break ties, including when every date is blank.
        rank = (edited or datetime.date.min, index)
        if best is None or rank > best[0]:
            best = (rank, rev_folder)
    if best is None:
        return None
    return best[1]


def resolve_project_open_folder(folder):
    """Return the revision folder to open for ``folder``.

    A ``rev{rev}`` folder is returned unchanged. A part folder is accepted when
    ``{part}-revision_history.tsv`` names that folder and lists a revision that
    exists on disk; the revision with the latest ``datemodified`` is returned.

    Returns ``None`` when ``folder`` is neither a revision folder nor a
    validated part folder. Building still requires a revision folder; this
    helper is for opening a project.
    """
    if not folder or not os.path.isdir(folder):
        return None
    folder = os.path.normpath(os.path.abspath(folder))
    if revision_folder_parts(folder) is not None:
        return folder
    return _most_recent_revision_in_part_folder(folder)


def is_revision_folder(path=None):
    """True if ``path`` (default cwd) is a ``rev{N}`` folder."""
    return revision_folder_parts(path) is not None


def _stdin_can_prompt():
    from harnice.runtime import has_interactive_terminal

    return has_interactive_terminal()


def _should_prompt_for_identity_files():
    from harnice.runtime import is_standalone_app

    if is_standalone_app():
        return False
    return _stdin_can_prompt()


def repository_locations_path():
    """Absolute path to ``repository_locations.csv`` (the file may not exist yet)."""
    return os.path.join(harnice_root(), "repository_locations.csv")


def read_repository_locations():
    """Return ``[{repo_url, local_path}, ...]`` from ``repository_locations.csv``.

    Missing file → empty list. Lines starting with ``#`` and a ``repo_url`` header
    row are skipped. Handles files written with or without a header.
    """
    path = repository_locations_path()
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for parts in csv.reader(f):
            if not parts:
                continue
            url = (parts[0] or "").strip()
            if not url or url.startswith("#"):
                continue
            if url.lower() == "repo_url":
                continue
            local = (parts[1] if len(parts) > 1 else "").strip()
            rows.append({"repo_url": url, "local_path": local})
    return rows


def write_repository_locations(rows):
    """Replace ``repository_locations.csv`` with **rows** (list of ``repo_url``/``local_path`` dicts)."""
    path = repository_locations_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["repo_url", "local_path"])
        for row in rows:
            writer.writerow(
                [
                    str((row or {}).get("repo_url") or "").strip(),
                    str((row or {}).get("local_path") or "").strip(),
                ]
            )
    return path


# Public library repos the first-run / Help setup wizard offers to clone.
BASIC_LIBRARY_REPOS = (
    "https://github.com/harnice/harnice-aerospace-library",
    "https://github.com/harnice/harnice-av-library",
    "https://github.com/harnice/harnice-general-library",
)


def ensure_repository_locations():
    """Create an empty ``repository_locations.csv`` (header only) if missing.

    Unlike ``path("repository locations")``, this never prompts. New installs
    start empty so the console can offer the library setup walkthrough.
    """
    path = repository_locations_path()
    if os.path.exists(path):
        return path
    write_repository_locations([])
    return path


def repository_locations_empty():
    """True when the CSV is missing or has no non-blank repository rows."""
    path = repository_locations_path()
    if not os.path.exists(path):
        return True
    for row in read_repository_locations():
        url = (row.get("repo_url") or "").strip()
        local = (row.get("local_path") or "").strip()
        if url or local:
            return False
    return True


def part_directory():
    """
    Use this when a build needs the part folder of the revision that is open. The revision history file lives there.

    Return the part directory: the parent of the current working directory.

    When running in a revision folder (e.g. `rev1`), this is the part folder
    (e.g. `mypart`). Equivalent to `os.path.dirname(os.getcwd())`.
    """
    return os.path.dirname(os.getcwd())


def rev_directory():
    """
    Use this when a build needs the revision folder that is open. During harnice -b that folder is the current working directory.

    Return the current revision directory (the current working directory).

    All project file-structure paths are resolved relative to this directory.
    Same as `os.getcwd()`.
    """
    return os.getcwd()


def atomic_write_text(filepath, text, encoding="utf-8"):
    """Replace ``filepath`` so a reader never sees a truncated file.

    The new text is written to a temporary file in the same directory, then
    ``os.replace`` swaps it into place. Line endings are left as given, so
    Windows text mode does not rewrite them while the file is open.
    """
    directory = os.path.dirname(os.path.abspath(filepath)) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, filepath)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def silentremove(filepath):
    """
    Use this when a build needs a file or folder deleted and should continue if that path is already gone.

    Remove a file or directory and its contents if it exists.

    No-op if the path does not exist. Removes symlinks as files (does not follow).

    **Args:**

    - **filepath** — Path to the file or directory to remove.
    """
    if os.path.exists(filepath):
        if os.path.isfile(filepath) or os.path.islink(filepath):
            os.remove(filepath)  # remove file or symlink
        elif os.path.isdir(filepath):
            shutil.rmtree(filepath)  # remove directory and contents


def drawnby_path():
    """Absolute path to ``drawnby.json`` (the file may not exist yet)."""
    return os.path.join(harnice_root(), "drawnby.json")


def read_drawnby():
    """Return ``{"name": ...}`` from ``drawnby.json``, or ``None`` if missing/invalid."""
    path = drawnby_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        name = data.get("name")
        return {"name": "" if name is None else str(name)}
    except (OSError, json.JSONDecodeError, TypeError):
        return None


def write_drawnby(name):
    """Write ``drawnby.json`` with ``{"name": name}``. Name must be non-blank."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Drawn-by name cannot be blank")
    path = drawnby_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"name": name}, f)
        f.write("\n")
    return path


_SETUP_PROGRESS_STATES = frozenset({"open", "done", "waived"})
_SETUP_PROGRESS_TEXT_FIELDS = ("note", "path", "draft")


def setup_progress_path():
    """Absolute path to ``setup_progress.json`` (the file may not exist yet).

    Lives in the Harnice app-data folder, next to ``drawnby.json``.
    """
    return os.path.join(harnice_root(), "setup_progress.json")


def _setup_progress_text(value, limit=500):
    text = "" if value is None else str(value).strip()
    if len(text) > limit:
        return text[:limit]
    return text


def _normalize_setup_progress(data):
    """Return ``{"cwd", "items"}`` with only known checklist fields."""
    empty = {"cwd": "", "items": {}}
    if not isinstance(data, dict):
        return empty
    items = {}
    raw_items = data.get("items")
    if isinstance(raw_items, dict):
        for key, row in raw_items.items():
            item_id = _setup_progress_text(key, 300)
            if not item_id or not isinstance(row, dict):
                continue
            state = str(row.get("state") or "open").strip().lower()
            if state not in _SETUP_PROGRESS_STATES:
                state = "open"
            cleaned = {"state": state}
            for field in _SETUP_PROGRESS_TEXT_FIELDS:
                if field in row:
                    cleaned[field] = _setup_progress_text(row.get(field))
            items[item_id] = cleaned
    return {"cwd": _setup_progress_text(data.get("cwd"), 1000), "items": items}


def read_setup_progress():
    """Return setup-checklist progress from ``setup_progress.json``.

    Missing or unreadable file → ``{"cwd": "", "items": {}}``.
    """
    path = setup_progress_path()
    if not os.path.exists(path):
        return {"cwd": "", "items": {}}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {"cwd": "", "items": {}}
    return _normalize_setup_progress(data)


def write_setup_progress(data):
    """Write ``setup_progress.json`` in the app-data folder.

    Unknown fields are dropped. Item ``state`` is ``open``, ``done``, or
    ``waived``.
    """
    cleaned = _normalize_setup_progress(data)
    path = setup_progress_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, indent=2)
        f.write("\n")
    return path


def _collect_structure_file_keys(data):
    """Return every file-key string stored as a value in a file structure."""
    keys = set()
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, str):
                keys.add(value)
            else:
                keys |= _collect_structure_file_keys(value)
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                keys.add(item)
            else:
                keys |= _collect_structure_file_keys(item)
    return keys


def _project_types_for_file_key(target_value):
    """Project types whose ``file_structure()`` contains ``target_value``."""
    import importlib

    from harnice.project_types import available_names

    owners = []
    for name in available_names():
        try:
            mod = importlib.import_module(f"harnice.project_types.{name}")
            structure = mod.file_structure()
        except Exception:
            continue
        if target_value in _collect_structure_file_keys(structure):
            owners.append(name)
    return owners


def missing_file_key_message(target_value):
    """Explain a missing file key, including when another project type owns it.

    ``signals_list.new()`` looks up ``"signals list"``. That key exists only on
    a device. A system or harness revision hits this instead of a bare
    "could not find filepath" error.
    """
    current = str(getattr(state, "project_type", "") or "").strip()
    others = [name for name in _project_types_for_file_key(target_value) if name != current]
    if others:
        if len(others) == 1:
            used_by = f"the {others[0]} project type"
        else:
            used_by = "these project types: " + ", ".join(others)
        where = (
            f"this revision's project type is '{current}'"
            if current
            else "this revision has no project type set"
        )
        return (
            f"Could not find filepath of '{target_value}'. "
            f"That file is used by {used_by}, and {where}. "
            "Is the project type set correctly? "
            "Check the project_type column in the revision history."
        )
    if current:
        return (
            f"Could not find filepath of '{target_value}'. "
            f"It is not in the '{current}' project type's file structure. "
            "Is the project type set correctly? "
            "Check the project_type column in the revision history."
        )
    return (
        f"Could not find filepath of '{target_value}'. "
        "Is the project type set correctly? "
        "Check the project_type column in the revision history."
    )


def path(target_value, structure_dict=None, base_directory=None):
    """
    Use this when a build needs the path of a file in the revision that is open, looked up by its file key (for example "instances" or "revision history").

    Return the full path to a file identified by its file key.

    * file structure dict (`state.file_structure`, or **structure_dict** if provided) is searched for a *value* equal to **target_value**. The path is built from the rev directory + **base_directory** (if any) + the key path to that value.

    **Special Target Values:**

    - **`revision history`:** the revision history file of the project you're currently working on
    - **`gitignore`:** `.gitignore` in the revision folder
    - **`repository locations`:** the repository locations file on your computer (`repository_locations.csv`)
    - **`drawnby`:** the text file on your computer that stores your name
    - **`rev directory`:** the revsion directory of the project you're currently working on
    - **`part directory`:** the part directory of the project you're currently working on

    **Args:**

    - **target_value** — File key to look up (e.g. `"signals list"`, `"build instructions"`).
    - **structure_dict** — Optional. Override the default structure (e.g. for a macro).
        If `None`, uses `state.file_structure`.
    - **base_directory** — Optional. Subdirectory under the rev directory to use as
        the root for structure paths. If `None` or `""`, paths are under the rev directory only.

    **Returns:** Absolute path to the file (`str`).

    **Raises:** `TypeError` if **target_value** is not found in the structure (for non-special keys).
    The message names the project types that use that file key, and the project
    type of the revision that is open, so a wrong ``project_type`` in the
    revision history is visible.

    **First run**
    - If `repository locations` is missing, Harnice creates an empty CSV without
      prompting. Setup-checklist progress (finished and waived rows) is stored in
      ``setup_progress.json`` in that same folder. If `drawnby.json` is missing,
      the CLI (`harnice -b`, `--newrev`, `--newpn`) asks for your name when stdin
      is a terminal and writes it there. The desktop app asks from Settings
      (gear) → Drawn by… instead. The name is never guessed.

    """
    # FILES NOT DEPENDENT ON PRODUCT TYPE
    if target_value == "revision history":
        file_path = os.path.join(
            part_directory(), f"{state.partnumber('pn')}-revision_history.tsv"
        )
        return file_path

    if target_value == "gitignore":
        return os.path.join(rev_directory(), ".gitignore")

    # FILES DEPENDENT ON HARNICE ROOT

    if target_value == "repository locations":
        csv_path = repository_locations_path()
        if not os.path.exists(csv_path):
            ensure_repository_locations()
        return csv_path

    if target_value == "drawnby":
        return drawnby_path()

    # FILES INSIDE OF A STRUCURE DEFINED BY FILEIO
    # look up from default structure state if not provided
    if structure_dict is None:
        structure_dict = state.file_structure

    def recursive_search(data, path):
        if isinstance(data, dict):
            for key, value in data.items():
                if value == target_value:
                    return path + [key]
                result = recursive_search(value, path + [key])
                if result:
                    return result
        elif isinstance(data, list):
            for index, item in enumerate(data):
                if item == target_value:
                    return path + [f"[{index}]"]
                result = recursive_search(item, path + [f"[{index}]"])
                if result:
                    return result
        return None

    path_value = recursive_search(structure_dict, [])

    if not path_value:
        raise TypeError(missing_file_key_message(target_value))
    if base_directory in [None, ""]:
        return os.path.join(rev_directory(), *path_value)
    else:
        return os.path.join(rev_directory(), base_directory, *path_value)


def dirpath(target_key, structure_dict=None, base_directory=None):
    """
    Use this when a build needs the path of a folder in the revision that is open, looked up by its directory name (for example "instance_data" or "contexts").

    Return the full path to a directory identified by its key in the file structure.

    Searches the file structure (`state.file_structure` or **structure_dict**) for a
    *key* equal to **target_key** (directory names are keys; file keys are values).
    The path is built from the rev directory + **base_directory** (if any) + the path to that key.

    **Special Target Keys:**

    - **`part directory`:** part directory of the project you're currently working on
    - **`rev directory`:** rev directory of the project you're currently working on

    **Args:**

    - **target_key** — Directory name in the structure (e.g. `"lists"`, `"maps"`).
        Pass `None` to get the rev directory (or rev + **base_directory**).
    - **structure_dict** — Optional. Override the default structure. If `None`, uses `state.file_structure`.
    - **base_directory** — Optional. Subdirectory under the rev directory. If `None` or `""`,
        paths are under the rev directory only.

    **Returns:** Absolute path to the directory (`str`).

    **Raises:** `TypeError` if **target_key** is not `None` and not found in the structure.
    """
    if target_key == "rev directory":
        return rev_directory()

    if target_key == "part directory":
        return part_directory()

    if target_key is None:
        if base_directory in [None, ""]:
            return os.path.join(rev_directory())
        else:
            return os.path.join(rev_directory(), base_directory)

    if structure_dict is None:
        structure_dict = state.file_structure

    def recursive_search(data, path):
        if isinstance(data, dict):
            for key, value in data.items():
                # if the current key matches, return its path immediately
                if key == target_key:
                    return path + [key]
                # otherwise, keep descending
                result = recursive_search(value, path + [key])
                if result:
                    return result
        elif isinstance(data, list):
            for index, item in enumerate(data):
                result = recursive_search(item, path + [f"[{index}]"])
                if result:
                    return result
        return None

    path_key = recursive_search(structure_dict, [])
    if not path_key:
        raise TypeError(f"Could not find directory '{target_key}'.")
    if base_directory in [None, ""]:
        return os.path.join(rev_directory(), *path_key)
    else:
        return os.path.join(rev_directory(), base_directory, *path_key)


def worktree_main_copy(folder):
    """``(main_path, worktree_root)`` for **folder**.

    When **folder** sits in a linked git worktree (a branch worktree in app
    data), ``main_path`` is the same folder in the repository's main folder
    and ``worktree_root`` is the worktree's root. Otherwise ``main_path`` is
    **folder** and ``worktree_root`` is ``""``. Reads git's pointer files
    (``.git`` → ``gitdir`` → ``commondir``); starts no git process.
    """
    path = os.path.normpath(os.path.abspath(os.path.expanduser(str(folder or ""))))
    cursor = path
    while True:
        entry = os.path.join(cursor, ".git")
        if os.path.isdir(entry):
            return path, ""
        if os.path.isfile(entry):
            break
        parent = os.path.dirname(cursor)
        if parent == cursor:
            return path, ""
        cursor = parent
    try:
        with open(os.path.join(cursor, ".git"), encoding="utf-8") as fh:
            line = fh.read().strip()
        if not line.startswith("gitdir:"):
            return path, ""
        git_dir = line.split(":", 1)[1].strip()
        if not os.path.isabs(git_dir):
            git_dir = os.path.join(cursor, git_dir)
        with open(os.path.join(git_dir, "commondir"), encoding="utf-8") as fh:
            common = fh.read().strip()
    except OSError:
        # No commondir: a submodule, not a worktree.
        return path, ""
    if not os.path.isabs(common):
        common = os.path.join(git_dir, common)
    common = os.path.normpath(common)
    if os.path.basename(common) != ".git":
        return path, ""
    main = os.path.dirname(common)
    return os.path.normpath(os.path.join(main, os.path.relpath(path, cursor))), cursor


def _head_branch(git_dir):
    try:
        with open(os.path.join(git_dir, "HEAD"), encoding="utf-8") as fh:
            head = fh.read().strip()
    except OSError:
        return ""
    prefix = "ref: refs/heads/"
    return head[len(prefix):] if head.startswith(prefix) else ""


def _sparse_holds(sparse_file, rel):
    """True when a cone-mode sparse-checkout file checks out folder *rel*."""
    try:
        with open(sparse_file, encoding="utf-8") as fh:
            lines = {line.strip() for line in fh if line.strip()}
    except OSError:
        return True  # not sparse: the whole tree is checked out
    parts = rel.strip("/").split("/")
    for i in range(1, len(parts) + 1):
        folder = "/" + "/".join(parts[:i]) + "/"
        # "/a/" with "!/a/*/" includes only a's own files; alone, all of a.
        if folder in lines and "!" + folder + "*/" not in lines:
            return True
    return False


def worktrees_holding(folder):
    """Branch worktrees that also check out **folder**, which is in a main folder.

    Returns ``[(branch, worktree_root), ...]``. Reads ``.git/worktrees/*``
    directly, so it is cheap enough to ask during a build.
    """
    path = os.path.normpath(os.path.abspath(str(folder or "")))
    cursor = path
    while not os.path.isdir(os.path.join(cursor, ".git")):
        parent = os.path.dirname(cursor)
        if parent == cursor:
            return []
        cursor = parent
    admin = os.path.join(cursor, ".git", "worktrees")
    if not os.path.isdir(admin):
        return []
    rel = os.path.relpath(path, cursor).replace(os.sep, "/")
    found = []
    for name in sorted(os.listdir(admin)):
        entry = os.path.join(admin, name)
        try:
            with open(os.path.join(entry, "gitdir"), encoding="utf-8") as fh:
                wt_root = os.path.dirname(os.path.normpath(fh.read().strip()))
        except OSError:
            continue
        if not os.path.isdir(wt_root):
            continue
        if _sparse_holds(os.path.join(entry, "info", "sparse-checkout"), rel):
            found.append((_head_branch(entry), wt_root))
    return found


_worktree_notes_printed = set()


def note_reference_in_worktree(folder, label):
    """Print a ``harnice:`` line when a referenced **folder** is also in a branch worktree.

    References always resolve to the main folder (``docs/getting_started/worktrees.md``).
    This says so when a branch worktree holds another copy that the build did
    not use. Printed once per folder per process.
    """
    path = os.path.normpath(os.path.abspath(str(folder or "")))
    if path in _worktree_notes_printed:
        return
    try:
        holding = worktrees_holding(path)
    except Exception:
        return
    holding = [(b, root) for b, root in holding if b]
    if not holding:
        return
    _worktree_notes_printed.add(path)
    cursor = path
    while not os.path.isdir(os.path.join(cursor, ".git")):
        cursor = os.path.dirname(cursor)
    main_branch = _head_branch(os.path.join(cursor, ".git")) or "detached"
    for branch, _root in holding:
        print(
            f"harnice: {label} is also in worktree {branch}; this build used the main "
            f"folder's copy (branch {main_branch}). Delete the {branch} worktree and check out {branch} "
            "in the main folder to build against it."
        )


def library_identity_for_path(folder):
    """If **folder** sits inside a library, return ``(repo_url, lib_subpath)``.

    ``lib_subpath`` is the path under the matching ``local_path`` from
    ``repository_locations.csv`` (trailing ``/``), or ``""`` if **folder** is
    the library root itself.

    Containment is an exact string prefix after ``abspath`` / ``normpath`` —
    no case folding, no ``relpath``. Longest matching library root wins.
    A folder in a branch worktree is matched as its copy in the main folder,
    which is where ``repository_locations.csv`` points.
    """
    folder = str(folder or "").strip()
    if not folder:
        return "", ""
    folder = worktree_main_copy(folder)[0]
    folder = folder.replace("\\", "/").rstrip("/")
    if not folder:
        return "", ""

    lib_locs = repository_locations_path()
    if not os.path.exists(lib_locs):
        return "", ""
    try:
        rows = read_tsv(lib_locs, delimiter=",")
    except Exception:
        return "", ""

    best_root_len = -1
    library_repo = ""
    library_subpath = ""
    for row in rows:
        local = str(row.get("local_path") or "").strip()
        if not local:
            continue
        local = os.path.normpath(os.path.abspath(os.path.expanduser(local)))
        local = local.replace("\\", "/").rstrip("/")
        if not local:
            continue
        if folder == local:
            rest = ""
        elif folder.startswith(local + "/"):
            rest = folder[len(local) + 1 :] + "/"
        else:
            continue
        if len(local) < best_root_len:
            continue
        best_root_len = len(local)
        library_repo = str(row.get("repo_url") or "").strip()
        library_subpath = rest
    return library_repo, library_subpath


def ensure_gitignore():
    """
    Use this when the runner writes the revision's ``.gitignore`` from the project type's ``gitignore_rules``. It runs during ``harnice -b``, before the script. A build script does not call this.

    Missing rules are appended. Rules already present are left as they are.
    An empty list does not create a file.
    """
    import importlib

    name = str(getattr(state, "project_type", "") or "").strip()
    if not name:
        return
    module = importlib.import_module(f"harnice.project_types.{name}")
    rules = []
    for rule in getattr(module, "gitignore_rules", []):
        rule = str(rule).strip()
        if rule:
            rules.append(rule)
    if not rules:
        return

    gitignore_path = path("gitignore")
    if os.path.isfile(gitignore_path):
        with open(gitignore_path, encoding="utf-8") as handle:
            text = handle.read()
    else:
        text = ""
    existing = {line.strip() for line in text.splitlines()}
    missing = [rule for rule in rules if rule not in existing]
    if not missing:
        return
    if text and not text.endswith("\n"):
        text += "\n"
    text += "".join(rule + "\n" for rule in missing)
    atomic_write_text(gitignore_path, text)


def verify_revision_structure():
    """
    Use this when the runner checks that the current folder is a revision and records its part number and revision. It runs before the script. A build script does not call this.

    Ensure the current directory is a valid revision folder and set `state.pn` and `state.rev`.

    Called before building and when the console opens a project.

    **Behavior:**

    - If cwd is a `rev<N>` folder: sets `state.pn` and `state.rev` from the path.
    - If cwd is a part folder that contains rev folders: prints a message and exits.
    - Otherwise: fails — create new projects from the Harnice console (**New project…**).

    Ensures revision_history exists and that the revision status is blank (Harnice only
    builds revisions with blank status). Updates revision_history library_repo /
    library_subpath from the current path. Does not change ``datemodified``; that
    is stamped when the project is built.
    """
    from harnice.lists import rev_history

    cwd = os.getcwd()
    cwd_name = os.path.basename(cwd)
    identity = revision_folder_parts(cwd)

    # --- 1) Already in a rev folder? (``rev1``; rev can be a number or letter) ---
    if identity is not None:
        parent, suffix = identity
        state.set_pn(parent)
        state.set_rev(int(suffix) if suffix.isdigit() else suffix)

    # --- 2) In a part folder that contains revision folders? ---
    elif list_revision_folders(cwd):
        print(f"This is a part folder ({cwd_name}).")
        print(f"Please `cd` into a revision folder (e.g. `rev1`) and rerun.")
        raise SystemExit(1)

    # --- 3) No revision structure ---
    else:
        raise RuntimeError(
            f"No valid Harnice file structure detected in '{cwd_name}'. "
            "Open a revision folder (e.g. MyPart/rev1), or create a project "
            "from the Harnice console (New project…)."
        )

    # --- Ensure revision_history entry exists ---
    try:
        try:
            rev_history.info()
        except ValueError:
            rev_history.append(next_rev=state.rev)
        except FileNotFoundError:
            rev_history.append(next_rev=state.rev)

        # --- Status must be blank to proceed ---
        if rev_history.info(field="status") != "":
            raise RuntimeError(
                f"Revision {state.rev} status is not clear. "
                f"Harnice only builds revisions with a blank status."
            )

        print(f"Loaded PN: {state.pn}, Rev: {state.rev}")
        rev_history.update_library_identity()
    except RuntimeError as exc:
        if "another program has it open" in str(exc):
            print(exc)
            raise SystemExit(1) from None
        raise

    return 0


def today():
    """
    Use this when a build needs today's date as M/D/YY, such as a date on the revision that is open.

    Return today's date as a short string: `M/D/YY` (e.g. `2/12/25`).
    """
    d = datetime.date.today()
    return f"{d.month}/{d.day}/{d.year % 100}"


def harnice_version():
    """
    Use this when a revision-history row needs the Harnice version that ran the build.

    Return the git commit of this Harnice checkout when the application is a
    clone. Return the installed application version tag (for example ``v0.7.9``)
    when Harnice is an installed package or the standalone app.

    Returns ``"UNKNOWN"`` when neither a commit nor a package version can be read.
    """
    from harnice.runtime import is_standalone_app, no_console_kwargs, source_checkout_root

    if not is_standalone_app():
        root = source_checkout_root()
        if (root / ".git").exists():
            try:
                commit = (
                    subprocess.check_output(
                        ["git", "rev-parse", "HEAD"],
                        cwd=str(root),
                        stderr=subprocess.DEVNULL,
                        **no_console_kwargs(),
                    )
                    .decode("utf-8")
                    .strip()
                )
                if commit:
                    return commit
            except Exception:
                pass
    try:
        from importlib.metadata import version

        ver = (version("harnice") or "").strip()
        if ver:
            return ver if ver[:1] in "vV" else "v" + ver
    except Exception:
        pass
    return "UNKNOWN"


def get_git_hash_of_harnice_src():
    """Return ``harnice_version()``. Older build scripts call this name."""
    return harnice_version()


def read_tsv(filepath, delimiter="\t"):
    """
    Use this when a build needs the rows of a tab-separated file, given either a file key such as "signals list" or a path already returned by fileio.path.

    Read a TSV file and return a list of row dicts (one dict per row, keys from header).

    If **filepath** is an existing file path, that file is read. If not, **filepath** is
    treated as a file key and `fileio.path(filepath)` is used to resolve the path
    (e.g. `"instances"` or `"signals list"`).

    **Args:**

    - **filepath** — Path to a TSV file, or a file key (e.g. `"instances"`).
    - **delimiter** — Column delimiter; default `"\\t"`.

    **Returns:** List of dicts, one per data row, with keys from the header row (`list`).

    The instances file and post harness instances file are JSON files
    (``instances.json``, ``instances_w_hrns.json``). For those, the rows come from
    `instances.read_file`.

    **Raises:** `FileNotFoundError` if the path does not exist or the resolved path does not exist.
    """
    if not str(filepath).endswith(".json") and not os.path.isfile(filepath):
        try:
            resolved = path(filepath)
        except TypeError:
            resolved = ""  # not a file key; the code below raises as before
        if resolved.endswith(".json"):
            filepath = resolved
    if str(filepath).endswith(".json"):
        from harnice.lists import instances

        return instances.read_file(filepath)
    try:
        with open(filepath, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f, delimiter=delimiter))
    except FileNotFoundError:
        filepath = path(filepath)
        try:
            with open(filepath, newline="", encoding="utf-8") as f:
                return list(csv.DictReader(f, delimiter=delimiter))
        except FileNotFoundError:
            raise FileNotFoundError(
                f"Expected csv or tsv file with delimiter '{delimiter}' at path or key {filepath}"
            )


def parse_jsonish(raw, expected=dict):
    """
    Use this when a build has one list-file cell that should hold a dict or list, such as an ``attributes_json`` or ``appearance`` value.

    Return the dict or list ``raw`` holds, or ``None``.

    ``raw`` that is already a value of type ``expected`` is returned as it is
    (the instances file stores dicts and lists directly). Text is read as JSON
    first, then as a Python literal such as ``{'x': 1.0}``, which some TSV
    cells still hold. Blank, unreadable or wrong-type values return ``None``,
    so callers write ``fileio.parse_jsonish(raw) or {}``.

    **Args:**
    - `raw`: The cell value.
    - `expected` (type or tuple of types): ``dict`` (default), ``list``, or ``(dict, list)``.
    """
    if isinstance(raw, expected):
        return raw
    text = "" if raw is None else str(raw).strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        # TSV cells written with str() hold Python literals, such as "{'x': 1.0}".
        try:
            parsed = ast.literal_eval(text)
        except (ValueError, SyntaxError):
            return None
    return parsed if isinstance(parsed, expected) else None


def drawnby():
    """
    Use this when a build needs the name stored on this computer as the person who drew the work.

    Load and return the contents of the drawnby file (path from `fileio.path("drawnby")`).

    The drawnby file stores author/credits info on this computer.

    That file should be structured like this, and this function will return exactly the same as a json object:
    ```json
    {
        "name": "K SHUTT"
    }
    ```
    Use case:
    ```python
    name = fileio.drawnby().get("name")
    ```

    The CLI asks for this name on a terminal when the file does not exist yet.
    The desktop app asks from Settings (gear) → Drawn by….
    """
    data = read_drawnby()
    name = ((data or {}).get("name") or "").strip()
    if name:
        return {"name": name}

    path = drawnby_path()
    if _should_prompt_for_identity_files():
        if os.path.exists(path):
            print(f"Drawn-by name is not set in:\n{path}", flush=True)
        else:
            print(f"drawnby.json was not found at:\n{path}", flush=True)
        while True:
            print("Enter your drawn-by name:", flush=True)
            try:
                line = input()
            except EOFError:
                break
            name = (line or "").strip()
            if not name:
                print("Drawn-by name cannot be blank.", flush=True)
                continue
            write_drawnby(name)
            return {"name": name}

    raise RuntimeError(
        "Drawn-by name is not set. Open the Harnice console and use "
        "Settings (gear) → Drawn by… to enter your name, "
        f'or write {{"name": "YOUR NAME"}} to {path}.'
    )
