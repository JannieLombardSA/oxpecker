"""MODEL: whether a language model runs on the graphics card.

On the card it answers in seconds, on the processor it can take a minute.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# The driver of NVIDIA has two halves that must have the same version: one in
# the heart of Linux, which only changes when the computer starts, and the
# files that programs use, which change as soon as an update is installed.
RUNNING = Path("/proc/driver/nvidia/version")
INSTALLED = Path("/usr/lib/x86_64-linux-gnu")
_VERSION = re.compile(r"\b\d{3,}(?:\.\d+)+\b")
_LIBRARY = "libnvidia-glcore.so."

# What the engine writes in its log. Other versions may use other words, and
# then it is not known where the model runs.
_CARD = re.compile(r"using device \S+ \((.+?)\) (?:\(|-)")
_NO_CARD = re.compile(r"no usable GPU found|No devices found")

CARD, PART, PROCESSOR = "card", "part", "processor"
RESTART, FAILED, NONE = "restart", "failed", "none"  # why not the card


@dataclass
class Place:
    """Where a language model runs."""

    where: str  # CARD, PART (divided over both) or PROCESSOR
    card: str = ""  # the name of the card, if it is known
    why: str = ""  # RESTART, FAILED or NONE


def driver_waits() -> bool:
    """Return True if the card needs a restart after an update.

    Without a card of NVIDIA, or on Windows, this is always False.
    """
    try:
        running = _VERSION.search(RUNNING.read_text("utf-8", "replace"))
        files = [p.name for p in INSTALLED.glob(f"{_LIBRARY}*")]
    except OSError:
        return False
    there = [name.removeprefix(_LIBRARY) for name in files]
    there = [v for v in there if _VERSION.fullmatch(v)]
    return bool(running and there and running[0] not in there)


def no_card(has_failed: bool = False) -> Place:
    """Return the Place of a model that runs on the processor.

    Arguments:
    has_failed -- True if the card was there, but could not be used
    """
    if driver_waits():
        return Place(PROCESSOR, why=RESTART)
    return Place(PROCESSOR, why=FAILED if has_failed else NONE)


def from_log(text: str, without: bool) -> Place | None:
    """Return where the engine runs its model.

    Arguments:
    text -- the log of the engine
    without -- True if it was started without the card, because that failed

    Returns:
    A Place, or None if the log does not say so.
    """
    if without:
        return no_card(has_failed=True)
    found = _CARD.search(text)
    if found:
        return Place(CARD, found[1])
    return no_card() if _NO_CARD.search(text) else None
