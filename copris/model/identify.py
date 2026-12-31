"""MODEL: finds out which paper a PDF is.

The first DOI in a PDF is not always the paper's own. A journal can print
the end of another article on the first page, a retraction notice can stand
in front of the paper, and a DOI can be broken over two lines. So every DOI
near the start is looked up, and a record only counts if its title stands
in the text. If that does not settle it, the title is searched for, and in
doubt the person chooses. One paper's record is never put on another paper.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import layout
from .checker import clean, doi_of
from .documents import find_dois, matches_title
from .net import NetError
from .sources import Sources

Work = dict[str, Any]

START = 9000  # letters in which the paper's own title and DOI must stand
END = 4000  # letters at the end, where some journals print the DOI
MOST = 8  # DOIs that are looked up for one PDF
ENOUGH = 15  # letters; a shorter title, such as "Lions", proves too little
TRIED = 3  # headings that are tried as the title
LONG = 35  # letters of a title that is found without a DOI
SIGNED = 300  # letters behind a title in which its author must stand
OFFERED = 5  # papers with a DOI in the PDF, if nothing else fits
SEARCHED = 8  # papers that are compared after a search by title
# "Retraction: ...", "Erratum to: ...", "Expression of concern: ..."
_NOTICE = re.compile(
    r"^\W*(?:notice of )?(?:retraction|withdrawal|erratum|corrigendum"
    r"|correction|addendum|(?:editorial )?expression of concern)\b",
    re.I,
)
# "RETRACTED ARTICLE: ", which a publisher puts in front of the title
_MARK = re.compile(
    r"^\W*(?:retracted(?: article)?|withdrawn|removed)\W+", re.I
)
# A DOI that goes on in the next line: "10.1371/journal.\npone.0294289"
_BROKEN = re.compile(r"(\b10\.\d{4,9}/\S*[.\-/_]?)\n([a-z0-9][^\s]*\d[^\s]*)")
# What a website stamps on a page
_STAMP = re.compile(
    r"\W*(?:downloaded|see discussions|this (?:article|pdf))", re.I
)
_PART = re.compile(r"\.[gts]\d{3}$")  # a figure, table or supplement
_LISTED = re.compile(r"\n\s*(?:references|literature cited)\s*\n", re.I)


@dataclass
class Found:
    """What a PDF turned out to be."""

    doi: str = ""  # empty if nothing fits for certain
    work: Work | None = None  # its record in OpenAlex
    choices: list[Work] = field(default_factory=list)  # if in doubt


def letters(text: str) -> str:
    """Return only the letters and digits of a text, in small letters.

    Arguments:
    text -- the text. "Bush-\\nclearing: a CO₂ study" and "bush clearing,
        a CO2 study" become the same.
    """
    plain = unicodedata.normalize("NFKC", text).lower()
    return "".join(c for c in plain if c.isalnum())


def is_notice(title: str) -> bool:
    """Return True if a title is of a notice, and not of a paper.

    Arguments:
    title -- for example "Retraction: Black rhino diet"
    """
    return _NOTICE.match(title) is not None


def stands_in(title: str, text: str) -> bool:
    """Return True if a title stands in a text, word for word.

    Arguments:
    title -- the registered title
    text -- the text, already reduced by letters()
    """
    bare = letters(_MARK.sub("", clean(title)))
    return len(bare) >= ENOUGH and bare in text


def candidates(text: str) -> list[str]:
    """Return the DOIs that could be the paper's own, likeliest first.

    Arguments:
    text -- the text of the PDF
    """
    # Some journals print the DOI after the references.
    start = text[:START] + "\n" + text[START:][-END:]
    joined = [
        doi for m in _BROKEN.finditer(start) for doi in find_dois(m[1] + m[2])
    ]
    found = list(dict.fromkeys(joined + find_dois(start)))
    # "10.1371/journal" is only the first half of a broken DOI, and
    # "10.1371/journal.pone.0286913.g001" is a figure in a paper.
    return [
        d
        for d in found
        if any(c.isdigit() for c in d.partition("/")[2])
        and not _PART.search(d)
    ][:MOST]


def _title_of(work: Work) -> str:
    """Return the title of a record.

    Arguments:
    work -- a record of OpenAlex
    """
    return work.get("display_name") or ""


def _records(sources: Sources, dois: list[str]) -> list[Work]:
    """Look up DOIs, and go from a notice to the paper it is about.

    Arguments:
    sources -- the online Sources
    dois -- the DOIs

    Returns:
    The records of papers. A DOI without a record is passed over.
    """
    out: dict[str, Work] = {}
    waiting = list(dois)
    seen: set[str] = set()
    while waiting:
        doi = waiting.pop(0)
        if doi in seen:
            continue
        seen.add(doi)
        try:
            work = sources.work(doi)
        except NetError:
            work = {}
        if work and not is_notice(_title_of(work)):
            out[doi] = work
            continue
        # A notice, or unknown to OpenAlex. Crossref says what it is about.
        try:
            about = sources.crossref(doi).get("update-to") or []
        except NetError:
            continue
        waiting += [u["DOI"].lower() for u in about if u.get("DOI")]
    return list(out.values())


def _headings(path: Path | str) -> list[str]:
    """Return the headings of a PDF that could be its title, best first.

    Arguments:
    path -- the PDF
    """
    try:
        blocks = layout.analyse(path)
    except (OSError, ValueError):
        return []
    found = [
        _MARK.sub("", " ".join(block.text.split()))
        for kind in ("title", "head", "sub")
        for block in blocks
        if block.kind == kind and block.page <= 2
    ]
    return [
        h
        for h in dict.fromkeys(found)
        if len(letters(h)) >= ENOUGH and not _STAMP.match(h)
    ][:TRIED]


def _is_signed(work: Work, text: str) -> bool:
    """Return True if a long title is followed by its first author.

    Arguments:
    work -- a record of OpenAlex
    text -- the text of the PDF, already reduced by letters()
    """
    title = letters(_MARK.sub("", clean(_title_of(work))))
    people = work.get("authorships") or [{}]
    name = (people[0].get("author") or {}).get("display_name") or ""
    surname = letters(name.split()[-1]) if name else ""
    if len(title) < LONG or len(surname) < 3:
        return False
    end = text.find(title) + len(title)
    return surname in text[end : end + SIGNED]


def _apart(works: list[Work]) -> list[Work]:
    """Leave out records of the same thing, such as two versions of a file.

    Arguments:
    works -- the records

    Returns:
    The first record of each thing.
    """
    out: dict[str, Work] = {}
    for work in works:
        out.setdefault(work.get("id") or doi_of(work), work)
    return list(out.values())


def identify(sources: Sources, path: Path | str, text: str) -> Found:
    """Find out which paper a PDF is.

    Arguments:
    sources -- the online Sources
    path -- the PDF
    text -- its text

    Returns:
    A Found. Without a DOI and without choices, nothing fits.
    """
    # What a paper cites stands behind its own text, also in a short letter.
    own = _LISTED.split(text[:START], maxsplit=1)[0]
    bare = letters(own)
    works = _records(sources, candidates(text))
    sure = _apart([w for w in works if stands_in(_title_of(w), bare)])
    if not sure:  # the list can be of another article on the first page
        own = text[:START]
        bare = letters(own)
        sure = _apart([w for w in works if stands_in(_title_of(w), bare)])
    if len(sure) == 1:
        return Found(doi_of(sure[0]), sure[0])
    if len(sure) > 1:
        return Found(choices=sure)
    hits: list[Work] = []
    for title in _headings(path):
        try:
            got = sources.search(title, SEARCHED)
        except NetError:
            break  # then only the DOIs can help
        hits += [w for w in got if doi_of(w) and not is_notice(_title_of(w))]
        sure = _apart([w for w in hits if stands_in(_title_of(w), bare)])
        if sure:
            break
    # Without a DOI in the PDF, a title alone proves too little: "Findings
    # and discussion" is a heading in many papers, and the title of one. The
    # first author must be named right behind it.
    if len(sure) == 1 and _is_signed(sure[0], bare):
        return Found(doi_of(sure[0]), sure[0])
    near = _apart([w for w in works if matches_title(own, _title_of(w))])
    if len(near) == 1 and not sure:
        return Found(doi_of(near[0]), near[0])
    near += [w for w in hits if matches_title(own, _title_of(w))]
    return Found(choices=_apart(sure + near) or works[:OFFERED])
