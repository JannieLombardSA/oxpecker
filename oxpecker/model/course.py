"""MODEL: the courses of the Academy.

The lessons are in lang/course.en-GB.json, so they can be changed or
translated without touching the code. A lesson is known by the names of its
course and itself, such as "scoping/chart".
"""

import re
from html import escape

from .words import LANGUAGE, load, marked


def content():
    """Return everything in the file with courses."""
    return load(f"course.{LANGUAGE}")


def courses():
    """Return all courses, in order."""
    return content()["courses"]


def keys(course):
    """Return the names of the lessons of a course, in order.

    Arguments:
    course -- one of courses()
    """
    return [f"{course['key']}/{x['key']}" for x in course["lessons"]]


def find(key):
    """Find a lesson.

    Arguments:
    key -- its name, for example "scoping/chart"

    Returns:
    (its course, its place in the course from 0, the lesson).
    """
    for course in courses():
        names = keys(course)
        if key in names:
            i = names.index(key)
            return course, i, course["lessons"][i]
    raise KeyError(key)


def for_step(step, is_map=False):
    """Return the lesson that explains a step of the guided review.

    Arguments:
    step -- one of guided.STEPS, or "chart"
    is_map -- True for a scoping review

    Returns:
    The name of the lesson.
    """
    steps = content()["steps"]
    if is_map and step in content()["map_steps"]:
        return content()["map_steps"][step]
    return steps[step]


def _row(cells, tag):
    """Write one row of a table: words at the left, numbers at the right.

    Arguments:
    cells -- the texts
    tag -- "th" for the names of the columns, else "td"

    Returns:
    HTML.
    """
    out = ""
    for text in (c.strip() for c in cells):
        side = "right" if text.replace(",", "").isdigit() else "left"
        out += f'<{tag} align="{side}">{text}</{tag}>'
    return f"<tr>{out}</tr>"


def _tables(lines):
    """Put rows that follow each other together in a table.

    Arguments:
    lines -- the lines of a text, safe as HTML

    Returns:
    The lines, in which each table has become one line.
    """
    out, rows = [], []
    for line in [*lines, ""]:
        line = line.strip()
        if line.startswith("|") and line.endswith("|") and len(line) > 1:
            tag = "td" if rows else "th"  # the first row names the columns
            rows.append(_row(line[1:-1].split("|"), tag))
            continue
        if rows:
            out.append(
                '<table border="1" cellspacing="0" cellpadding="6">'
                + "".join(rows)
                + "</table>"
            )
            rows = []
        out.append(line)
    return out[:-1] if len(out) > 1 and not out[-1] else out


def html(text):
    """Turn the simple marks in a lesson into HTML.

    Arguments:
    text -- text in which **this** is bold, *this* is slanted, and [[kappa]]
        is a term with a question mark; a line that starts and ends with |
        is a row of a table

    Returns:
    Safe HTML.
    """
    out = "<br>".join(_tables(escape(text, quote=False).split("\n")))
    # "**who or what**" -> bold
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    # "*bush clearing*" -> slanted
    out = re.sub(r"\*(.+?)\*", r"<i>\1</i>", out)
    return marked(out, safe=True)


def sources(lesson):
    """Return the references of a lesson.

    Arguments:
    lesson -- the lesson

    Returns:
    A list of texts in the order of the alphabet, each with a link where
    there is one. *This* is slanted.
    """
    return sorted(content()["sources"][name] for name in lesson["sources"])
