"""MODEL: the rules of the guided review, step by step.

The steps follow the Guidelines and Standards for Evidence Synthesis in
Environmental Management of the Collaboration for Environmental Evidence
(CEE, version 5.1). This file only decides and counts. It never leaves a
paper out: only the person does that.
"""

import hashlib
import json
import random

from . import guided_chart, topic
from .words import count, raw, say

# The two kinds of review. A map (a scoping review) shows what has been
# studied. A systematic review says what the results are and how sure.
SYSTEMATIC, MAP = "systematic", "map"
KINDS = (SYSTEMATIC, MAP)
STEPS = (
    "question",
    "rules",
    "known",
    "search",
    "sort",
    "double",
    "read",
    "judge",
    "together",
    "report",
)
# Which steps belong together in the list at the side
PHASES = {
    "plan": ("question", "rules"),
    "find": ("known", "search"),
    "choose": ("sort", "double", "read"),
    "use": ("judge", "together", "report"),
}

# The parts of the question, for each kind of review
ASKED = {
    SYSTEMATIC: ("who", "what", "versus", "measure"),
    MAP: ("population", "concept", "context"),
}
# Where papers come from: a database, or any other way of looking
DATABASES, OTHER = "databases", "other"

# Decisions a person can take
KEEP, OUT, UNSURE = "keep", "out", "unsure"
INCLUDE, NO_COPY = "in", "no_copy"
# Which way the result of a paper goes
DIRECTIONS = ("more", "less", "none", "mixed", "other")

# CEE's advice for a second look: 50 papers or 10%, and at most 200.
SAMPLE_LEAST, SAMPLE_SHARE, SAMPLE_MOST = 50, 0.10, 200
# A final search with more papers than this is too wide for one person.
KNOWN_ENOUGH = 5  # with fewer known papers a search is hardly tested
SEARCH_LIMIT = 2000


def new_review(name, kind=SYSTEMATIC):
    """Return the empty content of a new review.

    Arguments:
    name -- what the person calls it
    kind -- one of KINDS. Reviews of older versions have none, and are
        systematic.
    """
    part = "guided.map.rules" if kind == MAP else "guided.rules"
    return {
        "name": name,
        "kind": kind,
        "question": dict.fromkeys(ASKED[SYSTEMATIC], ""),
        "pcc": dict.fromkeys(ASKED[MAP], ""),
        "include": "",
        "reasons": say(f"{part}.reasons_start"),
        "year": 1950,
        "databases": "",  # where the person plans to look
        "combine": say(f"{part}.combine_start"),
        "chart": say("chart.start"),  # the fields that are counted
        "chart_text": say("chart.start_text"),  # those that are described
        "plan": {},  # when it was fixed, and its fingerprint
        "known": [],
        "known_skip": "",
        "tries": [],  # every search that was tried
        "search": {},  # the one that was used
        "imports": [],
        "others": [],  # places outside the databases, and how they were used
        "sample": [],
        "sample_by": "",
        "double_skip": "",
        "agree": "",
        "differ": "",
        "gaps": "",
        "limits": "",
        "answer": "",
        "where": "question",  # the step that was open last
    }


def is_map(data):
    """Return True if this is a scoping review.

    Arguments:
    data -- the content of the review
    """
    return data.get("kind") == MAP


def steps(data):
    """Return the steps of a review, in order.

    Arguments:
    data -- the content of the review

    Returns:
    STEPS, in which a scoping review fills in fields instead of judging.
    """
    if not is_map(data):
        return STEPS
    return tuple("chart" if s == "judge" else s for s in STEPS)


def phases(data):
    """Return which steps belong together, as in PHASES.

    Arguments:
    data -- the content of the review
    """
    mine = steps(data)
    return {
        name: tuple(mine[STEPS.index(s)] for s in part)
        for name, part in PHASES.items()
    }


def asked(data):
    """Return the answers that make up the question of a review.

    Arguments:
    data -- the content of the review
    """
    return data["pcc"] if is_map(data) else data["question"]


def question_text(question):
    """Write the answers as one question.

    Arguments:
    question -- a dictionary with who, what, versus and measure, or with
        population, concept and context

    Returns:
    For example "What effect does bush clearing have on grass cover of
    savanna grass, compared with land that was not cleared?".
    """
    q = {k: v.strip().rstrip(".?") for k, v in question.items()}
    if "population" in q:
        if not q["population"] or not q["concept"]:
            return ""
        words = "guided.map.question"
        if not q["context"]:
            return say(f"{words}.short", **q)
        # "private reserves" needs "in". "on private reserves" does not.
        if q["context"].lower().split()[0] not in raw(f"{words}.place_words"):
            q["context"] = say(f"{words}.place", place=q["context"])
        return say(f"{words}.whole", **q)
    if not q["who"] or not q["measure"]:
        return ""
    if not q["what"]:
        return say("guided.question.short", **q)
    key = "compared" if q["versus"] else "plain"
    return say(f"guided.question.{key}", **q)


def reasons(data):
    """Return the reasons for leaving a paper out, as a list.

    Arguments:
    data -- the content of the review
    """
    return [r.strip() for r in data["reasons"].splitlines() if r.strip()]


def fingerprint(data):
    """Return a code that changes if the plan changes.

    Arguments:
    data -- the content of the review

    Returns:
    The first 12 characters of a SHA-256 sum over the plan.
    """
    parts = {k: data[k] for k in ("question", "include", "reasons", "year")}
    parts |= {k: data[k] for k in ("databases", "combine") if data.get(k)}
    if is_map(data):
        # Only here, so the code of an older review stays the same
        parts |= {k: data[k] for k in ("kind", "chart", "chart_text")}
        parts["question"] = data["pcc"]
    text = json.dumps(parts, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def kept(records):
    """Return the records that go on to be read in full.

    Arguments:
    records -- the review's records
    """
    return [r for r in records if r["first"] in (KEEP, UNSURE)]


def included(records):
    """Return the records that are in the review.

    Arguments:
    records -- the review's records
    """
    return [r for r in records if r["final"] == INCLUDE]


def judged(record):
    """Return True if a paper has been judged and its notes are taken.

    The report says that every paper was judged on the same points, so none
    of them may be left open. "Can't tell" is an answer too.

    Arguments:
    record -- one record of the review
    """
    points = [i["key"] for i in raw("judge.items")] + ["overall"]
    return bool(record["notes"].get("result")) and all(
        record["judge"].get(k) for k in points
    )


def by_direction(records):
    """Put the papers together that point the same way.

    Arguments:
    records -- the review's records

    Returns:
    A list of (direction, records), the strongest papers first. The direction
    is empty for papers where the person did not say it.
    """
    strength = {"strong": 0, "some": 1, "weak": 2}
    papers = sorted(
        included(records),
        key=lambda r: strength.get(r["judge"].get("overall"), 3),
    )
    out = []
    for way in (*DIRECTIONS, ""):
        same = [r for r in papers if r["judge"].get("direction", "") == way]
        if same:
            out.append((way, same))
    return out


def disagree(records):
    """Return True if papers point in different ways.

    Arguments:
    records -- the review's records
    """
    ways = {way for way, _ in by_direction(records)} - {"other", ""}
    return len(ways) > 1 or "mixed" in ways


def missing(data, records, step):
    """Say what still has to be done in a step.

    Arguments:
    data -- the content of the review
    records -- its records
    step -- one of STEPS

    Returns:
    A sentence for the person, or an empty text if the step is complete.
    """
    left = {
        "sort": sum(not r["first"] for r in records),
        "double": sum(
            not r["check"] for r in records if r["key"] in data["sample"]
        )
        + len(unsettled(data, records)),
        "read": sum(not r["final"] for r in kept(records)),
        "judge": sum(not judged(r) for r in included(records)),
        "chart": sum(
            not guided_chart.complete(data, r) for r in included(records)
        ),
    }
    written = ("gaps", "answer") if is_map(data) else ("answer",)
    ready = {
        "question": bool(question_text(asked(data))),
        "rules": bool(data["plan"]),
        "known": bool(data["known"] or data["known_skip"]),
        "search": bool(data["search"]),
        "sort": bool(records) and not left["sort"],
        "double": bool(data["double_skip"])
        or (bool(data["sample"]) and not left["double"]),
        "read": bool(records) and not left["read"],
        "judge": not left["judge"],
        "chart": not left["chart"],
        "together": all(data[k].strip() for k in written),
        "report": True,
    }
    if ready[step]:
        return ""
    if left.get(step):
        return count(f"guided.{step}.left", left[step])
    return words(data, step, "missing")


def words(data, step, part):
    """Return the words of a step, which can differ for a scoping review.

    Arguments:
    data -- the content of the review
    step -- one of its steps
    part -- "title", "what", "why", "example", "name" or "missing"
    """
    own = f"guided.map.{step}.{part}"
    text = say(own) if is_map(data) else own
    return say(f"guided.{step}.{part}") if text == own else text


def open_step(data, records):
    """Return the first step that is not complete.

    Arguments:
    data -- the content of the review
    records -- its records
    """
    for step in steps(data):
        if missing(data, records, step):
            return step
    return STEPS[-1]


def reachable(data, records, step):
    """Return True if the person may open a step now.

    Arguments:
    data -- the content of the review
    records -- its records
    step -- one of STEPS
    """
    mine = steps(data)
    if step not in mine:
        return False
    return mine.index(step) <= mine.index(open_step(data, records))


def sample_keys(records, seed):
    """Choose the papers for the second look, at random.

    Arguments:
    records -- the review's records
    seed -- a number; the same number always gives the same choice

    Returns:
    A list of record keys.
    """
    keys = sorted(r["key"] for r in records)
    size = max(SAMPLE_LEAST, round(len(keys) * SAMPLE_SHARE))
    size = min(size, SAMPLE_MOST, len(keys))
    return random.Random(seed).sample(keys, size)


def agreement(records):
    """Compare the first and the second look.

    Arguments:
    records -- the review's records

    Returns:
    (n, percent, kappa, differ): how many were compared, how often both
    looks agreed, Cohen's kappa, and the records that differ. Kappa is None
    when it can't be worked out because every answer was the same.
    """
    # "Not sure" goes on to the next step, so it counts as keeping.
    pairs = [
        (r["first"] != OUT, r["check"] != OUT, r)
        for r in records
        if r["first"] and r["check"]
    ]
    n = len(pairs)
    if not n:
        return 0, 0, None, []
    differ = [r for a, b, r in pairs if a != b]
    observed = 1 - len(differ) / n
    yes_a = sum(a for a, _, _ in pairs) / n
    yes_b = sum(b for _, b, _ in pairs) / n
    # How often two people would agree by luck alone
    luck = yes_a * yes_b + (1 - yes_a) * (1 - yes_b)
    kappa = None if luck == 1 else (observed - luck) / (1 - luck)
    return n, round(100 * observed), kappa, differ


def second_result(data, records):
    """Return the outcome of the second look, as it was before settling.

    Arguments:
    data -- the content of the review
    records -- its records

    Returns:
    (n, percent, kappa), as in agreement(). Settling the differences must
    not make the agreement look better than it was.
    """
    saved = data.get("double_result")
    return tuple(saved) if saved else agreement(records)[:3]


def unsettled(data, records):
    """Return the records on which the two looks still differ.

    Arguments:
    data -- the content of the review
    records -- its records
    """
    done = data.get("settled", {})
    return [r for r in agreement(records)[3] if r["key"] not in done]


def known_found(known, papers):
    """See which of the known papers a search found.

    Arguments:
    known -- the known papers (dictionaries with title and doi)
    papers -- what the search found

    Returns:
    (found, lost): two lists of known papers.
    """
    dois = {p["doi"] for p in papers if p["doi"]}
    titles = {_bare(p) for p in papers}
    found = [
        k
        for k in known
        if (k["doi"] and k["doi"] in dois) or _bare(k) in titles
    ]
    return found, [k for k in known if k not in found]


def on_subject(titles, must):
    """See which titles name the subject of a search.

    Arguments:
    titles -- the titles of papers
    must -- the words that every paper must have, as the person wrote them

    Returns:
    (near, far): titles that name every part of the subject, and the rest.
    """
    groups, _ = topic.from_text(must, "")
    names = [[topic.pattern(n) for n in group] for group in groups]
    near = [
        t for t in titles if all(any(p.search(t) for p in g) for g in names)
    ]
    return near, [t for t in titles if t not in near]


def _bare(paper):
    """Return the title of a paper as small letters and digits only.

    Arguments:
    paper -- a paper dictionary. "plain" holds its own title, if something
        was added to tell it from another one.
    """
    title = paper.get("plain") or paper["title"]
    return "".join(c for c in title.lower() if c.isalnum())


class Known:
    """The papers that are there already, to recognise a double quickly."""

    def __init__(self, papers):
        """Remember the papers.

        Arguments:
        papers -- paper dictionaries
        """
        self.dois, self.titles, self.names = set(), {}, set()
        for p in papers:
            self.add(p)

    def add(self, paper):
        """Remember one more paper.

        Arguments:
        paper -- the paper dictionary
        """
        if paper["doi"]:
            self.dois.add(paper["doi"])
        self.titles.setdefault(_bare(paper), []).append(paper)
        self.names.add(paper["title"].lower())

    def namesake(self, paper):
        """Return a paper with the same title, or None.

        Arguments:
        paper -- the paper dictionary
        """
        return next(iter(self.titles.get(_bare(paper), [])), None)

    def apart(self, paper):
        """Give a paper a title that tells it from its namesake.

        Arguments:
        paper -- a paper dictionary

        Returns:
        A copy with the year behind the title, and a number if that is not
        enough. A paper without a DOI is kept under its title.
        """
        plain, year = paper["title"], paper["year"]
        title, n = f"{plain} ({year})" if year else f"{plain} (2)", 2
        while title.lower() in self.names:
            title = f"{plain} ({year}, {n})" if year else f"{plain} ({n})"
            n += 1
        return {**paper, "title": title, "plain": plain}

    def has(self, paper):
        """Return True if a paper is there already.

        Arguments:
        paper -- the paper dictionary

        A title can belong to more than one document, such as a report that
        comes out every year. Without a DOI, another year is therefore
        another document.
        """
        if paper["doi"] and paper["doi"] in self.dois:
            return True
        return any(
            p["doi"]
            or paper["doi"]
            or not (p["year"] and paper["year"])
            or str(p["year"]) == str(paper["year"])
            for p in self.titles.get(_bare(paper), [])
        )


def group_of(record):
    """Return where a record came from first: DATABASES or OTHER.

    Arguments:
    record -- one record of the review
    """
    return record["paper"].get("group", DATABASES)


def used_searches(data):
    """Return the searches whose papers were taken into the review.

    Arguments:
    data -- the content of the review
    """
    return [t for t in data["tries"] if t.get("used")] or (
        [data["search"]] if data["search"] else []
    )


def _found(data):
    """Count what every source gave.

    Arguments:
    data -- the content of the review

    Returns:
    A dictionary: DATABASES and OTHER, each with {source: papers}.
    """
    out = {DATABASES: {}, OTHER: {}}

    def add(group, name, n):
        """Add papers to a source.

        Arguments:
        group -- DATABASES or OTHER
        name -- the source
        n -- how many
        """
        out[group][name] = out[group].get(name, 0) + n

    # Every search that was used counts, not only the last one.
    for one in used_searches(data):
        for name, n in one.get("counts", {}).items():
            add(DATABASES, name, n)
    for i in data["imports"]:
        add(i.get("group", DATABASES), i["name"], i["n"])
    for place in data["others"]:
        add(OTHER, place["name"], place.get("typed", 0))
    return out


def _stages(counts, records):
    """Count the papers of one group at every stage.

    Arguments:
    counts -- what every source gave
    records -- the records of this group

    Returns:
    A dictionary of numbers, as in flow().
    """
    found, full = sum(counts.values()), kept(records)
    why = {}
    for r in full:
        if r["final"] == OUT:
            why[r["final_reason"]] = why.get(r["final_reason"], 0) + 1
    return {
        "sources": counts,
        "found": found,
        "doubles": found - len(records),
        "sorted": sum(bool(r["first"]) for r in records),
        "out_first": sum(r["first"] == OUT for r in records),
        "wanted": len(full),
        "no_copy": sum(r["final"] == NO_COPY for r in full),
        "read": sum(r["final"] in (INCLUDE, OUT) for r in full),
        "out_read": sum(why.values()),
        "why": why,
        "included": len(included(records)),
    }


def flow(data, records):
    """Count the papers at every stage, for the flow diagram.

    Arguments:
    data -- the content of the review
    records -- its records

    Returns:
    A dictionary of numbers for the whole review. "why" holds how many
    papers were left out after reading, by reason. "groups" holds the same
    numbers for DATABASES and OTHER, or nothing if only databases were used.
    """
    found = _found(data)
    parts = {
        g: _stages(found[g], [r for r in records if group_of(r) == g])
        for g in (DATABASES, OTHER)
    }
    whole = _stages(found[DATABASES] | found[OTHER], records)
    # A place and a database can have the same name
    whole["found"] = sum(p["found"] for p in parts.values())
    whole["doubles"] = whole["found"] - len(records)
    whole["groups"] = parts if data["others"] else {}
    return whole
