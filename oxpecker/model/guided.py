"""MODEL: the rules of the guided review, step by step.

The steps follow the Guidelines and Standards for Evidence Synthesis in
Environmental Management of the Collaboration for Environmental Evidence
(CEE, version 5.1). This file only decides and counts. It never leaves a
paper out: only the person does that.
"""

import hashlib
import json
import random

from .words import count, say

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

# Decisions a person can take
KEEP, OUT, UNSURE = "keep", "out", "unsure"
INCLUDE, NO_COPY = "in", "no_copy"
# Which way the result of a paper goes
DIRECTIONS = ("more", "less", "none", "mixed", "other")

# CEE's advice for a second look: 50 papers or 10%, and at most 200.
SAMPLE_LEAST, SAMPLE_SHARE, SAMPLE_MOST = 50, 0.10, 200
# A final search with more papers than this is too wide for one person.
SEARCH_LIMIT = 2000


def new_review(name):
    """Return the empty content of a new review.

    Arguments:
    name -- what the person calls it
    """
    return {
        "name": name,
        "question": {"who": "", "what": "", "versus": "", "measure": ""},
        "include": "",
        "reasons": say("guided.rules.reasons_start"),
        "year": 1950,
        "databases": "",  # where the person plans to look
        "combine": say("guided.rules.combine_start"),
        "plan": {},  # when it was fixed, and its fingerprint
        "known": [],
        "known_skip": "",
        "tries": [],  # every search that was tried
        "search": {},  # the one that was used
        "imports": [],
        "sample": [],
        "sample_by": "",
        "double_skip": "",
        "agree": "",
        "differ": "",
        "limits": "",
        "answer": "",
        "where": "question",  # the step that was open last
    }


def question_text(question):
    """Write the four answers as one question.

    Arguments:
    question -- a dictionary with who, what, versus and measure

    Returns:
    For example "In savanna grass, what does bush clearing do to grass
    cover, compared with land that was not cleared?".
    """
    q = {k: v.strip().rstrip(".?") for k, v in question.items()}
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

    Arguments:
    record -- one record of the review
    """
    return bool(
        record["judge"].get("overall") and record["notes"].get("result")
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
    }
    ready = {
        "question": bool(question_text(data["question"])),
        "rules": bool(data["plan"]),
        "known": bool(data["known"] or data["known_skip"]),
        "search": bool(data["search"]),
        "sort": bool(records) and not left["sort"],
        "double": bool(data["double_skip"])
        or (bool(data["sample"]) and not left["double"]),
        "read": bool(records) and not left["read"],
        "judge": not left["judge"],
        "together": bool(data["answer"].strip()),
        "report": True,
    }
    if ready[step]:
        return ""
    if left.get(step):
        return count(f"guided.{step}.left", left[step])
    return say(f"guided.{step}.missing")


def open_step(data, records):
    """Return the first step that is not complete.

    Arguments:
    data -- the content of the review
    records -- its records
    """
    for step in STEPS:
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
    first = STEPS.index(open_step(data, records))
    return STEPS.index(step) <= first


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
    titles = {_bare(p["title"]) for p in papers}
    found = [
        k
        for k in known
        if (k["doi"] and k["doi"] in dois) or _bare(k["title"]) in titles
    ]
    return found, [k for k in known if k not in found]


def _bare(title):
    """Return a title as small letters and digits only.

    Arguments:
    title -- the title
    """
    return "".join(c for c in title.lower() if c.isalnum())


def flow(data, records):
    """Count the papers at every stage, for the flow diagram.

    Arguments:
    data -- the content of the review
    records -- its records

    Returns:
    A dictionary of numbers. "why" holds how many papers were left out
    after reading, by reason.
    """
    counts = dict(data["search"].get("counts", {}))
    for i in data["imports"]:
        counts[i["name"]] = counts.get(i["name"], 0) + i["n"]
    found = sum(counts.values())
    full = kept(records)
    why = {}
    for r in full:
        if r["final"] == OUT:
            why[r["final_reason"]] = why.get(r["final_reason"], 0) + 1
    no_copy = sum(r["final"] == NO_COPY for r in full)
    return {
        "sources": counts,
        "found": found,
        "doubles": found - len(records),
        "sorted": sum(bool(r["first"]) for r in records),
        "out_first": sum(r["first"] == OUT for r in records),
        "wanted": len(full),
        "no_copy": no_copy,
        "read": sum(r["final"] in (INCLUDE, OUT) for r in full),
        "out_read": sum(why.values()),
        "why": why,
        "included": len(included(records)),
    }
