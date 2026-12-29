"""MODEL: find papers on a topic and score how closely each one fits.

The percentage is a fixed sum of points anyone can recount. It measures how
well the title and summary match the words of the topic. It says nothing
about the quality of a paper.
"""

import re

from . import topic as tp
from . import websites, zenodo
from .checker import abstract_text, clean, doi_of, quick_status
from .net import NetError
from .words import count, say

# How a paper relates to the topic. The person sees the words from the
# language file: "About your topic", "Mentions your topic", "Can't tell".
DIRECT, INDIRECT, UNCLEAR = "direct", "indirect", "unclear"
_ORDER = {DIRECT: 0, UNCLEAR: 1, INDIRECT: 2}

# The parts of a record to ask OpenAlex for.
FIELDS = (
    "id,doi,display_name,publication_year,type,is_retracted,"
    "primary_location,best_oa_location,locations,open_access,authorships,"
    "abstract_inverted_index,cited_by_count,biblio,content_urls"
)
OPENALEX_PAGE = 100  # the most records OpenAlex gives in one answer

# Points with side words: subject in title, subject in summary, side words
# in title, side words in summary. Without side words: 65 and 35.
_WITH = (35, 15, 25, 25)
_WITHOUT = (65, 35, 0, 0)


def _mentions(group, text):
    """Count how often any name in a group occurs.

    Arguments:
    group -- patterns for names of the same thing
    text -- the text to search

    Returns:
    The number of mentions. "black rhinoceros (Diceros bicornis)" is one
    mention, not two.
    """
    spots = {m.start(): m.end() for p in group for m in p.finditer(text)}
    n = end = 0
    for start in sorted(spots):
        if start >= end:
            n += 1
            end = spots[start] + 4  # room for " (" between two names
    return n


def score(title, abstract, subjects, aspects):
    """Score one paper against the words of the topic.

    Arguments:
    title -- the paper's title
    abstract -- its summary, or an empty text
    subjects -- groups of names; the paper must be about every group
    aspects -- words for the side that matters; any of them will do

    Returns:
    (percent, group, reasons): 0 to 100, one of DIRECT, INDIRECT and
    UNCLEAR, and the lines that show how the points were given.
    """
    names = [[tp.pattern(n) for n in g] for g in subjects]
    k = len(names)
    in_title = [_mentions(g, title) > 0 for g in names]
    in_text = [_mentions(g, abstract) for g in names]
    named = sum(t or a > 0 for t, a in zip(in_title, in_text)) / k
    if named == 0:
        key = "both" if abstract else "title"
        return (
            5,
            UNCLEAR if not abstract else INDIRECT,
            [say(f"score.inside_{key}")],
        )
    side_title = [a for a in aspects if tp.pattern(a).search(title)]
    side_text = [a for a in aspects if tp.pattern(a).search(abstract)]
    top = _WITH if aspects else _WITHOUT
    each = 5 if aspects else 7  # points for each mention in the summary
    text_points = sum(min(top[1], each * n) for n in in_text) / k
    points = [
        ("title", top[0] * sum(in_title) / k, top[0], ""),
        ("summary", text_points, top[1], str(sum(in_text))),
        (
            "side_title",
            top[2] * named * bool(side_title),
            top[2],
            ", ".join(side_title),
        ),
        (
            "side_summary",
            min(top[3], 5 * len(side_text)) * named,
            top[3],
            ", ".join(side_text),
        ),
    ]
    # Leave out what could not be scored: no summary, or no side words.
    points = [
        p for p in points if p[2] and (abstract or "summary" not in p[0])
    ]
    reasons = [
        say(f"score.{n}", got=f"{got:.0f}", top=of, what=what or "\u2013")
        for n, got, of, what in points
    ]
    if not abstract:
        reasons.append(say("score.title_only"))
    total = sum(p[1] for p in points) / sum(p[2] for p in points)
    side_ok = bool(side_title or side_text) or not aspects
    clear = all(t or a >= 3 for t, a in zip(in_title, in_text)) and side_ok
    group = DIRECT if clear else INDIRECT if abstract else UNCLEAR
    return round(100 * total), group, reasons


def _depth(text, subjects, aspects):
    """Order papers with the same percentage.

    Arguments:
    text -- title and summary together
    subjects -- groups of names
    aspects -- side words

    Returns:
    A number: how often the subject is named, plus two for each side word.
    """
    named = sum(len(tp.pattern(n).findall(text)) for g in subjects for n in g)
    return named + 2 * sum(bool(tp.pattern(a).search(text)) for a in aspects)


def basic_paper(work):
    """Keep the parts of an OpenAlex work that the app uses.

    Arguments:
    work -- an OpenAlex work, or a Zenodo record in the same shape

    Returns:
    A dictionary that describes the paper. This is the form in which papers
    travel through the whole app.
    """
    main = work.get("primary_location") or {}
    places = [work.get("best_oa_location") or {}]
    places += [p for p in work.get("locations") or [] if p.get("is_oa")]
    biblio = work.get("biblio") or {}
    own = work.get("own_upload")
    return {
        "id": work.get("id", ""),
        "doi": doi_of(work),
        "title": clean(work.get("display_name")) or say("word.untitled"),
        "abstract": clean(abstract_text(work)),
        "authors": [
            a["author"]["display_name"]
            for a in work.get("authorships") or []
            if (a.get("author") or {}).get("display_name")
        ],
        "year": work.get("publication_year") or "",
        "type": work.get("type") or "",
        "journal": clean((main.get("source") or {}).get("display_name")),
        "status": "own_upload" if own else quick_status(work),
        "cited": work.get("cited_by_count") or 0,
        "volume": biblio.get("volume") or "",
        "issue": biblio.get("issue") or "",
        "first": biblio.get("first_page") or "",
        "last": biblio.get("last_page") or "",
        "free": bool((work.get("open_access") or {}).get("is_oa")),
        # dict.fromkeys removes doubles and keeps the order
        "pdfs": list(
            dict.fromkeys(p["pdf_url"] for p in places if p.get("pdf_url"))
        ),
        "page": main.get("landing_page_url") or "",
        "copy": (work.get("content_urls") or {}).get("pdf") or "",
        "sources": [
            (
                "Zenodo"
                if str(work.get("id")).startswith("zenodo:")
                else "OpenAlex"
            )
        ],
    }


def accepted(work):
    """Tell whether a search result is an article in a journal or a thesis.

    Arguments:
    work -- an OpenAlex work, or a Zenodo record in the same shape

    Returns:
    True for an article or review in a journal or in the papers of a
    conference, and for a thesis. False for all else: preprints, reports,
    data, web pages, journals suspected to be a copy, and records without a
    DOI that lead to a website nobody knows.
    """
    place = work.get("primary_location") or {}
    source = place.get("source") or {}
    if not doi_of(work) and not websites.known(
        place.get("landing_page_url") or ""
    ):
        return False
    kind = work.get("type")
    if kind == "dissertation":
        return True
    return (
        kind in ("article", "review", "conference-paper")
        and source.get("type") in ("journal", "conference", "book series")
        and not source.get("is_suspected_hijacked")
        and not work.get("own_upload")
    )


def paper_key(paper):
    """Return the name under which a paper is stored.

    Arguments:
    paper -- a paper dictionary

    Returns:
    Its DOI, or "title:" and the title if it has none.
    """
    return paper["doi"] or "title:" + paper["title"].lower()


def scored(work, subjects, aspects):
    """Return a paper with its score.

    Arguments:
    work -- an OpenAlex work
    subjects -- groups of names
    aspects -- side words

    Returns:
    A paper dictionary with percent, group, reasons and depth added.
    """
    paper = basic_paper(work)
    title, abstract = paper["title"], paper["abstract"]
    percent, group, reasons = score(title, abstract, subjects, aspects)
    paper.update(percent=percent, group=group, reasons=reasons)
    paper["depth"] = _depth(f"{title} {abstract}", subjects, aspects)
    return paper


class Pile:
    """Papers from several searches, with doubles merged."""

    def __init__(self):
        """Start with nothing."""
        self.papers = {}  # paper id -> paper
        self.index = {}  # DOI, or title and year -> paper id
        self.doubles = 0

    def add(self, paper):
        """Add a paper, or merge it with one that is already there.

        Arguments:
        paper -- a paper dictionary

        Returns:
        True if it is new.
        """
        # "The Lion!" and "the lion" are the same title
        title = re.sub(r"\W+", "", paper["title"].lower())
        names = [(title, str(paper["year"]))]
        if paper["doi"]:
            names.insert(0, ("doi", paper["doi"]))
        key = next((self.index[n] for n in names if n in self.index), None)
        if key is None:
            self.papers[paper["id"]] = paper
            self.index.update(dict.fromkeys(names, paper["id"]))
            return True
        self.doubles += 1
        self.papers[key] = merge(self.papers[key], paper)
        for n in names:
            self.index.setdefault(n, key)
        return False


def merge(first, second):
    """Join two records of the same paper.

    Arguments:
    first -- the paper that was there; its details win
    second -- the same paper from another search

    Returns:
    The first paper with what it lacked, and every free copy of both.
    """
    out = dict(first)
    if not out["abstract"] and second["abstract"]:
        for k in ("abstract", "percent", "group", "reasons", "depth"):
            if k in second:
                out[k] = second[k]
    for k in ("pdfs", "sources"):
        out[k] = list(dict.fromkeys(first[k] + second[k]))
    for k in ("doi", "copy", "page", "journal", "authors"):
        out[k] = first[k] or second[k]
    out["free"] = first["free"] or second["free"]
    out["inside"] = first.get("inside") or second.get("inside")
    return out


def as_phrase(subjects):
    """Find out whether plain words in a row could be one term.

    Arguments:
    subjects -- groups of names, e.g. [["plant"], ["number"], ["scale"]]

    Returns:
    (term, subjects): the term, e.g. "plant number scale", and the groups
    with it joined. An empty term if there are no such words.
    """
    out, run, best = [], [], ""
    for g in list(subjects) + [None]:  # None closes the last run
        if g and len(g) == 1 and " " not in g[0]:
            run.append(g[0])
            continue
        if run:
            out.append([" ".join(run)])
            if len(run) > 1:
                best = max(best, " ".join(run), key=len)
        run = []
        if g:
            out.append(g)
    return (best, out) if best else ("", list(subjects))


def ordered(papers, phrase=""):
    """Put the best matches first.

    Arguments:
    papers -- paper dictionaries with a score
    phrase -- a term that the topic may be, from as_phrase()

    Returns:
    New dictionaries, best first. If at least two papers use the term, it is
    a real one, and papers with only its loose words count half.
    """
    papers = [dict(p) for p in papers]
    has = set()
    if phrase:
        term = tp.pattern(phrase)
        has = {
            p["id"]
            for p in papers
            if term.search(f"{p['title']} | {p['abstract']}")
        }
    if len(has) >= 2:
        for p in papers:
            if p["id"] not in has:
                _demote(p, phrase)
    return sorted(
        papers,
        key=lambda p: (
            -p["percent"],
            _ORDER[p["group"]],
            -p["depth"],
            -p["cited"],
        ),
    )


def _demote(paper, phrase):
    """Lower a paper that has only the loose words of a term.

    Arguments:
    paper -- the paper dictionary to change
    phrase -- the term
    """
    paper["percent"] //= 2
    paper["reasons"] = paper["reasons"] + [say("score.loose", term=phrase)]
    paper["group"] = INDIRECT if paper["abstract"] else UNCLEAR
    if paper.get("inside"):
        # The exact term is in its full text, which beats loose words.
        paper["percent"] = max(45, paper["percent"])
        paper["group"] = INDIRECT
        paper["reasons"].append(say("score.inside_term", term=phrase))


class Search:
    """One search on a topic, in OpenAlex and in Zenodo."""

    def __init__(self, sources, subjects, aspects, year_from=None):
        """Prepare a search.

        Arguments:
        sources -- the online Sources
        subjects -- groups of names; at least one
        aspects -- side words, may be empty
        year_from -- the earliest year, or None
        """
        if not subjects:
            raise ValueError(say("find.need_words"))
        self.sources, self.year_from = sources, year_from
        self.subjects, self.aspects = subjects, aspects
        self.pile = Pile()
        self.phrase, self.joined = as_phrase(subjects)
        self.totals = {}  # where -> how many papers it says it has
        self.missed = []  # sources that gave no answer
        self.done = set()  # searches with no more answers
        self.left_out = set()  # results that are not articles or theses

    def quick_plan(self, pages):
        """Return the questions for a search that wants the best matches.

        Arguments:
        pages -- how many answers of 100 papers to ask for each question

        Returns:
        A list of (where, query, page), closest matches first.
        """
        both = tp.query(self.subjects, self.aspects)
        numbers = range(1, pages + 1)
        plan = []
        if self.phrase:
            exact = tp.query(self.joined)
            plan += [("title", exact, 1), ("inside", exact, 1)]
        plan += [("title", both, n) for n in numbers]
        plan += [("zenodo", both, n) for n in range(1, min(4, pages + 1) + 1)]
        if self.aspects:
            wide = tp.query(self.subjects)
            plan += [("title", wide, n) for n in numbers]
        return plan + [("all", both, n) for n in numbers]

    def full_plan(self, limit):
        """Return the questions for a search that wants every match.

        Arguments:
        limit -- stop asking after this many papers

        Returns:
        A list of (where, query, page) over titles and summaries only, so
        the search can be described and repeated exactly.
        """
        both = tp.query(self.subjects, self.aspects)
        pages = range(1, limit // OPENALEX_PAGE + 1)
        plan = [("title", both, n) for n in pages]
        small = range(1, limit // zenodo.PAGE + 1)
        return plan + [("zenodo", both, n) for n in small]

    def ask(self, where, query, page):
        """Ask one question and add the answers.

        Arguments:
        where -- "title", "all", "inside" or "zenodo"
        query -- the search words with AND and OR
        page -- which part of the answer to get, from 1
        """
        if (where, query) in self.done:
            return
        try:
            works, total, full = self._fetch(where, query, page)
        except NetError as e:
            name = "Zenodo" if where == "zenodo" else "OpenAlex"
            self.missed.append(f"{name}: {e}")
            self.done.add((where, query))
            return
        self.totals[where] = total
        if not full:
            self.done.add((where, query))
        for work in works:
            if not accepted(work):
                self.left_out.add(work.get("id"))
                continue
            paper = scored(work, self.subjects, self.aspects)
            paper["inside"] = where == "inside"
            self.pile.add(paper)

    def _fetch(self, where, query, page):
        """Get one answer.

        Arguments:
        where, query, page -- as in ask()

        Returns:
        (works, total, full): the records, how many there are in all, and
        whether there may be more.
        """
        if where == "zenodo":
            args = (self.sources, query, page, self.year_from)
            got, total = zenodo.search(*args)
            works = [w for w in map(zenodo.to_work, got) if w]
            return works, total, len(got) == zenodo.PAGE
        place = "title" if where == "title" else "all"
        answer = self.sources.topic_search(
            query, place, self.year_from, page, FIELDS
        )
        works = answer["results"]
        full = len(works) >= OPENALEX_PAGE
        return works, answer["meta"]["count"], full

    def results(self):
        """Return the papers found so far, best first."""
        return ordered(self.pile.papers.values(), self.phrase)

    def note(self):
        """Return a sentence that says how complete the search was."""
        n = len(self.pile.papers)
        text = count("find.looked_at", n)
        most = max((self.totals.get(k, 0) for k in ("title", "all")))
        if most > n:
            shown = f"{most:,}".replace(",", " ")
            text += " " + say("find.more_exist", n=shown)
        if self.left_out:
            text += " " + count("find.left_out", len(self.left_out))
        if self.missed:
            why = "; ".join(dict.fromkeys(self.missed))
            text += " " + say("find.incomplete", why=why)
        return text

    def check_reached(self):
        """Raise NetError if no source answered at all."""
        if not self.pile.papers and self.missed:
            raise NetError(
                say("find.none_reached", why="\n".join(self.missed))
            )


# Kinds of publication in OpenAlex and in the RIS format
_RIS = {
    "article": "JOUR",
    "review": "JOUR",
    "preprint": "UNPB",
    "thesis": "THES",
    "report": "RPRT",
}
# "Brian W. van Wilgen": these belong to the surname
_PARTICLES = set("van von de der den du la le di da ter ten".split())


def surname_first(name):
    """Write a name the way a reference list needs it.

    Arguments:
    name -- for example "Brian W. van Wilgen"

    Returns:
    For example "van Wilgen, Brian W.".
    """
    parts = name.split()
    if "," in name or len(parts) < 2:
        return name
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in _PARTICLES:
        i -= 1
    return f"{' '.join(parts[i:])}, {' '.join(parts[:i])}"


def ris(papers):
    """Write references for Zotero, LibreOffice or Word.

    Arguments:
    papers -- paper dictionaries

    Returns:
    The text of a .ris file.
    """
    lines = []
    for p in papers:
        doi = p["doi"]
        rows = [("TY", _RIS.get(p["type"], "GEN"))]
        rows += [("AU", surname_first(a)) for a in p["authors"]]
        rows += [
            ("TI", p["title"]),
            ("JO", p["journal"]),
            ("PY", p["year"]),
            ("VL", p["volume"]),
            ("IS", p["issue"]),
            ("SP", p["first"]),
            ("EP", p["last"]),
            ("DO", doi),
            ("UR", f"https://doi.org/{doi}" if doi else p["page"]),
            ("AB", p["abstract"]),
        ]
        if p["status"] == "retracted":
            rows.append(("N1", say("status.retracted")))
        lines += [f"{k}  - {' '.join(str(v).split())}" for k, v in rows if v]
        lines += ["ER  - ", ""]
    return "\r\n".join(lines)
