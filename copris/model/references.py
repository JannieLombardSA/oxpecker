"""MODEL: the facts that a reference needs, and which ones are missing.

The formatting itself is not done here. It follows style files of the
Citation Style Language (https://citationstyles.org), the same ones that
Zotero uses, through viewmodel/citations.py.
"""

import re
from dataclasses import dataclass
from html import unescape

from .system import styles_folder
from .words import say

FOLDER = styles_folder()
STYLES, LOCALES = FOLDER / "styles", FOLDER / "locales"
# Offered first. The others are found by searching.
COMMON = (
    "harvard-cite-them-right",
    "apa",
    "elsevier-vancouver",
    "chicago-author-date",
    "ieee",
    "harvard-stellenbosch-university",
    "harvard-north-west-university",
    "harvard-university-of-cape-town",
    "durban-university-of-technology-harvard",
    "african-journal-of-marine-science",
)
START = COMMON[0]
# Names such as "van der Waal": these words belong to the surname.
_BEFORE = {
    "van", "von", "de", "der", "den", "du", "la", "le", "ter", "ten", "di",
    "da", "dos", "del", "el", "al", "bin", "janse",
}  # fmt: skip
_KINDS = {
    "dissertation": "thesis",
    "conference-paper": "paper-conference",
    "book": "book",
    "book-chapter": "chapter",
    "report": "report",
    "guideline": "report",
    "webpage": "webpage",
}
# What Crossref calls things, and what a style calls them
_CROSSREF_KINDS = {
    "journal-article": "article-journal",
    "proceedings-article": "paper-conference",
    "book-chapter": "chapter",
    "dissertation": "thesis",
    "monograph": "book",
}
# The fields a person can fill in, for each kind of source
FIELDS = {
    "article-journal": (
        "title", "container-title", "volume", "issue", "page", "DOI",
    ),
    "thesis": ("title", "genre", "publisher", "publisher-place", "URL"),
    "book": ("title", "edition", "publisher", "publisher-place", "ISBN"),
    "chapter": (
        "title", "container-title", "page", "publisher", "publisher-place",
    ),
    "paper-conference": (
        "title", "container-title", "page", "publisher", "DOI",
    ),
    "report": ("title", "genre", "number", "publisher", "URL"),
    "webpage": ("title", "container-title", "URL"),
}  # fmt: skip
# Without these a reference is not complete
_NEEDED = {
    "article-journal": ("container-title", "volume", "page"),
    "thesis": ("genre", "publisher"),
    "book": ("publisher",),
    "chapter": ("container-title", "page", "publisher"),
    "paper-conference": ("container-title",),
    "report": ("publisher",),
    "webpage": ("URL",),
}


@dataclass
class Style:
    """One way of writing references."""

    name: str  # of the file, without ".csl"
    title: str


def split_name(name):
    """Split an author's name.

    Arguments:
    name -- "Cornelis van der Waal", or "Smit, G.N."

    Returns:
    A dictionary with "family" and "given".
    """
    name = " ".join(name.split())
    if "," in name:
        family, _, given = name.partition(",")
        return {"family": family.strip(), "given": given.strip()}
    parts = name.split()
    if len(parts) == 1:
        return {"family": name, "given": ""}
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in _BEFORE:
        i -= 1
    return {"family": " ".join(parts[i:]), "given": " ".join(parts[:i])}


def from_paper(paper):
    """Make the facts for a reference from a paper of the app.

    Arguments:
    paper -- the paper dictionary

    Returns:
    A dictionary in the shape of CSL-JSON.
    """
    kind = _KINDS.get(paper.get("type"), "article-journal")
    pages = "-".join(x for x in (paper.get("first"), paper.get("last")) if x)
    item = {
        "type": kind,
        "title": paper["title"],
        "author": [split_name(n) for n in paper["authors"]],
        "container-title": paper.get("journal", ""),
        "volume": (paper.get("volume") or "").lstrip("0"),
        "issue": (paper.get("issue") or "").lstrip("0"),
        "page": pages,
        "DOI": paper.get("doi", ""),
    }
    if paper.get("year"):
        item["issued"] = {"date-parts": [[int(paper["year"])]]}
    if kind == "thesis":
        item["publisher"] = item.pop("container-title")
        item["URL"] = "" if item["DOI"] else paper.get("page", "")
    return {k: v for k, v in item.items() if v}


def from_crossref(record):
    """Make the facts for a reference from a Crossref record.

    Arguments:
    record -- the "message" of the answer

    Returns:
    A dictionary in the shape of CSL-JSON. The publisher sent these facts
    itself, so names and pages are more exact than elsewhere.
    """

    def first(name):
        """Return the first text of a list, or an empty text.

        Arguments:
        name -- the field
        """
        texts = record.get(name) or [""]
        return " ".join(unescape(texts[0] or "").split())

    title, more = first("title"), first("subtitle")
    if more and more.lower() not in title.lower():
        title = f"{title}: {more}"
    # "issued" is the first date; "published-print" is that of the volume.
    date = record.get("published-print") or record.get("issued") or {}
    item = {
        "type": _CROSSREF_KINDS.get(record.get("type"), "article-journal"),
        "title": title,
        "author": [
            {"family": a["family"], "given": a.get("given", "")}
            for a in record.get("author") or []
            if a.get("family")
        ],
        "container-title": first("container-title"),
        # Some publishers register volume 9 as "09".
        "volume": (record.get("volume") or "").lstrip("0"),
        "issue": (record.get("issue") or "").lstrip("0"),
        "page": record.get("page", ""),
        "DOI": (record.get("DOI") or "").lower(),
        "publisher": record.get("publisher", ""),
    }
    parts = (date.get("date-parts") or [[None]])[0]
    if parts and parts[0]:
        item["issued"] = {"date-parts": [parts[:1]]}
    return {k: v for k, v in item.items() if v}


def better(item, other):
    """Fill the gaps of one set of facts from another.

    Arguments:
    item -- the facts to trust
    other -- the facts to use where the first has none

    Returns:
    A new dictionary.
    """
    return {**other, **{k: v for k, v in item.items() if v}}


def year_of(item):
    """Return the year of a source as text, or an empty text.

    Arguments:
    item -- its CSL-JSON
    """
    parts = (item.get("issued") or {}).get("date-parts") or [[""]]
    return str(parts[0][0]) if parts[0] else ""


def problems(item):
    """Say what is missing or looks odd in a reference.

    Arguments:
    item -- its CSL-JSON

    Returns:
    A list of sentences for the person. Empty if all looks well.
    """
    out = []
    if not item.get("author"):
        out.append(say("refs.no_author"))
    if not year_of(item):
        out.append(say("refs.no_year"))
    missing = [
        say(f"refs.field.{name}")
        for name in _NEEDED.get(item["type"], ())
        if not item.get(name)
    ]
    if missing:
        out.append(say("refs.missing", names=", ".join(missing).lower()))
    title = item.get("title", "")
    if title.isupper() and len(title) > 12:
        out.append(say("refs.capitals"))
    if any(len(a["family"]) < 2 for a in item.get("author", [])):
        out.append(say("refs.odd_name"))
    if any(not a.get("given") for a in item.get("author", [])):
        out.append(say("refs.no_given"))
    return out


def styles(words=""):
    """Find styles.

    Arguments:
    words -- what the person typed, or an empty text for the common ones

    Returns:
    A list of Style.
    """
    if not words.strip():
        found = [STYLES / f"{n}.csl" for n in COMMON]
    else:
        wanted = words.lower().split()
        found = [
            f
            for f in sorted(STYLES.glob("*.csl"))
            if all(w in f.stem.replace("-", " ") for w in wanted)
        ][:40]
    return [Style(f.stem, title_of(f)) for f in found if f.exists()]


def offered(words, now):
    """Return the styles to choose from.

    Arguments:
    words -- what was typed; without words the usual ones are given
    now -- the name of the style in use

    Returns:
    A list of Style. The style in use is always among the usual ones.
    """
    found = styles(words)
    if not words.strip() and now not in [s.name for s in found]:
        found.insert(0, Style(now, title_of(STYLES / f"{now}.csl")))
    return found


def title_of(file):
    """Return the full name of a style.

    Arguments:
    file -- its .csl file
    """
    try:
        start = file.read_text("utf-8")[:3000]
    except OSError:
        return file.stem
    # <title>American Psychological Association 7th edition</title>
    m = re.search(r"<title[^>]*>(.*?)</title>", start, re.S)
    return unescape(m[1]).strip() if m else file.stem


def style_text(name):
    """Return the content of a style file.

    Arguments:
    name -- the name of the style

    Returns:
    Its XML. The first common style if this one is not there.
    """
    file = STYLES / f"{name}.csl"
    if not file.exists():
        file = STYLES / f"{START}.csl"
    return file.read_text("utf-8")


def installed():
    """Return True if the style files are on this computer."""
    return (STYLES / f"{START}.csl").exists()


def tidy(html):
    """Make one reference fit on one line of HTML.

    Arguments:
    html -- from Citations.write(), with blocks for the number and the text

    Returns:
    Only bold, italics and raised letters are left.
    """
    html = html.replace("</div><div", "</div> <div")
    # <div class="csl-entry"> and </div>
    html = re.sub(r"</?div[^>]*>", "", html)
    return " ".join(html.split())
