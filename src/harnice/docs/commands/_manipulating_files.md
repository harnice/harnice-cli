# Keeping Track of Files

The `fileio` module keeps files organized. With the tools described in this page, you should never need to reference a file by constructing a path from scratch.

## Part number and revision folders

Harnice requires a revision folder and a part number folder to be able to build any project.

```python
# suppose your part number is "123456" and your revision is "A"

|-- A123456/
    L--   revA/
```

If you're starting a new project, click **New project…** in Harnice. Harnice creates the part-number folder, the first revision folder, and the right file structure.

Revision history data will be stored automatically inside the part number folder. That is the file that tells Harnice what kind of project you're currently working on, among other things. 

If you need to make a new revision of a project, right-click the project and choose **New rev…**.

## Project file structures

Projects and macros have their own pre-defined **file structure**. It's stored as a function inside the Harnice source code. Here's an example of the **Harness** one:

```python
def file_structure(): # example of a file structure of a project
    return {
        "build.py": "build instructions",
        "instances.json": "instances",
        "libhist.tsv": "library history",
        "flat.csv": "flattened network",
        "available.json": "available network",
        "chosen.json": "chosen network",
        "entities.json": "chosen entity list",
    }
```

A file structure is defined for each project or macro. It is automatically passed into the code when that project or macro is ran. 

Here's the basics of how to read a file structure dictionary:

- **Files**: each file is a key–value pair where the **key** is the filename and the **value** is a short, human-readable **file key** (e.g. `"myfile.tsv": "signals list"`). You use the file key with `fileio.path("signals list")`.
- **Directories**: a directory is a key whose **value** is another dict (empty `{}` or more key–value pairs). The **key** is the directory name and is what you pass to `fileio.dirpath("dirname")`.

## Quick-start: accessing default files


??? info "`fileio.path(target_value, structure_dict=None, base_directory=None)`"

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

??? info "`fileio.dirpath(target_key, structure_dict=None, base_directory=None)`"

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



Use these two functions to access fils of any project. For most purposes, you can omit `structure_dict` and `base_directory`.

## The other arguments in `fileio.path()` and `fileio.dirpath()`

You can see from the above two functions that there are two optional arguments: `structure_dict` and `base_directory`. Here's what those mean:

**`structure_dict`:**

 - This is the file structure dictionary that is actually parsed to find the file path.
 - By default, the file structure of the project that's currently being run by Harnice is passed in at runtime.
 - Alternatively, if you need to pass a special structure dict in, you can do that here. You can do this, for example, if you have a custom macro or a custom file structure preference for an existing project.

**`base_directory`:**

 - This is the directory from which the relative paths from the file structure dictionary originates. 
 - By default, this is set to the revision folder of the project you're working on. This means that the file structure dictionary of the project is in reference to, or added on top of, the revision file of the current project.
 - If you need to reference files in another project, for example, or recursively with a macro that's called as an instance, that has its own sub-instances, you can change the base directory of the file structure dictionary to point to wherever you want with this. 

## Parametric file names in your folder structure

You can add extra arguments to `file_structure()` (and pass a custom dict into fileio) for more complex layouts. For example, maybe you need a filename that is controlled by a variable, like in this example:

```python
def macro_file_structure(page_name=None, page_counter=None):
    return {
        f"{artifact_id}-mastercontents.svg": "master contents svg",
        f"{artifact_id}.pdf": "output pdf",
        "page_svgs": {
            f"{page_counter}-{page_name}-user-editable.svg": "user editable page svg"
        },
    }
```

## Accessing the current part number and rev

Behind the scenes, Harnice stores the current part number and revision number in the module `state`. You can query it in any format you may need. 

??? info "`state.partnumber(format)`"

    Use this when a build needs the part number or revision of the open revision in one of the formats "pn", "R", "rev", or "pn-rev".
    
    Return the current part number and/or revision in the requested format.
    
    Assumes `state.pn` and `state.rev` are set (e.g. by `fileio.verify_revision_structure()`).
    For a part `"mypart"` and rev `1`:
    
    **Args:**
    
    - **format** — One of:
        - `"pn-rev"`: full part-rev string, e.g. `"mypart-rev1"`
        - `"pn"`: part number only, e.g. `"mypart"`
        - `"rev"`: revision label, e.g. `"rev1"`
        - `"R"`: revision number only, e.g. `"1"`
    
    **Returns:** The requested substring of `"pn-revRev"` (e.g. `"mypart-rev1"`) (`str`).
    
    **Raises:** `ValueError` if **format** is not one of the options above.

??? info "`state.set_pn(x)`"

    Use this when the runner records the part number of the revision that is open. verify_revision_structure calls this. A build script does not.
    
    Set the current part number (e.g. `"mypart"`). Called by `fileio.verify_revision_structure()`.
    
    **Args:**
    - `x`: Part number string, for example ``"mypart"``. Later calls to ``partnumber`` read this value.

??? info "`state.set_rev(x)`"

    Use this when the runner records the revision token of the folder that is open. verify_revision_structure calls this. A build script reads state.rev instead.
    
    Set the current revision (number or string, e.g. 1 or "A"). Called by `fileio.verify_revision_structure()`.
    
    **Args:**
    - `x`: Revision number or letter, for example ``1`` or ``"A"``. ``partnumber`` formats this as ``rev1`` or ``revA``.

??? info "`state.set_project_type(x)`"

    Use this when the runner records the project type of the revision that is open. A build script does not call this.
    
    Set the current project type (e.g. `"harness"`, `"system"`).
    
    **Args:**
    - `x`: Project type name, for example ``"harness"``, ``"system"``, or ``"device"``.

??? info "`state.set_harness(x)`"

    Use this when the harness refdes of the build that is running needs to be recorded. system.build() clears it, and import_harness_from_harnice_system sets it to the harness being imported.
    
    Set the current harness context (used during build).
    
    **Args:**
    - `x`: Harness name for this build. New instances pick it up when they do not set ``harness`` themselves.

??? info "`state.set_file_structure(x)`"

    Use this when the runner records the file structure for the project type that is open. fileio.path and fileio.dirpath read it. A build script does not call this.
    
    Set the default file structure dict used by `fileio.path()` and `fileio.dirpath()`.
    
    The CLI calls this with the current project type's `file_structure()` result.
    
    **Args:**
    - `x`: File-structure dict. ``fileio.path`` and ``fileio.dirpath`` resolve keys against it.


---
##Commands
*These functions are already available in build instructions as `fileio`. Use them as written.*
??? info "`fileio.part_directory()`"

    Use this when a build needs the part folder of the revision that is open. The revision history file lives there.
    
    Return the part directory: the parent of the current working directory.
    
    When running in a revision folder (e.g. `rev1`), this is the part folder
    (e.g. `mypart`). Equivalent to `os.path.dirname(os.getcwd())`.

??? info "`fileio.rev_directory()`"

    Use this when a build needs the revision folder that is open. During harnice -b that folder is the current working directory.
    
    Return the current revision directory (the current working directory).
    
    All project file-structure paths are resolved relative to this directory.
    Same as `os.getcwd()`.

??? info "`fileio.read_tsv(filepath, delimiter='\t')`"

    Use this when a build needs the rows of a tab-separated file, given either a file key such as "signals list" or a path already returned by fileio.path.
    
    Read a TSV file and return a list of row dicts (one dict per row, keys from header).
    
    If **filepath** is an existing file path, that file is read. If not, **filepath** is
    treated as a file key and `fileio.path(filepath)` is used to resolve the path
    (e.g. `"instances"` or `"signals list"`).
    
    **Args:**
    
    - **filepath** — Path to a TSV file, or a file key (e.g. `"instances"`).
    - **delimiter** — Column delimiter; default `"\t"`.
    
    **Returns:** List of dicts, one per data row, with keys from the header row (`list`).
    
    The instances file and post harness instances file are JSON files
    (``instances.json``, ``instances_w_hrns.json``). For those, the rows come from
    `instances.read_file`.
    
    **Raises:** `FileNotFoundError` if the path does not exist or the resolved path does not exist.

??? info "`fileio.ensure_gitignore()`"

    Use this when the runner writes the revision's ``.gitignore`` from the project type's ``gitignore_rules``. It runs during ``harnice -b``, before the script. A build script does not call this.
    
    Missing rules are appended. Rules already present are left as they are.
    An empty list does not create a file.

??? info "`fileio.verify_revision_structure()`"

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

??? info "`fileio.harnice_root()`"

    Use this when a build needs the Harnice user-data folder, where repository locations and drawnby.json live.
    
    Return the Harnice user-data directory on this computer.

??? info "`fileio.drawnby()`"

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

??? info "`fileio.today()`"

    Use this when a build needs today's date as M/D/YY, such as a date on the revision that is open.
    
    Return today's date as a short string: `M/D/YY` (e.g. `2/12/25`).

??? info "`fileio.silentremove(filepath)`"

    Use this when a build needs a file or folder deleted and should continue if that path is already gone.
    
    Remove a file or directory and its contents if it exists.
    
    No-op if the path does not exist. Removes symlinks as files (does not follow).
    
    **Args:**
    
    - **filepath** — Path to the file or directory to remove.

??? info "`fileio.harnice_version()`"

    Use this when a revision-history row needs the Harnice version that ran the build.
    
    Return the git commit of this Harnice checkout when the application is a
    clone. Return the installed application version tag (for example ``v0.7.9``)
    when Harnice is an installed package or the standalone app.
    
    Returns ``"UNKNOWN"`` when neither a commit nor a package version can be read.


## Output

??? info "`cli.warn(message)`"

    Use this when a build should tell the user about a problem and continue. Raising an exception stops the build.
    
    Print ``Warning: {message}`` to stdout in yellow.
    
    **Args:**
    - `message`: Warning text (the ``Warning:`` prefix is added).

