"""MODEL: explains a piece of text that the person does not understand.

First comes the glossary that belongs to the app (lang/glossary.en-GB.json).
It was written for this and always gives the same answer. For anything else,
or for how it was used in this paper, the language model can help. What the
model says here is general knowledge that can't be checked against the
paper, and the app says so.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .summary import numbers_in
from .words import LANGUAGE, load, say

LONGEST = 1500  # characters of highlighted text that are explained
# Numbers that every researcher uses, such as the 0.05 limit
COMMON = {"0.05", "95", "100", "1", "2", "0"}
_FORMULA = re.compile(r"\$([^$\n]{1,40})\$")  # "$P < 0.05$"
_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z\u201c\"(])")
_SPELT = re.compile(r"\b(?:zero|nought|oh) point\b", re.I)
MOST = 4  # glossary entries shown for one piece of text


def _pattern(name: str) -> re.Pattern[str]:
    """Return a pattern that finds a term as a word of its own.

    Arguments:
    name -- the term in small letters, e.g. "se" or "p <"

    Returns:
    A compiled regular expression.
    """
    # "t-test" also finds "t test" and "t\u2013test"
    body = re.escape(name).replace(r"\-", r"[-\u2010-\u2015 ]")
    body = body.replace(r"\ ", r"\s*" if name.startswith("p ") else r"\s+")
    # Short forms such as "SE" must be written in capitals, or every "se"
    # in another word or language would be found.
    short = name.isalpha() and len(name) <= 4
    if short:
        body = re.escape(name.upper()) + "s?"
    return re.compile(rf"(?<!\w){body}(?!\w)", 0 if short else re.I)


def all() -> Any:
    """Return every entry of the glossary."""
    return load(f"glossary.{LANGUAGE}")["terms"]


def lookup(text: str) -> list[dict[str, str]]:
    """Find the glossary entries for the terms in a text.

    Arguments:
    text -- what the person highlighted

    Returns:
    A list of entries (title, text, watch), in the order the terms appear.
    """
    found = []
    for entry in load(f"glossary.{LANGUAGE}")["terms"]:
        hits = [_pattern(n).search(text) for n in entry["names"]]
        places = [h.start() for h in hits if h]
        if places:
            found.append((min(places), entry))
    found.sort(key=lambda f: f[0])
    return [entry for _, entry in found[:MOST]]


def ask(
    helper: Any,
    text: str,
    around: str,
    title: str,
    told: Callable[[str], object] | None = None,
    stopped: Callable[[], bool] | None = None,
) -> str:
    """Let the model explain a text in plain words.

    Arguments:
    helper -- the local model
    text -- what the person highlighted
    around -- the paragraph it stands in, so that it is read in context
    title -- the title of the paper
    told -- called with what was written so far, or None
    stopped -- tells whether the person wants to stop, or None

    Returns:
    The explanation as text.
    """
    known = "\n".join(f"{e['title']}: {e['text']}" for e in lookup(text))
    task = say(
        "prompt.explain",
        text=text[:LONGEST],
        around=around[:LONGEST],
        title=title,
        known=known or say("word.none"),
    )
    allowed = numbers_in(f"{text} {around} {title} {known}", True) | COMMON
    show = (lambda so_far: told(_plain(so_far, allowed))) if told else None
    rules = say("prompt.explain_rules")
    return _plain(helper.ask(rules, task, False, show, stopped), allowed)


def _plain(text: str, allowed: str) -> str:
    """Return what the model wrote as one paragraph without marks.

    Arguments:
    text -- its words
    allowed -- the numbers that it may use

    Returns:
    The paragraph, without the sentences that have a number of their own.
    "Usually less than 0.5" for a p-value would teach something wrong.
    """
    text = _FORMULA.sub(r"\1", text.replace("**", ""))
    kept = [
        s
        for s in _END.split(" ".join(text.split()))
        if numbers_in(s) <= allowed and not _SPELT.search(s)
    ]
    return " ".join(kept)
