"""MODEL: explains a piece of text that the person does not understand.

First comes the glossary that belongs to the app (lang/glossary.en-GB.json).
It was written for this and always gives the same answer. For anything else,
or for how it was used in this paper, the language model can help. What the
model says here is general knowledge that can't be checked against the
paper, and the app says so.
"""

import json
import re

from .words import LANGUAGE, load, say

LONGEST = 1500  # characters of highlighted text that are explained
MOST = 4  # glossary entries shown for one piece of text


def _pattern(name):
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


def lookup(text):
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


# The answer the model must give
_SHAPE = {
    "type": "object",
    "properties": {"explanation": {"type": "string"}},
    "required": ["explanation"],
}


def ask(helper, text, around, title):
    """Let the model explain a text in plain words.

    Arguments:
    helper -- the local model
    text -- what the person highlighted
    around -- the paragraph it stands in, so that it is read in context
    title -- the title of the paper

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
    answer = helper.ask(say("prompt.explain_rules"), task, _SHAPE)
    try:
        return " ".join(json.loads(answer)["explanation"].split())
    except (ValueError, KeyError, TypeError):
        return ""  # not in the asked form; the panel says it did not work
