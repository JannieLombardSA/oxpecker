"""VIEW-MODEL: puts the sentences of an answer together for reading."""

import re

from ..model.summary import Point, Sentence
from ..model.words import say


def runs(points):
    """Join sentences that come from the same page.

    Arguments:
    points -- a list of Point

    Returns:
    A list of (text, sentence, opens). The sentence is None if the place in
    the paper is not known. Five sentences from page 3 need one
    link to page 3, and not five.
    """
    out = []
    for p in points:
        source = p.sources[0] if p.sources else None
        last = out[-1][1] if out else None
        same = last and source and last.page == source.page
        if out and not p.opens and (same or not (source or last)):
            text, first, opens = out[-1]
            out[-1] = (f"{text} {p.text}", first, opens)
        else:
            out.append((p.text, source, p.opens))
    return out


def as_text(points):
    """Return points as plain text with page numbers.

    Arguments:
    points -- a list of Point
    """
    out = ""
    for text, source, opens in runs(points):
        page = f" ({say('summary.page', n=source.page)})" if source else ""
        out += ("\n\n" if opens else " ") + text + page
    # Stars around words mean italics, which plain text does not have.
    return re.sub(r"(\*{1,2})(\w[^*]*?)\1", r"\2", out.strip())


def pack(points):
    """Return points in a form that can be saved.

    Arguments:
    points -- a list of Point
    """
    return [
        [p.text, p.opens, [[s.page, s.text] for s in p.sources]]
        for p in points
    ]


def unpack(saved):
    """Return points that were saved before.

    Arguments:
    saved -- from pack()
    """
    return [
        Point(text, [Sentence(0, page, "", t) for page, t in sources], opens)
        for text, opens, sources in saved
    ]
