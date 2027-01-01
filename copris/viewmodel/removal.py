"""VIEW-MODEL: deleting something for good, with everything that belongs to it.

What is deleted is first shown to the person: what gets lost, and every file.
The files go to the wastebasket of the computer, so a mistake can be undone.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QFile


@dataclass
class Removal:
    """Something that the person wants to delete."""

    name: str
    forget: Callable[
        [], Any
    ]  # takes it out of the app, once its files are gone
    lost: list[str] = field(default_factory=list)  # what gets lost, in words
    places: list[Path] = field(default_factory=list)  # its files and folders

    @property
    def files(self) -> list[Path]:
        """Return every file that goes, also those inside a folder."""
        out = []
        for place in map(Path, self.places):
            if place.is_dir():
                out += sorted(p for p in place.rglob("*") if p.is_file())
            elif place.exists():
                out.append(place)
        return out


def to_bin(path: Path) -> bool:
    """Move a file or folder to the wastebasket.

    Arguments:
    path -- which one

    Returns:
    True if it is there now. Some disks have no wastebasket.
    """
    done = QFile.moveToTrash(str(path))
    return bool(done[0] if isinstance(done, tuple) else done)


def _erase(path: Path) -> bool:
    """Delete a file or folder at once.

    Arguments:
    path -- which one

    Returns:
    True if it is gone.
    """
    try:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    except OSError:
        return False
    return True


def carry_out(removal: Removal, forever: bool = False) -> list[Path]:
    """Delete something.

    Arguments:
    removal -- the Removal
    forever -- True to delete files that can't go to the wastebasket

    Returns:
    The files and folders that are still there. As long as there are any, the
    app keeps the rest too, so nothing is left behind without a trace.
    """
    away = _erase if forever else to_bin
    left = [p for p in map(Path, removal.places) if p.exists() and not away(p)]
    if not left:
        removal.forget()
    return left
