import argparse
import os
import sys
import shutil
import traceback
from time import sleep

try:
    from colorama import Fore, Style, just_fix_windows_console
except ImportError:
    class _PlainColor:
        YELLOW = ""
        RED = ""
        RESET_ALL = ""

    Fore = Style = _PlainColor()

    def just_fix_windows_console():
        return None

from harnice.lists import rev_history
from harnice import state
from harnice import fileio


def _colored(text, color):
    just_fix_windows_console()
    return "\n".join(
        f"{color}{line}{Style.RESET_ALL}" for line in str(text).splitlines()
    )


def warn(message):
    """
    Use this when a build should tell the user about a problem and continue. Raising an exception stops the build.

    Print ``Warning: {message}`` to stdout in yellow.

    **Args:**
    - `message`: Warning text (the ``Warning:`` prefix is added).
    """
    print(_colored(f"Warning: {message}", Fore.YELLOW), flush=True)


def fatal(message, code=1):
    """Print an error to stdout in red and exit."""
    print(_colored(f"Error: {message}", Fore.RED), flush=True)
    raise SystemExit(code)


def _excepthook(exc_type, exc, tb):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    print(
        _colored("".join(traceback.format_exception(exc_type, exc, tb)).rstrip(), Fore.RED),
        file=sys.stderr,
        flush=True,
    )

logo = [
    r"__/\\\_______________________________________________________________________________________        ",
    r" _\/\\\_______________________________________________________________________________________       ",
    r"  _\/\\\_____________________________________________________/\\\______________________________      ",
    r"   _\/\\\__________/\\\\\\\\\_____/\\/\\\\\\\___/\\/\\\\\\___\///______/\\\\\\\\_____/\\\\\\\\__     ",
    r"    _\/\\\\\\\\\\__\////////\\\___\/\\\/////\\\_\/\\\////\\\___/\\\___/\\\//////____/\\\/////\\\_    ",
    r"     _\/\\\/////\\\___/\\\\\\\\\\__\/\\\___\///__\/\\\__\//\\\_\/\\\__/\\\__________/\\\\\\\\\\\__   ",
    r"      _\/\\\___\/\\\__/\\\/////\\\__\/\\\_________\/\\\___\/\\\_\/\\\_\//\\\________\//\\///////___  ",
    r"       _\/\\\___\/\\\_\//\\\\\\\\/\\_\/\\\_________\/\\\___\/\\\_\/\\\__\///\\\\\\\\__\//\\\\\\\\\\_ ",
    r"        _\///____\///___\////////\//__\///__________\///____\///__\///_____\////////____\//////////__"
]

high_contrast_logo = [
    r"  /\\\                                                                                               ",
    r"  \/\\\                                                                                              ",
    r"   \/\\\                                                     /\\\                                    ",
    r"    \/\\\          /\\\\\\\\\     /\\/\\\\\\\   /\\/\\\\\\   \///      /\\\\\\\\     /\\\\\\\\       ",
    r"     \/\\\\\\\\\\  \////////\\\   \/\\\/////\\\ \/\\\////\\\   /\\\   /\\\//////    /\\\/////\\\     ",
    r"      \/\\\/////\\\   /\\\\\\\\\\  \/\\\   \///  \/\\\  \//\\\ \/\\\  /\\\          /\\\\\\\\\\\     ",
    r"       \/\\\   \/\\\  /\\\/////\\\  \/\\\         \/\\\   \/\\\ \/\\\ \//\\\        \//\\///////     ",
    r"        \/\\\   \/\\\ \//\\\\\\\\/\\ \/\\\         \/\\\   \/\\\ \/\\\  \///\\\\\\\\  \//\\\\\\\\\\  ",
    r"         \///    \///   \////////\//  \///          \///    \///  \///     \////////    \//////////  "
]

favicon = [
    r"  /\\\                  ",
    r"  \/\\\                 ",
    r"   \/\\\                ",
    r"    \/\\\               ",
    r"     \/\\\\\\\\\\       ",
    r"      \/\\\/////\\\     ",
    r"       \/\\\   \/\\\    ",
    r"        \/\\\   \/\\\   ",
    r"         \///    \///   "
]

def main():
    sys.excepthook = _excepthook
    import site

    from harnice.runtime import (
        apply_source_checkout_env,
        extra_package_dirs,
        user_packages_dir,
    )

    apply_source_checkout_env()
    # Packages the user installed from the console's Packages page, then
    # the user's own package folders picked there. addsitedir also follows
    # .pth files, which editable installs (pip install -e) rely on.
    sys.path.append(str(user_packages_dir()))
    for folder in extra_package_dirs():
        if folder.is_dir():
            site.addsitedir(str(folder))

    if len(sys.argv) >= 2 and sys.argv[1] == "--pip":
        # The app has no Python of its own to run pip with, so the console
        # runs pip through Harnice. Harnice ships with pip for this.
        from pathlib import Path

        import pip._vendor.distlib
        from pip._vendor.distlib import resources

        # On Windows, pip's distlib looks up its .exe launchers by asking a
        # table of module loaders where its package files are. Nuitka's loader
        # is not in that table, so pip fails before installing anything. The
        # plain file finder works, since the files sit next to the module.
        loader = pip._vendor.distlib.__loader__
        if type(loader) not in resources._finder_registry:
            resources.register_finder(loader, resources.ResourceFinder)

        from pip._internal.cli.main import main as pip_main
        from pip._internal.metadata.importlib import _compat, _envs

        # In the compiled app, Nuitka describes each bundled package with
        # its own Distribution class, whose _path is a str. pip reads _path
        # expecting a Path and crashes on .name, so hand it a Path.
        def info_location(dist):
            path = getattr(dist, "_path", None)
            return Path(path) if isinstance(path, str) else path

        _compat.get_info_location = info_location
        _envs.get_info_location = info_location

        # The console prints pip's output as it arrives through a pipe,
        # which Python would otherwise hold back in large blocks.
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(line_buffering=True)
        sys.exit(pip_main(sys.argv[2:]))
    if len(sys.argv) >= 2 and sys.argv[1] == "--docs":
        _print_docs_dir()
        return

    if len(sys.argv) >= 2 and sys.argv[1] == "--schema":
        # The schema ships next to this file in both a clone and an install.
        print(os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema"))
        return

    if len(sys.argv) >= 2 and sys.argv[1] == "--verify-revision":
        from harnice import fileio as fileio_mod

        fileio_mod.verify_revision_structure()
        return

    if len(sys.argv) >= 2 and sys.argv[1] == "--check-drawing":
        from harnice.project_types import part

        part.check_drawings(sys.argv[2:])
        return

    if len(sys.argv) >= 2 and sys.argv[1] in ("mcp", "--mcp"):
        from harnice import mcp_server

        mcp_server.serve()
        return

    if len(sys.argv) >= 2 and sys.argv[1] == "--gui-server":
        _run_console_server_only()
        return

    if len(sys.argv) == 1:
        _run_console()
        return

    # Ensure cwd exists
    try:
        cwd = os.getcwd()
    except (FileNotFoundError, PermissionError):
        fatal(
            "The current working directory is invalid "
            "(it may have been deleted or you lack permission to access it)."
        )

    if not os.path.exists(cwd):
        fatal(f"The current working directory no longer exists: {cwd}")

    # -----------------------------
    # Argument parsing
    # -----------------------------
    parser = argparse.ArgumentParser(
        prog="harnice",
        description="Electrical system CAD",
    )

    group = parser.add_mutually_exclusive_group(required=True)

    group.add_argument(
        "-b", "--build", action="store_true", help="Build the project normally"
    )

    group.add_argument(
        "--newrev",
        action="store_true",
        help="Create a new revision in the current working directory",
    )

    group.add_argument(
        "--newpn",
        action="store_true",
        help="Create a new part number from the current revision",
    )

    args = parser.parse_args()

    # -----------------------------
    # Handle new revision / part number creation and exit
    # -----------------------------
    if args.newrev:
        newrev()
        return

    if args.newpn:
        newpn()
        return

    # -----------------------------
    # Ensure we are inside a revision folder
    # -----------------------------
    fileio.verify_revision_structure()
    # A revision with a status (for example "released") opens read-only but never builds.
    if rev_history.info(field="status") != "":
        raise RuntimeError(
            f"Revision {state.rev} status is not clear. "
            f"Harnice only builds revisions with a blank status."
        )
    _ensure_drawnby()
    item_type = rev_history.info(field="project_type")
    state.set_project_type(item_type)

    # -----------------------------
    # Load project type module
    # -----------------------------
    try:
        product_module = __import__(
            f"harnice.project_types.{item_type}", fromlist=[item_type]
        )
    except ModuleNotFoundError:
        fatal(f"Unknown project type: '{item_type}'")

    # -----------------------------
    # Set the default fileio structure dict to the project type's file_structure()
    # -----------------------------
    if hasattr(product_module, "file_structure"):
        structure = product_module.file_structure()
        state.set_file_structure(structure)
    else:
        fatal(f"Project type '{item_type}' must define file_structure()")

    # -----------------------------
    # Generate project type file structure
    # -----------------------------
    if hasattr(product_module, "generate_structure"):
        product_module.generate_structure()
    else:
        fatal(f"Project type '{item_type}' must define generate_structure()")

    fileio.ensure_gitignore()

    # -----------------------------
    # Execute build logic
    # -----------------------------
    rev_history.update_datemodified()
    # PDF export shells out to Inkscape. Remember a binary found on this
    # machine so the drawing macro can call it. Absence does not stop a build
    # that never writes a PDF; the drawing macro reports it when it does.
    from harnice.utils.inkscape_utils import remember_inkscape

    remember_inkscape()
    # Channel-type rows stay in memory for this build. Drop them first so
    # this build reads the library file instead of an earlier build's copy.
    from harnice.project_types import chtype

    chtype._rows_cache.clear()
    # Each build writes how long it and its steps took to the app log, so a
    # slow build on another machine can be read from its logs folder.
    from harnice.gui import app_log

    app_log.start_build(item_type)
    try:
        product_module.build()
    except SystemExit as e:
        code = e.code
        if code is None:
            failed = False
        elif isinstance(code, int):
            failed = code != 0
        else:
            failed = True
        app_log.finish_build("failed" if failed else "succeeded")
        rev_history.update_last_build("failed" if failed else "succeeded")
        raise
    except Exception as exc:
        app_log.finish_build("failed")
        # Build errors belong in the console, not the GUI "failed to start" alert.
        try:
            rev_history.update_last_build("failed")
        except Exception:
            pass
        if _missing_inkscape(exc):
            from harnice.utils.inkscape_utils import inkscape_required_message

            fatal(inkscape_required_message())
        sys.excepthook(*sys.exc_info())
        raise SystemExit(1)

    app_log.finish_build("succeeded")
    rev_history.update_last_build("succeeded")
    return


def _missing_inkscape(exc):
    """True when a drawing export died because the Inkscape binary is absent.

    Macros copied into a project before the shared lookup still call a
    hardcoded path and raise ``FileNotFoundError``. Newer macros raise
    ``InkscapeNotFoundError``. Both should print one install sentence.
    """
    from harnice.utils.inkscape_utils import InkscapeNotFoundError

    if isinstance(exc, InkscapeNotFoundError):
        return True
    if isinstance(exc, FileNotFoundError):
        name = str(getattr(exc, "filename", "") or exc)
        return "inkscape" in name.lower()
    return False


def _docs_tree(path):
    return os.path.isfile(os.path.join(path, "index.md")) and os.path.isfile(
        os.path.join(path, "ai_prompts.md")
    )


def bundled_docs_dir():
    """Directory of the documentation that ships with this install.

    The command-line package keeps it next to this file. A full checkout
    keeps the same pages at the repository ``docs/`` folder.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    package_docs = os.path.join(here, "docs")
    if _docs_tree(package_docs):
        return package_docs
    checkout_docs = os.path.abspath(os.path.join(here, os.pardir, os.pardir, "docs"))
    if _docs_tree(checkout_docs):
        return checkout_docs
    return None


def _print_docs_dir():
    path = bundled_docs_dir()
    if not path:
        fatal(
            "This install has no documentation folder. "
            "The docs are at https://harnice.io/."
        )
    print(path, flush=True)


def _require_desktop():
    """The window ships in the desktop app. The pip package is the build command."""
    try:
        import harnice.gui.console_server  # noqa: F401
    except ModuleNotFoundError as exc:
        missing = exc.name or ""
        if missing == "harnice.gui" or missing.startswith("harnice.gui."):
            fatal(
                "This install of Harnice is the command-line package. "
                "Download the desktop app from https://harnice.io/."
            )
        raise


def _require_window():
    """pywebview has to be installed for the Python that is running now.

    The packaged app carries its own copy. A clone does not. ``pip`` on
    Windows often installs into a different Python than ``python`` or
    ``python3``, and the failure otherwise shows up later as a missing
    ``webview`` module.
    """
    from harnice.runtime import is_standalone_app, source_checkout_root

    if is_standalone_app():
        return
    try:
        import webview  # noqa: F401
    except ModuleNotFoundError:
        pass
    else:
        return
    exe = sys.executable
    folder = source_checkout_root() / "serve_console"
    if (folder / "pyproject.toml").is_file():
        target = str(folder)
    else:
        target = ""
    if sys.platform == "win32":
        command = f'& "{exe}" -m pip install '
    else:
        command = f'"{exe}" -m pip install '
    if target:
        command += f'-e "{target}"'
    else:
        command += "pywebview"
    fatal(
        "This Python does not have pywebview, so the console window cannot open.\n"
        f"{exe}\n"
        "The installed Harnice app has its own copy. Install into this Python, "
        "not a different pip:\n"
        f"{command}"
    )


def _run_console(open_browser=False):
    """Launch the Harnice console (can be run from any directory)."""
    _require_desktop()
    if not open_browser:
        _require_window()
    from harnice.runtime import apply_source_checkout_env

    apply_source_checkout_env()
    # Ensure function_index.json is up to date for the editor dropdowns
    print("\n", flush=True)
    print("Launching Harnice console...", flush=True)
    print("\n", flush=True)
    sleep(0.3)
    for line in logo:
        print(line, flush=True)
    print("\n\n", flush=True)
    sleep(0.6)

    from harnice.runtime import is_standalone_app

    if not is_standalone_app():
        from harnice.gui.build_instructions_gui import build as build_function_index

        build_function_index()

    from harnice.gui.console_server import run_server

    run_server(port=0, open_browser=open_browser)


def _run_console_server_only():
    """HTTP console backend for an extra native window (no Dock icon / no window)."""
    _require_desktop()
    from harnice.runtime import (
        apply_source_checkout_env,
        hide_from_dock,
        is_standalone_app,
    )

    apply_source_checkout_env()

    if is_standalone_app():
        hide_from_dock()
    else:
        from harnice.gui.build_instructions_gui import build as build_function_index

        build_function_index()

    from harnice.gui.console_server import run_server

    # Same as the first window: do not mount process cwd; open the first
    # recent project if any, otherwise start with nothing mounted.
    # "Open in new window" names the project to open instead.
    run_server(
        rev_folder=os.environ.get("HARNICE_OPEN_REV_FOLDER") or None,
        port=0,
        open_browser=False,
        native_window=False,
        remember=False,
    )


def _ensure_drawnby():
    """Ask for a drawn-by name when missing (interactive CLI only).

    Delegates to ``fileio.drawnby()``, which prompts and writes ``drawnby.json``
    when stdin is a terminal. Non-interactive runs (piped stdin, including the
    console Build button) leave a missing file for later ``fileio.drawnby()``
    calls to report.
    """
    if not fileio._should_prompt_for_identity_files():
        return
    fileio.drawnby()


def prompt(text, default=None):
    """Print a prompt and read a line from stdin.

    The prompt is written with a trailing newline and flushed so piped
    consumers (e.g. the Harnice console output panel, which reads line-by-line)
    can display it before the process blocks on input.
    """
    p = f"{text}"
    if default:
        p += f" [{default}]"
    p += ":"
    print(p, flush=True)
    try:
        line = input()
    except EOFError:
        return default
    return line.strip() or default


def _suggest_next_revision(current: str) -> str:
    """Suggest the next rev when current is all-digits or a single letter (A–Z / a–z)."""
    s = (current or "").strip()
    if not s:
        return "1"
    if s.isdigit():
        return str(int(s) + 1)
    if len(s) == 1:
        c = s
        if "A" <= c <= "Y":
            return chr(ord(c) + 1)
        if c == "Z":
            return "1"
        if "a" <= c <= "y":
            return chr(ord(c) + 1)
        if c == "z":
            return "1"
    return "1"


def newrev():
    from harnice import fileio

    """
    Create a new revision directory by copying the current revision's contents
    and updating filenames to reflect the new revision number.
    """
    # Ensure revision structure is valid and get context
    fileio.verify_revision_structure()
    _ensure_drawnby()

    current_r = state.partnumber("R")
    new_rev_number = prompt(
        f"Current rev number: {current_r}. Enter new rev number:",
        default=_suggest_next_revision(current_r),
    )

    new_rev_dir = os.path.join(
        fileio.part_directory(),
        fileio.revision_folder_name(new_rev_number),
    )

    # Ensure target directory does not already exist
    if os.path.exists(new_rev_dir):
        raise FileExistsError(f"Revision directory already exists: {new_rev_dir}")

    shutil.copytree(fileio.rev_directory(), new_rev_dir)

    # Walk the new directory and rename all files containing the old rev number
    for root, _, files in os.walk(new_rev_dir):
        for filename in files:
            new_suffix = f"rev{new_rev_number}"

            if state.partnumber("rev") in filename:
                old_path = os.path.join(root, filename)
                new_name = filename.replace(state.partnumber("rev"), new_suffix)
                new_path = os.path.join(root, new_name)

                os.rename(old_path, new_path)

    print(
        f"Successfully created new revision: {os.path.basename(new_rev_dir)}. Please cd into it."
    )


def newpn():
    """Create a new part-number directory by copying the current revision's contents
    and updating filenames to reflect the new part number (and optional new rev).
    """
    fileio.verify_revision_structure()
    _ensure_drawnby()

    current_pn = state.partnumber("pn")
    new_pn = prompt(
        f"Current part number: {current_pn}. Enter new part number:",
    )
    if not new_pn or not str(new_pn).strip():
        raise ValueError("New part number cannot be blank")
    new_pn = str(new_pn).strip()
    if any(c in new_pn for c in ("/", "\\")) or new_pn in (".", ".."):
        raise ValueError(f"Invalid part number: {new_pn}")

    current_r = state.partnumber("R")
    new_rev_number = prompt(
        f"Current rev number: {current_r}. Enter new rev number:",
        default="1",
    )
    if not new_rev_number or not str(new_rev_number).strip():
        raise ValueError("New rev number cannot be blank")
    new_rev_number = str(new_rev_number).strip()

    parent_dir = os.path.dirname(fileio.part_directory())
    new_pn_dir = os.path.join(parent_dir, new_pn)
    new_rev_dir = os.path.join(
        new_pn_dir,
        fileio.revision_folder_name(new_rev_number),
    )

    if os.path.exists(new_pn_dir):
        raise FileExistsError(f"Part number directory already exists: {new_pn_dir}")

    shutil.copytree(fileio.rev_directory(), new_rev_dir)

    old_rev_token = state.partnumber("rev")
    new_rev_token = f"rev{new_rev_number}"

    for root, _, files in os.walk(new_rev_dir):
        for filename in files:
            new_name = filename
            if current_pn in new_name:
                new_name = new_name.replace(current_pn, new_pn)
            if old_rev_token in new_name:
                new_name = new_name.replace(old_rev_token, new_rev_token)
            if new_name != filename:
                os.rename(os.path.join(root, filename), os.path.join(root, new_name))

    print(
        f"Successfully created new part number: {new_pn}/{os.path.basename(new_rev_dir)}. Please cd into it."
    )


def select_project_type():
    from harnice.project_types import available_names
    from harnice.runtime import has_interactive_terminal

    available_types = available_names()
    if not available_types:
        fatal("No project types are available")
    type_map = {p.lower(): p for p in available_types}

    # prompt_toolkit needs a real terminal; console Build uses pipes — use plain prompts.
    if not has_interactive_terminal():
        print(f"Valid project types: {', '.join(available_types)}")
        while True:
            print("Select project type:", flush=True)
            try:
                value = input().strip()
            except EOFError:
                # Nobody can answer (e.g. the console opening a project).
                fatal(
                    "Harnice needs a project type for this revision but cannot ask "
                    "here (see the line above for why). Check that the revision "
                    "history file is where that line says, with a project_type "
                    f"({', '.join(available_types)}), or create the project from "
                    "the Harnice console (New project…)."
                )
            if not value:
                continue
            key = value.lower()
            if key in type_map:
                return type_map[key]
            warn(
                f"Unrecognized project type '{value}'. "
                f"Valid options: {', '.join(available_types)}"
            )

    from prompt_toolkit import prompt as pt_prompt
    from prompt_toolkit.application.current import get_app
    from prompt_toolkit.completion import WordCompleter

    def show_completions_immediately():
        app = get_app()
        buf = app.current_buffer
        if buf.complete_state:
            buf.complete_next()
        else:
            buf.start_completion(select_first=False)

    completer = WordCompleter(
        available_types,
        ignore_case=True,
        sentence=True,
    )

    while True:
        value = pt_prompt(
            "Select project type: ",
            completer=completer,
            pre_run=show_completions_immediately,
        ).strip()

        if not value:
            continue

        key = value.lower()
        if key in type_map:
            return type_map[key]

        warn(
            f"Unrecognized project type '{value}'. "
            f"Valid options: {', '.join(available_types)}"
        )
