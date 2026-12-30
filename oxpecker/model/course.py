"""MODEL: the short course on literature reviews.

The lessons are in lang/course.en-GB.json, so they can be changed or
translated without touching the code.
"""

import re
from html import escape

from .words import LANGUAGE, load


def lessons():
    """Return all lessons, in order."""
    return load(f"course.{LANGUAGE}")["lessons"]


def size():
    """Return how many lessons there are."""
    return len(lessons())


def for_step(step):
    """Return the lesson that explains a step of the guided review.

    Arguments:
    step -- one of guided.STEPS

    Returns:
    The number of the lesson, from 0.
    """
    # Steps without a lesson of their own use the one closest to them.
    near = {
        "known": "search",
        "double": "sort",
        "read": "sort",
        "together": "report",
    }
    step = near.get(step, step)
    steps = [x["step"] for x in lessons()]
    return steps.index(step) if step in steps else 0


def html(text):
    """Turn the simple marks in a lesson into HTML.

    Arguments:
    text -- text in which **this** is bold and *this* is slanted

    Returns:
    Safe HTML.
    """
    out = escape(text).replace("\n", "<br>")
    # "**who or what**" -> bold
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    # "*bush clearing*" -> slanted
    return re.sub(r"\*(.+?)\*", r"<i>\1</i>", out)
