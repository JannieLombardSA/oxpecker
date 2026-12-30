"""MODEL: what differs between Linux and Windows.

On Linux the other programs that the app needs are packages of the system.
On Windows they come with the app, in the folder "tools".
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
NAME, OLD_NAME = "copris", "oxpecker"  # of the app's own folders
# PyInstaller unpacks the app in a folder that it calls _MEIPASS.
TOOLS = Path(getattr(sys, "_MEIPASS", "/nowhere")) / "tools"
# Without this Windows shows a black window for each program that runs.
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}


def program(name):
    """Find another program.

    Arguments:
    name -- for example "pdftotext"

    Returns:
    Its path, or None if it is not on this computer.
    """
    for folder in ("poppler", "llama"):
        file = TOOLS / folder / f"{name}.exe"
        if file.exists():
            return str(file)
    return shutil.which(name)


def styles_folder():
    """Return the folder with the reference styles and their languages."""
    mine = TOOLS / "csl"
    return (
        mine if mine.exists() else Path("/usr/share/citation-style-language")
    )


def own_folder(parent, name=NAME, old=OLD_NAME):
    """Return the folder of the app inside another one.

    Arguments:
    parent -- the folder it is in
    name -- what it is called
    old -- what it was called when the app was still Oxpecker. It is used as
        long as there is no new one, so that nobody's work goes missing.

    Returns:
    A Path, which may not exist yet.
    """
    parent = Path(parent)
    new, before = parent / name, parent / old
    return before if before.is_dir() and not new.exists() else new


def home_parent(variable, fallback):
    """Return the folder in which the app's own folder is.

    Arguments:
    variable -- the setting of Linux that says where such folders go
    fallback -- the usual place in the home folder on Linux
    """
    if WINDOWS:
        local = os.environ.get("LOCALAPPDATA")
        return Path(local or Path.home() / "AppData/Local")
    base = os.environ.get(variable)
    return Path(base) if base else Path.home() / fallback


def home_folder(variable, fallback):
    """Return the app's own folder, and make it if needed.

    Arguments:
    variable, fallback -- as in home_parent()

    Returns:
    A Path.
    """
    path = own_folder(home_parent(variable, fallback))
    if WINDOWS:
        path = path / "library"
    path.mkdir(parents=True, exist_ok=True)
    return path


def link_folder():
    """Return the folder with the files of the connection to an assistant."""
    return home_folder("XDG_CONFIG_HOME", ".config")
