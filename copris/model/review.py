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
AUTHOR_PAGES = 5  # of 100 papers; hardly anybody has written more
MOST_PEOPLE = 50  # OpenAlex takes no more in one question
AUTHOR = 40  # points for the right author, if one was asked for
NEAR = 5  # other words that may stand between the words of a topic
TELLING = 25  # letters; two papers seldom have the same longer title
ENOUGH = 5  # with this many good matches, loose words are left out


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
    if not subjects:
        return 0, INDIRECT, []  # only an author was asked for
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


def by_hand(facts, place):
    """Make a paper from what a person typed in.

    Arguments:
    facts -- title, authors (a list), year, publisher, type and link
    place -- where the person found it

    Returns:
    A paper dictionary, as from basic_paper().
    """
    paper = basic_paper({"display_name": " ".join(facts["title"].split())})
    # "https://doi.org/10.1234/ab" -> "10.1234/ab"
    doi = re.search(r"10\.\d{4,9}/\S+", facts["link"])
    # "June 2019" -> 2019
    year = re.search(r"\b(1[89]|20)\d\d\b", facts["year"])
    paper |= {
        "doi": doi.group(0).lower().rstrip(".") if doi else "",
        "authors": [
            " ".join(a.split()) for a in facts["authors"] if a.strip()
        ],
        "year": int(year.group(0)) if year else "",
        "journal": facts["publisher"].strip(),
        "type": facts["type"],
        "page": facts["link"].strip(),
        "sources": [place],
    }
    return {**paper, "id": paper_key(paper)}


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


def _all_names(work):
    """Return the authors of a record, also as the journal printed them.

    Arguments:
    work -- an OpenAlex work

    Returns:
    A list of names. OpenAlex can link a name to the wrong person.
    """
    out = []
    for a in work.get("authorships") or []:
        out.append(a.get("raw_author_name") or "")
        out.append((a.get("author") or {}).get("display_name") or "")
    return [name for name in out if name]


def paper_key(paper):
    """Return the name under which a paper is stored.

    Arguments:
    paper -- a paper dictionary

    Returns:
    Its DOI, or "title:" and the title if it has none.
    """
    return paper["doi"] or "title:" + paper["title"].lower()


def _together(subjects, title, abstract):
    """Return True if all subjects stand close together somewhere.

    Arguments:
    subjects -- groups of names
    title, abstract -- the texts of a paper

    "Number of herbivores and plant volatiles at landscape scale" is not
    about a plant number scale. "Control of bush encroachment" is about bush
    encroachment control.
    """
    names = [[tp.pattern(n) for n in g] for g in subjects]
    room = NEAR + len(names)  # words
    # A sentence ends with a full stop and a space.
    for part in [title, *re.split(r"[.!?]\s", abstract)]:
        spots = [
            (part.count(" ", 0, m.start()), i)  # which word, which subject
            for i, g in enumerate(names)
            for p in g
            for m in p.finditer(part)
        ]
        for start, _ in spots:
            near = {i for at, i in spots if start <= at < start + room}
            if len(near) == len(names):
                return True
    return not names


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
    paper["together"] = _together(subjects, title, abstract)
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
        # Every volume has an "Editorial". Such a title says nothing, so then
        # the DOI decides, and the first author always counts.
        first = paper["authors"][0].split() if paper["authors"] else [""]
        only = paper["doi"] if len(title) < TELLING else ""
        names = [(title, str(paper["year"]), first[-1].lower(), only)]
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
        for k in (
            "abstract",
            "percent",
            "group",
            "reasons",
            "depth",
            "together",
        ):
            if k in second:
                out[k] = second[k]
    for k in ("pdfs", "sources"):
        out[k] = list(dict.fromkeys(first[k] + second[k]))
    for k in ("doi", "copy", "page", "journal", "authors"):
        out[k] = first[k] or second[k]
    out["free"] = first["free"] or second["free"]
    out["inside"] = first.get("inside") or second.get("inside")
    out["by"] = first.get("by") or second.get("by")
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


def ordered(papers, phrase="", by=None):
    """Put the best matches first.

    Arguments:
    papers -- paper dictionaries with a score
    phrase -- a term that the topic may be, from as_phrase()
    by -- the Author that was asked for, or None

    Returns:
    New dictionaries, best first. If at least two papers use the term, or
    the author does, it is a real one. Then papers with only its loose words
    count half. With an author, the others only stay if they are on the
    topic too.
    """
    papers = [dict(p) for p in papers]
    has = set()
    if phrase:
        term = tp.pattern(phrase)
        for p in papers:
            if term.search(p["title"]):
                has.add(p["id"])
                p["percent"] = max(95, p["percent"])
            elif term.search(p["abstract"]):
                has.add(p["id"])
    if by and any(p.get("by") for p in papers):
        papers = _by_author(papers, phrase, has, by)
    elif len(has) >= 2:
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


def _by_author(papers, phrase, has, by):
    """Score papers when an author was asked for.

    Arguments:
    papers -- paper dictionaries, which are changed
    phrase -- the term that the topic may be, or an empty text
    has -- the ids of the papers that use it
    by -- the Author

    Returns:
    The papers that stay. The author counts 40 points and the topic 60.
    """
    kept = []
    for p in papers:
        term = p["id"] in has
        if p.get("by"):
            whole = term or p.get("together") or p["group"] == DIRECT
            topic = 100 if whole else p["percent"]
            p["percent"] = AUTHOR + round((100 - AUTHOR) * topic / 100)
            if whole:
                p["group"] = DIRECT
            first = say("score.author", name=str(by), top=AUTHOR)
            if not p["reasons"]:  # no topic, so the newest come first
                p["depth"] = int(p["year"] or 0)
        elif term or (phrase and p.get("inside")):
            p["percent"] = round((100 - AUTHOR) * p["percent"] / 100)
            first = say("score.other_author", name=str(by))
        elif not phrase and p["group"] == DIRECT:
            p["percent"] = round((100 - AUTHOR) * p["percent"] / 100)
            first = say("score.other_author", name=str(by))
        else:
            continue
        p["reasons"] = [first] + p["reasons"]
        kept.append(p)
    return kept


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

    def __init__(self, sources, subjects, aspects, year_from=None, by=None):
        """Prepare a search.

        Arguments:
        sources -- the online Sources
        subjects -- groups of names; at least one
        aspects -- side words, may be empty
        year_from -- the earliest year, or None
        by -- the Author whose papers are wanted, or None for everybody
        """
        self.by = by
        if not subjects and not by:
            raise ValueError(say("find.need_words"))
        self.sources, self.year_from = sources, year_from
        self.subjects, self.aspects = subjects, aspects
        self.pile = Pile()
        self.phrase, self.joined = as_phrase(subjects)
        self.totals = {}  # where -> how many papers it says it has
        self.missed = []  # sources that gave no answer
        self.done = set()  # searches with no more answers
        self.left_out = set()  # results that are not articles or theses
        self.people = None  # who the author can be, once looked up
        self.loose = 0  # results with the words far apart

    def author_plan(self):
        """Return the questions for the papers of one author.

        Returns:
        A list of (where, query, page). Titles and summaries come first. The
        full text finds papers whose summary is missing.
        """
        topic = tp.query(self.subjects) if self.subjects else ""
        pages = range(1, AUTHOR_PAGES + 1)
        plan = [("by_all", topic, n) for n in pages]
        if topic:
            plan = [("by_title", topic, n) for n in pages] + plan
        # Some papers are not linked to a person, only to a printed name.
        plan += [("by_name", topic, 1), ("by_zenodo", topic, 1)]
        if topic:
            exact = tp.query(self.joined)
            plan.append(("title", exact, 1))
            if self.phrase:
                plan.append(("inside", exact, 1))
        return plan

    def _people(self):
        """Look up who the author is. This is asked only once.

        Returns:
        The records of the people in OpenAlex who can have this name. There
        are thousands of papers by a Myburgh, but one W.J. Myburgh.
        """
        if self.people is None:
            self.people = [
                p
                for p in self.sources.people(str(self.by))
                if self.by.wrote([p.get("display_name") or ""])
            ][:MOST_PEOPLE]
        return self.people

    def _author_filter(self, where):
        """Return the filter of OpenAlex for the papers of the author.

        Arguments:
        where -- "by_name" for the printed name, or else for the person

        Returns:
        The filter, or an empty text if nobody has the name.
        """
        if where == "by_name":
            name = " ".join([*self.by.initials, self.by.surname])
            # These signs divide the parts of a question to OpenAlex.
            name = re.sub(r"[,|:&]+", " ", name)
            return f"raw_author_name.search:{name}"
        ids = [p["id"].rsplit("/", 1)[-1] for p in self._people()]
        return f"authorships.author.id:{'|'.join(ids)}" if ids else ""

    def _is_by(self, work):
        """Return True if a record is by the author.

        Arguments:
        work -- an OpenAlex work, or a Zenodo record in the same shape
        """
        ids = {p["id"] for p in self.people or []}
        linked = {
            (a.get("author") or {}).get("id")
            for a in work.get("authorships") or []
        }
        return bool(ids & linked) or self.by.wrote(_all_names(work))

    def found_author(self):
        """Return True if there are papers by the author."""
        return any(p.get("by") for p in self.pile.papers.values())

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
        where -- "title", "all", "inside" or "zenodo", or one of these with
            "by_" in front for the papers of the author only
        query -- the search words with AND and OR
        page -- which part of the answer to get, from 1
        """
        if (where, query) in self.done:
            return
        try:
            works, total, full = self._fetch(where, query, page)
        except NetError as e:
            name = "Zenodo" if "zenodo" in where else "OpenAlex"
            self.missed.append(f"{name}: {e}")
            self.done.add((where, query))
            return
        self.totals[where] = total
        if not full:
            self.done.add((where, query))
        for work in works:
            by = bool(self.by) and self._is_by(work)
            if where.startswith("by_") and not by:
                continue  # somebody else with this surname
            if not accepted(work):
                self.left_out.add(work.get("id"))
                continue
            paper = scored(work, self.subjects, self.aspects)
            paper["inside"] = where == "inside"
            paper["by"] = by
            self.pile.add(paper)

    def _fetch(self, where, query, page):
        """Get one answer.

        Arguments:
        where, query, page -- as in ask()

        Returns:
        (works, total, full): the records, how many there are in all, and
        whether there may be more.
        """
        by = self.by.surname if where.startswith("by_") else ""
        if "zenodo" in where:
            args = (self.sources, query, page, self.year_from, by)
            got, total = zenodo.search(*args)
            works = [w for w in map(zenodo.to_work, got) if w]
            return works, total, len(got) == zenodo.PAGE
        if by:
            by = self._author_filter(where)
            if not by:
                return [], 0, False
        place = "title" if where in ("title", "by_title") else "all"
        answer = self.sources.topic_search(
            query, place, self.year_from, page, FIELDS, by
        )
        works = answer["results"]
        full = len(works) >= OPENALEX_PAGE
        return works, answer["meta"]["count"], full

    def results(self):
        """Return the papers found so far, best first."""
        got = ordered(self.pile.papers.values(), self.phrase, self.by)
        self.loose = 0
        if self.phrase and not (self.by and self.found_author()):
            good = [p for p in got if self._stays(p)]
            if len(good) >= ENOUGH:
                self.loose = len(got) - len(good)
                return good
        return got

    def _stays(self, paper):
        """Tell whether a paper is shown when the words may be one term.

        Arguments:
        paper -- a paper of results()

        Returns:
        True if the words stand together. If nobody uses them as one term,
        also if the paper names them all, or if it has no summary and most
        of them are in its title: then nobody can say that it does not fit.
        """
        if paper["together"] or paper.get("inside"):
            return True
        if self.is_term():
            return False
        text = f"{paper['title']} {paper['abstract']}"
        names = [
            any(tp.pattern(n).search(text) for n in g) for g in self.subjects
        ]
        return all(names) or (
            not paper["abstract"] and 2 * sum(names) > len(names)
        )

    def is_term(self):
        """Return True if at least two papers use the words as one term."""
        term = tp.pattern(self.phrase)
        using = [
            p
            for p in self.pile.papers.values()
            if term.search(p["title"]) or term.search(p["abstract"])
        ]
        return len(using) >= 2

    def note(self):
        """Return a sentence that says how complete the search was."""
        n = len(self.results())
        text = count("find.looked_at", n)
        if self.by and self.found_author():
            mine = sum(bool(p.get("by")) for p in self.pile.papers.values())
            text += " " + count("find.by", mine, name=str(self.by))
            text += " " + self._who()
        elif self.by:
            text = say("find.by_none", name=str(self.by)) + " " + text
        if self.loose:
            text += " " + count("find.loose", self.loose)
        most = max((self.totals.get(k, 0) for k in ("title", "all")))
        if most > n and not (self.by and self.found_author()):
            shown = f"{most:,}".replace(",", " ")
            text += " " + say("find.more_exist", n=shown)
        if self.left_out:
            text += " " + count("find.left_out", len(self.left_out))
        if self.missed:
            why = "; ".join(dict.fromkeys(self.missed))
            text += " " + say("find.incomplete", why=why)
        return text

    def _who(self):
        """Return a sentence that says which people these papers are by."""
        names = []
        for p in self.people or []:
            places = p.get("last_known_institutions") or [{}]
            place = places[0].get("display_name")
            names.append(p["display_name"] + (f" ({place})" if place else ""))
        if not names:
            return ""
        shown = "; ".join(names[:4]) + ("; \u2026" if names[4:] else "")
        return count("find.who", len(names), names=shown)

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
    "dissertation": "THES",
    "conference-paper": "CONF",
    "report": "RPRT",
    "guideline": "RPRT",
    "book": "BOOK",
    "book-chapter": "CHAP",
}
# What a document is, in the words of the guided review
DOCUMENTS = ("journal", "thesis", "report", "guideline", "book", "other")
_DOCUMENTS = {
    "article": "journal",
    "review": "journal",
    "letter": "journal",
    "editorial": "journal",
    "thesis": "thesis",
    "dissertation": "thesis",
    "report": "report",
    "guideline": "guideline",
    "book": "book",
    "book-chapter": "book",
}
# "Brian W. van Wilgen": these belong to the surname
_PARTICLES = set("van von de der den du la le di da ter ten".split())


def document(paper):
    """Return what kind of document a paper is.

    Arguments:
    paper -- a paper dictionary

    Returns:
    One of DOCUMENTS, or an empty text if nobody said what it is.
    """
    kind = paper.get("type", "")
    return _DOCUMENTS.get(kind, "other") if kind else ""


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
