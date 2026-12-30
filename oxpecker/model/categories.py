"""MODEL: puts the papers of the library in groups.

The app proposes a subject for each paper from the words in its title and
summary. A category that the person gave always wins.
"""

import re
from collections import defaultdict

from . import topic as tp
from .words import raw

WAYS = ("subject", "author", "year", "journal", "project", "read")
OTHER = ""  # the group for what fits nowhere, always the last
FEWEST = 2  # a subject needs this many papers to become a group
_PATTERNS = {
    name: [tp.pattern(n) for n in [name, *also]]
    for name, also in tp.SAME.items()
}
# A word of five letters or more
_WORD = re.compile(r"[^\W\d_]{5,}(?:-[^\W\d_]+)*")


def _known(paper):
    """Return the animals, plants and other subjects that the app knows.

    Arguments:
    paper -- the paper dictionary

    Returns:
    A dictionary: name -> how sure it is that the paper is about it. A name
    in the title counts most.
    """
    out = {}
    for name, patterns in _PATTERNS.items():
        if any(p.search(paper["title"]) for p in patterns):
            out[name] = 3
        elif sum(len(p.findall(paper["abstract"])) for p in patterns) > 1:
            out[name] = 1
    # "black rhino" says more than "rhino", which is in it too.
    return {
        n: v
        for n, v in out.items()
        if not any(n != m and n in m.split() for m in out)
    }


def _words(paper):
    """Return the telling words in the title of a paper.

    Arguments:
    paper -- the paper dictionary
    """
    dull = set(raw("library.dull_words"))
    words = {w.lower() for w in _WORD.findall(paper["title"])}
    return {w for w in words if w not in dull and w not in tp.ASPECTS}


def subjects(papers):
    """Propose a subject for each paper.

    Arguments:
    papers -- key -> paper dictionary

    Returns:
    key -> name of the subject, or OTHER. The subject that most papers share
    is chosen first, so that there are few groups and not hundreds.
    """
    out, left = {}, dict(papers)
    known = {k: _known(p) for k, p in papers.items()}
    plain = {k: dict.fromkeys(_words(p), 1) for k, p in papers.items()}
    # First what the app knows, such as "elephant". Then other words.
    for terms in (known, plain):
        while left:
            votes, members = defaultdict(int), defaultdict(list)
            for key in left:
                for name, points in terms[key].items():
                    votes[name] += points
                    members[name].append(key)
            fit = [n for n in votes if len(members[n]) >= FEWEST]
            if not fit:
                break
            best = min(fit, key=lambda n: (-votes[n], n))
            for key in members[best]:
                out[key] = best[:1].upper() + best[1:]
                del left[key]
    # One paper on an animal is no group, but its name still helps.
    return {k: out.get(k, OTHER) for k in papers}


def group(entries, way, own, in_projects):
    """Divide the library.

    Arguments:
    entries -- Entry objects
    way -- one of WAYS
    own -- key -> category that the person gave
    in_projects -- key -> names of the projects it is in

    Returns:
    A list of (name, entries), in the order to show them. A paper in two
    projects is in both groups.
    """
    names = {}
    if way == "subject":
        free = {e.key: e.paper for e in entries if e.key not in own}
        names = {**subjects(free), **own}
    out = defaultdict(list)
    for e in entries:
        p = e.paper
        if way == "subject":
            mine = [names[e.key]]
        elif way == "author":
            # "Willem F. de Boer" -> "Boer", which is how lists are sorted
            first = (p["authors"] or [OTHER])[0].split()
            mine = [
                (
                    f"{first[-1]}, {' '.join(first[:-1])}".strip(", ")
                    if first
                    else OTHER
                )
            ]
        elif way == "year":
            mine = [str(p["year"] or OTHER)]
        elif way == "journal":
            mine = [p["journal"] or OTHER]
        elif way == "project":
            mine = in_projects.get(e.key) or [OTHER]
        else:
            mine = ["pdf" if e.pdf else "no_pdf"]
        for name in mine:
            out[name].append(e)
    if way == "read":
        return [(n, out[n]) for n in ("pdf", "no_pdf") if out[n]]
    order = sorted((n for n in out if n), key=str.lower, reverse=way == "year")
    if out[OTHER]:
        order.append(OTHER)
    return [(n, out[n]) for n in order]
