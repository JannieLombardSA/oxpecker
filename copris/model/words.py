"""MODEL: the words a person reads, kept in one language file.

No sentence is written in the code. Each is found by its key in
lang/en-GB.json, for example say("find.title"). A translation is a copy of
that file with another name.
"""

import json
import re
from functools import lru_cache
from html import escape
from pathlib import Path

LANGUAGE = "en-GB"
FOLDER = Path(__file__).resolve().parent.parent / "lang"
# "[[kappa]]" or "[[kappa|Cohen's kappa]]": a term with a question mark
_TERM = re.compile(r"\[\[(\w+)(?:\|([^\]]+))?\]\]")
TERM_LINK = "term:"  # how the link of a question mark starts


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


def tip(words):
    """Return the explanation of a button, or an empty text.

    Arguments:
    words -- the words on the button
    """
    # "Found (12)": the number is not part of the name
    return raw("tips").get(re.sub(r" \([\d.]+(?: MB)?\)$", "", words), "")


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


def terms():
    """Return all terms that the app explains, by name."""
    return load(f"terms.{LANGUAGE}")["terms"]


def has_terms(text):
    """Return True if a text has terms with a question mark.

    Arguments:
    text -- words from the language file
    """
    return bool(_TERM.search(text))


def marked(text, safe=False):
    """Turn the marks around terms into links with a question mark.

    Arguments:
    text -- words with terms such as [[kappa]] or [[kappa|other words]]
    safe -- True if the text is HTML already

    Returns:
    HTML. A click on such a link gives TERM_LINK and the name of the term.
    """

    def link(m):
        """Return the link for one term.

        Arguments:
        m -- the match
        """
        shown = m.group(2) or escape(terms()[m.group(1)]["title"].lower())
        if not m.group(2) and terms()[m.group(1)]["title"].isupper():
            shown = shown.upper()  # "PCC" stays as it is
        return f'<a href="{TERM_LINK}{m.group(1)}">{shown}&nbsp;<b>?</b></a>'

    if not safe:
        text = escape(text, quote=False).replace("\n", "<br>")
    return _TERM.sub(link, text)
