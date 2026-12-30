"""MODEL: brings everything along from the time the app was called Oxpecker.

The folders only get a new name, so nothing is copied or removed. If a folder
cannot be renamed, the app goes on using the old one (see own_folder()). The
paths of the PDFs in the library follow the folder with the PDFs. Everything
can be done again safely if the computer is switched off half-way.
"""

import json
import sqlite3
from pathlib import Path

from .system import NAME, OLD_NAME, home_folder, home_parent

IN_DOCUMENTS = ("Copris", "Oxpecker")  # the folder with PDFs: new, old
_HOMES = (("XDG_DATA_HOME", ".local/share"), ("XDG_CONFIG_HOME", ".config"))


def _rename(parent, new, old):
    """Give a folder its new name, unless there is one with that name.

    Arguments:
    parent -- the folder it is in
    new, old -- the names
    """
    parent = Path(parent)
    if (parent / old).is_dir() and not (parent / new).exists():
        try:
            (parent / old).rename(parent / new)
        except OSError:
            pass  # for example open in another program: the old one is used


def _follow(data, config, old, new):
    """Let the library point to the PDFs in the renamed folder.

    Arguments:
    data -- the folder with the library
    config -- the folder with the settings
    old, new -- the folder with the PDFs, before and now
    """

    def moved(path):
        """Return where a file is now.

        Arguments:
        path -- where it was
        """
        try:
            there = new / Path(path).relative_to(old)
        except ValueError:
            return path  # it was never in that folder
        return path if Path(path).exists() else str(there)

    if (data / "library.db").exists():
        db = sqlite3.connect(data / "library.db")
        for table, column in (("papers", "pdf"), ("reading", "path")):
            try:
                found = db.execute(f"SELECT rowid, {column} FROM {table}")
                changes = [
                    (moved(path), row)
                    for row, path in found.fetchall()
                    if path and moved(path) != path
                ]
                q = f"UPDATE OR IGNORE {table} SET {column} = ? "
                db.executemany(f"{q} WHERE rowid = ?", changes)
            except sqlite3.OperationalError:
                continue  # a very old library without this table
        db.commit()
        db.close()
    file = config / "settings.json"
    try:
        settings = json.loads(file.read_text("utf-8"))
    except (OSError, ValueError):
        return  # nothing was set yet
    before = json.dumps(settings)
    if settings.get("folder"):
        settings["folder"] = moved(settings["folder"])
    settings["filed"] = [
        [key, moved(a), moved(b), copied]
        for key, a, b, copied in settings.get("filed", [])
    ]
    if json.dumps(settings) != before:
        part = file.with_suffix(".tmp")
        part.touch(0o600)  # it can hold a key
        part.write_text(json.dumps(settings, indent=2), "utf-8")
        part.replace(file)


def bring_over(documents):
    """Give the folders of Oxpecker their new names.

    Arguments:
    documents -- the folder with the person's documents
    """
    for variable, fallback in _HOMES:
        _rename(home_parent(variable, fallback), NAME, OLD_NAME)
    _rename(documents, *IN_DOCUMENTS)
    new, old = (Path(documents) / name for name in IN_DOCUMENTS)
    if new.is_dir() and not old.exists():
        data, config = (home_folder(*home) for home in _HOMES)
        _follow(data, config, old, new)
