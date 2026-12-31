"""MODEL: the papers that a paper refers to.

The list is read from the text of the PDF, so it works without internet.
Looking the papers up is a separate step (see Finder). The original text
always stays with what was found, so the person can compare the two.
"""

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher

from .checker import clean, doi_of
from .net import NetError, NotFound
from .passages import REFERENCES
from .references import from_crossref
from .review import FIELDS, basic_paper

# How sure the app is that it found the right paper.
CERTAIN, LIKELY, MISSING, LATER = "certain", "likely", "missing", "later"
MOST = 400  # more parts than this is not a list of references
LONGEST = 900  # letters; a longer part is several references in one
AT_ONCE = 50  # OpenAlex takes no more DOIs in one question
SAME_TITLE = 0.92  # of the letters of a title that must agree
NEAR_TITLE = 0.75

# "[12] Smith" or "12. Smith" at the start of a line
_NUMBER = re.compile(r"^\s*(?:\[(\d{1,3})\]|(\d{1,3})\.)\s*(?=\S|$)")
# A surname with initials: "Adcock K.", "Van Wyk, B.-E.", "BARBIN, D.",
# "O'Connor TG," or a surname with a first name: "Smith, John"
_NAME = (
    r"(?:(?:van|von|de|du|der|den|la|le|el)\s+)*"
    r"[^\W\d_a-z][^\W\d_]*(?:['\u2019-][^\W\d_]+)*"
    r"(?:\s[^\W\d_a-z][^\W\d_]+)?"
)
_AUTHOR = re.compile(
    rf"^\s*{_NAME}(?:,\s*[^\W\d_a-z][^\W\d_]+[ ,.]|,?\s+(?:Jr\.?,?\s+)?"
    r"[^\W\d_a-z]{1,4}(?:[.,;:&\s-]|$))"
)
# An organisation as the author: "IUCN. 2020." or "World Bank (2012)"
_BODY = re.compile(
    r"^\s*[^\W\d_a-z][\w&,' -]{2,80}[.,]?\s\(?(?:19|20)\d\d[a-z]?[.)]"
)
# What the end of a reference looks like: a full stop, a page number, a
# year or the end of a web address
_END = re.compile(r"(?:[.)\]]|\d|https?://\S+|/\S+)\s*$")
_YEAR = re.compile(r"\b(1[89]\d\d|20\d\d)[a-z]?\b")
_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)
# A web address that goes on at the next line
_BROKEN = re.compile(r"(?:https?://\S*|\bdoi\S*|\b10\.\d{4,9}\S*|www\.\S*)$")
# What comes after the references, on a line of its own
_AFTER = re.compile(
    r"^\s*(?:appendix|appendices|supporting information|supplementary"
    r"|annex(?:ure)?|received\b.{0,60}\d{4}|author biograph)",
    re.I,
)
# Lines that belong to the page and not to the text
_FURNITURE = re.compile(r"\u00a9|^\s*(?:page\s*)?\d{1,4}\s*$|^\W*$", re.I)


@dataclass
class Cited:
    """One reference of a paper."""

    text: str  # as it is printed
    doi: str = ""  # as it is printed
    year: str = ""
    match: str = LATER  # CERTAIN, LIKELY, MISSING, or LATER if not asked
    paper: dict = field(default_factory=dict)  # what was found

    def packed(self):
        """Return it as a dictionary, to keep it."""
        return asdict(self)

    @property
    def author(self):
        """Return the surname of the first author, in small letters."""
        # Everything up to the first comma, full stop or space
        first = re.match(r"[^,.\s]+", self.text)
        return _letters(first.group()) if first else ""


def _lines(text):
    """Return the lines of the reference list, without page headers.

    Arguments:
    text -- the full text; pages are separated by form feeds
    """
    starts = list(REFERENCES.finditer(text))
    if not starts:
        return []
    # Headers and footers return on other pages with another page number.
    seen = {}
    for page in text.split("\f"):
        for line in {_bare(x) for x in page.splitlines()}:
            seen[line] = seen.get(line, 0) + 1
    out = []
    for line in text[starts[-1].end() :].replace("\f", "\n").splitlines():
        if _AFTER.match(line) and len(line.split()) < 25:
            break
        bare = _bare(line)
        if _FURNITURE.search(line) or (seen.get(bare, 0) > 2 and bare):
            continue
        out.append(line.strip())
    return out


def _bare(line):
    """Return a line without its numbers, to recognise a page header.

    Arguments:
    line -- one line of a page
    """
    return re.sub(r"\d+", "", line).strip()  # every number


def _joined(lines):
    """Return the lines of one reference as one text.

    Arguments:
    lines -- the lines, in order
    """
    text = ""
    for line in lines:
        if _BROKEN.search(text):
            text += line  # a web address was broken off here
        elif re.search(r"[a-z]-$", text) and line[:1].islower():
            text = text[:-1] + line  # a word was broken off here
        else:
            text += " " + line
    return " ".join(text.split())


def split(text):
    """Return the references that are printed in a paper.

    Arguments:
    text -- its full text

    Returns:
    A list of Cited, in the order of the paper. It is empty if the paper
    has no list that can be recognised.
    """
    lines = _lines(text)
    # A list is numbered if the numbers count up: 1, 2, 3
    numbers = [m for m in map(_NUMBER.match, lines) if m]
    counts = [int(m.group(1) or m.group(2)) for m in numbers]
    last = 0
    for n in counts:
        last += n == last + 1
    numbered = last > 2 and last > 0.6 * len(counts)
    parts, want = [], 1
    for line in lines:
        found = _NUMBER.match(line)
        if numbered:
            n = int(found.group(1) or found.group(2)) if found else 0
            new = n == want or (n == want + 1 and n > 1)
            if new:
                want = n + 1
                line = line[found.end() :]
        else:
            ended = not parts or _END.search(parts[-1][-1])
            open_ = parts and _BROKEN.search(parts[-1][-1])
            new = bool(
                (_AUTHOR.match(line) or _BODY.match(line))
                and ended
                and (not open_ or parts[-1][-1].endswith("."))
                and (not parts or _YEAR.search(" ".join(parts[-1])))
            )
        if new:
            parts.append([line])
        elif parts:
            parts[-1].append(line)
    whole = [_joined(p) for p in parts]
    whole = [w for w in whole if 25 < len(w) < LONGEST]
    if len(whole) > MOST:
        return []
    return [_read(w) for w in whole]


def _read(text):
    """Return a reference with the parts that are certain.

    Arguments:
    text -- as it is printed
    """
    doi = _DOI.search(text)
    year = _YEAR.search(text)
    return Cited(
        text,
        doi.group(1).rstrip(".,;)").lower() if doi else "",
        year.group(1) if year else "",
    )


# ---- looking them up ----
def _letters(text):
    """Return only the letters and digits of a text, to compare it.

    Arguments:
    text -- a title or a whole reference
    """
    plain = unicodedata.normalize("NFKD", text).lower()
    return "".join(c for c in plain if c.isalnum())


def _agrees(title, text):
    """Return how much of a title is in a printed reference, from 0 to 1.

    Arguments:
    title -- the title of the paper that was found
    text -- the reference as it is printed
    """
    title, text = _letters(title), _letters(text)
    if not title:
        return 0
    if title in text:
        return 1
    pairs = SequenceMatcher(None, title, text, False).get_matching_blocks()
    # Pieces of one to three letters agree by chance.
    # Only a title that is there in one piece counts as the whole title.
    return min(0.99, sum(p.size for p in pairs if p.size > 3) / len(title))


def verdict(one, paper):
    """Return whether a paper is the one that a reference is about.

    The title, the year and the first author are compared with the printed
    text. A DOI is not proof: publishers and people make mistakes in them.

    Arguments:
    one -- the Cited
    paper -- a dictionary with title, year and authors

    Returns:
    CERTAIN, LIKELY or MISSING.
    """
    same = _agrees(paper["title"], one.text)
    years = [int(y) for y in _YEAR.findall(one.text)]
    year = int(paper["year"] or 0)
    names = [
        _letters(n.split()[-1]) for n in paper["authors"][:1] if n.split()
    ]
    author = any(n and n in _letters(one.text) for n in names)
    # A very short title, such as "Ecology", is in many references.
    long_ = len(_letters(paper["title"])) > 14
    near = any(abs(y - year) <= 1 for y in years)
    if author and long_:
        if same >= SAME_TITLE and year in years:
            return CERTAIN
        # Many papers are online a year before they are printed.
        if same == 1 and near:
            return CERTAIN
    if same >= NEAR_TITLE and near or same >= SAME_TITLE and author:
        return LIKELY
    return MISSING


class Finder:
    """Looks up references in Crossref and OpenAlex."""

    def __init__(self, sources):
        """Prepare.

        Arguments:
        sources -- the Sources
        """
        self.sources = sources

    def look(self, items, doi=""):
        """Look up references.

        Arguments:
        items -- a list of Cited
        doi -- the DOI of the paper that they are in, or an empty text

        Returns:
        A generator of (its place in the list, Cited). What could not be
        asked, because the internet failed, stays LATER.
        """
        printed = {i: c.doi for i, c in enumerate(items) if c.doi}
        yield from self._by_doi(items, printed)
        open_ = [i for i, c in enumerate(items) if c.match != CERTAIN]
        given = self._from_publisher(items, open_, doi) if doi else {}
        yield from self._by_doi(items, given)
        batch = {}
        for i in open_:
            if items[i].match == CERTAIN:
                continue
            found = self._search(items[i])
            if found is None:
                continue  # no answer: it can be tried again later
            if not found:
                if items[i].match == LATER:
                    items[i].match = MISSING
                yield i, items[i]
                continue
            batch[i] = found
            if len(batch) == 5:
                yield from self._by_doi(items, batch)
                batch = {}
        yield from self._by_doi(items, batch)

    def _by_doi(self, items, wanted):
        """Fetch the records of papers, and compare them with the text.

        Arguments:
        items -- the list of Cited
        wanted -- {place in the list: DOI}

        Returns:
        A generator of (place in the list, Cited).
        """
        places = list(wanted)
        for start in range(0, len(places), AT_ONCE):
            part = places[start : start + AT_ONCE]
            dois = {wanted[i] for i in part}
            try:
                works = self.sources.by_dois(dois, FIELDS)
            except NetError:
                continue
            known = {doi_of(w): basic_paper(w) for w in works}
            for i in part:
                paper = known.get(wanted[i]) or self._other(wanted[i])
                if not paper:
                    continue
                match = verdict(items[i], paper)
                # The DOI is printed with this reference, so the person must
                # see where it leads, also if the title differs.
                if match == MISSING and wanted[i] == items[i].doi:
                    match = LIKELY
                if match != MISSING or items[i].match == LATER:
                    items[i].match = match
                    items[i].paper = paper if match != MISSING else {}
                yield i, items[i]

    def _other(self, doi):
        """Return a paper that only Crossref knows, or nothing.

        Arguments:
        doi -- its DOI
        """
        try:
            facts = from_crossref(self.sources.crossref(doi))
        except NetError:
            return {}
        if not facts.get("title"):
            return {}
        year = (facts.get("issued") or {}).get("date-parts", [[""]])[0][0]
        paper = basic_paper(
            {
                "doi": doi,
                "display_name": facts["title"],
                "publication_year": year,
                "type": "article",
            }
        )
        paper["authors"] = [
            f"{a['given']} {a['family']}".strip()
            for a in facts.get("author", [])
        ]
        paper["journal"] = facts.get("container-title", "")
        paper["sources"] = ["Crossref"]
        return paper

    def _from_publisher(self, items, open_, doi):
        """Take the DOIs that the publisher gave for the references.

        Arguments:
        items -- the list of Cited
        open_ -- the places in it that are not certain yet
        doi -- the DOI of the paper that they are in

        Returns:
        {place in the list: DOI}. Each is compared with the text later.
        """
        try:
            given = self.sources.crossref(doi).get("reference") or []
        except NetError:
            return {}
        out = {}
        for ref in given:
            name = _letters((ref.get("author") or "").split(" ")[0])
            year = str(ref.get("year") or "")[:4]
            if not (ref.get("DOI") and name and year):
                continue
            fits = [
                i
                for i in open_
                if year in items[i].text and name in _letters(items[i].text)
            ]
            if len(fits) == 1:
                out[fits[0]] = ref["DOI"].lower()
        return out

    def _search(self, one):
        """Search for a reference by its text.

        Arguments:
        one -- the Cited

        Returns:
        The DOI that fits best, an empty text if none fits, or None if
        there was no answer.
        """
        try:
            found = self.sources.by_text(one.text)
        except NotFound:
            return ""
        except NetError:
            return None
        best = {}
        for work in found:
            date = (work.get("issued") or {}).get("date-parts") or [[None]]
            paper = {
                "title": clean((work.get("title") or [""])[0]),
                "year": (date[0] or [None])[0] or 0,
                "authors": [
                    a.get("family", "") for a in work.get("author") or []
                ],
            }
            best.setdefault(verdict(one, paper), work["DOI"].lower())
        return best.get(CERTAIN) or best.get(LIKELY) or ""


def unpack(items):
    """Return a list of Cited from what was kept.

    Arguments:
    items -- dictionaries, as from packed()
    """
    return [Cited(**i) for i in items]
