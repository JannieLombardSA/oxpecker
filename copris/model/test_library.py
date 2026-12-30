"""MODEL: a copy of the library in which anything can be tried.

The copy has its own database and its own folder for PDFs. It points to the
real PDFs, which are only read: a PDF outside the folder of a library is
copied, never moved.
"""

import json
import shutil
import sqlite3
from pathlib import Path

from .system import home_folder

NAME = "test-library"


def folder_in(place):
    """Return the folder of the test library, and make it if needed.

    Arguments:
    place -- the ordinary folder

    Returns:
    A Path.
    """
    path = Path(place) / NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def make(data=None, config=None):
    """Make a fresh copy of the library. An older copy is replaced.

    Arguments:
    data -- the folder with the library, or None for the usual place
    config -- the folder with the settings, or None for the usual place

    Returns:
    The folder of the test library.
    """
    data = Path(data or home_folder("XDG_DATA_HOME", ".local/share"))
    config = Path(config or home_folder("XDG_CONFIG_HOME", ".config"))
    target = data / NAME
    shutil.rmtree(target, ignore_errors=True)
    target = folder_in(data)
    settings = {}
    try:
        settings = json.loads((config / "settings.json").read_text("utf-8"))
    except (OSError, ValueError):
        pass  # nothing was set yet
    settings |= {"folder": str(target / "PDFs"), "filed": []}
    text = json.dumps(settings, indent=2)
    place = target / "settings.json"
    place.touch(0o600)  # it can hold a key
    place.write_text(text, "utf-8")
    if (data / "library.db").exists():
        old = sqlite3.connect(data / "library.db")
        new = sqlite3.connect(target / "library.db")
        old.backup(new)
        old.close()
        new.close()
    return target


def find():
    """Return the folder of the test library, and make it if needed."""
    data = home_folder("XDG_DATA_HOME", ".local/share")
    if (data / NAME / "library.db").exists():
        return data / NAME
    return make()
