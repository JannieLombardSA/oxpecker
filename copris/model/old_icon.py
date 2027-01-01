"""MODEL: the icon of Oxpecker on the desktop, from before the app was Copris.

On Linux such an icon points to a file that went away with the old name, so a
click on it only gives an error.
"""

from __future__ import annotations

from pathlib import Path

OLD, NEW = "oxpecker.desktop", "copris.desktop"
MENUS = (
    Path.home() / ".local/share/applications",
    Path("/usr/share/applications"),
)


def find(desktop: Path) -> Path | None:
    """Return the old icon if it does not work any more.

    Arguments:
    desktop -- the folder with what is on the person's desktop

    Returns:
    Its Path, or None if there is none, or nothing to put in its place.
    """
    old = desktop / OLD
    is_there = old.is_symlink() or old.exists()
    return old if is_there and _entry() else None


def _entry() -> Path | None:
    """Return the entry of Copris in the menu, or None."""
    return next((m / NEW for m in MENUS if (m / NEW).is_file()), None)


def replace(old: Path) -> None:
    """Put an icon of Copris in the place of the old one.

    Arguments:
    old -- from find()
    """
    entry, new = _entry(), old.with_name(NEW)
    if entry and not (new.is_symlink() or new.exists()):
        new.symlink_to(entry)
    old.unlink()
