"""MODEL: keeps a record of what went wrong, so that it can be mended.

The record stays on this computer. It holds the place in the code and the
kind of fault, and never what the person read or wrote.
"""

import faulthandler
import traceback
from pathlib import Path

from .. import __version__
from .store import now
from .system import home_folder

NAME = "faults.txt"
LARGEST = 200_000  # bytes; an older record is started again


def file_of(folder=None):
    """Return where the record is.

    Arguments:
    folder -- the folder of the library, or None for the usual place
    """
    place = folder or home_folder("XDG_DATA_HOME", ".local/share")
    return Path(place) / NAME


def watch(folder=None):
    """Also note a stop that Python itself can't report.

    Arguments:
    folder -- the folder of the library, or None for the usual place

    Returns:
    The open file, which must stay open as long as the app runs.
    """
    file = file_of(folder)
    if file.exists() and file.stat().st_size > LARGEST:
        file.unlink()
    record = file.open("a", encoding="utf-8")
    faulthandler.enable(record)
    return record


def note(kind, fault, trace, folder=None):
    """Write a fault down.

    Arguments:
    kind, fault, trace -- as Python gives them
    folder -- the folder of the library, or None for the usual place

    Returns:
    The file it was written to.
    """
    lines = traceback.format_tb(trace)
    file = file_of(folder)
    with file.open("a", encoding="utf-8") as record:
        record.write(f"\n{now()}  Copris {__version__}\n")
        record.write("".join(lines))
        record.write(f"{kind.__name__}\n")
        # The words of a fault can hold a title or a path, so only those of
        # faults in the code itself are kept.
        if kind in (AttributeError, NameError, TypeError, IndexError):
            record.write(f"{fault}\n")
    return file
