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


def home_folder(variable, fallback):
    """Return the app's own folder, and make it if needed.

    Arguments:
    variable -- the setting of Linux that says where such folders go
    fallback -- the usual place in the home folder on Linux

    Returns:
    A Path.
    """
    if WINDOWS:
        local = os.environ.get("LOCALAPPDATA")
        path = Path(local or Path.home() / "AppData/Local") / "Oxpecker"
        path = path / "library"  # the program itself is next to it
    else:
        base = os.environ.get(variable)
        path = Path(base) if base else Path.home() / fallback
        path = path / "oxpecker"
    path.mkdir(parents=True, exist_ok=True)
    return path
