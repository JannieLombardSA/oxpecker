"""MODEL: the words a person reads, kept in one language file.

No sentence is written in the code. Each is found by its key in
lang/en-GB.json, for example say("find.title"). A translation is a copy of
that file with another name.
"""

import json
from functools import lru_cache
from pathlib import Path

LANGUAGE = "en-GB"
FOLDER = Path(__file__).resolve().parent.parent / "lang"


@lru_cache(maxsize=None)
def load(name=LANGUAGE):
    """Read one language file.

    Arguments:
    name -- the file name without .json

    Returns:
    The words as nested dictionaries.
    """
    return json.loads((FOLDER / f"{name}.json").read_text("utf-8"))


def raw(key, default=None):
    """Find the entry for a key, which can be text, a list or a group.

    Arguments:
    key -- the path to the entry, with dots, e.g. "find.title"
    default -- what to return when there is no such entry

    Returns:
    The entry, or `default`.
    """
    place = load()
    for part in key.split("."):
        if not isinstance(place, dict) or part not in place:
            return default
        place = place[part]
    return place


def say(key, **parts):
    """Return the words for a key, with its {parts} filled in.

    Arguments:
    key -- the path to the words, e.g. "find.title"
    parts -- values for the {names} in the words

    Returns:
    The finished text. A missing key returns the key itself, so a gap is
    visible on the screen instead of stopping the app.
    """
    text = raw(key)
    if not isinstance(text, str):
        return key
    return text.format(**parts) if parts else text


def count(key, number, **parts):
    """Return words that depend on a number: one paper, two papers.

    Arguments:
    key -- a group with the entries "one" and "many"
    number -- how many there are
    parts -- other values for the {names} in the words

    Returns:
    The finished text, with {n} replaced by the number.
    """
    form = "one" if number == 1 else "many"
    return say(f"{key}.{form}", n=f"{number:,}".replace(",", " "), **parts)
