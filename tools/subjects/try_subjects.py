"""Searches for many subjects in the real databases, to read the result.

Use: python3 tools/subjects/try_subjects.py
Each subject is typed as a person would type it. Where a well-known paper is
given, it must be among the results.
"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LIST = Path(__file__).with_name("subjects.json")
SHOWN = 8  # titles of each subject to print
PAGES = 1  # the depth of the ordinary, quick search


def look(topic, sources):
    """Search for one subject the way the search page does.

    Arguments:
    topic -- what a person would type
    sources -- the Sources to ask

    Returns:
    (words that must be there, words beside them, the finished Search).
    """
    from copris.model import review
    from copris.model import topic as tp

    subjects, aspects = tp.parse(topic)
    run = review.Search(sources, subjects, aspects, 1950)
    for where, query, page in run.quick_plan(PAGES):
        run.ask(where, query, page)
    return *tp.to_text(subjects, aspects), run


def every(topic, known, sources):
    """Do the search of a guided review, which wants every match.

    Arguments:
    topic -- what a person would type
    known -- the DOIs of well-known papers
    sources -- the Sources to ask

    Returns:
    A line with the number of papers and of known papers among them.
    """
    from copris.model import guided, review
    from copris.model import topic as tp

    run = review.Search(sources, *tp.parse(topic), 1950)
    for step in run.full_plan(guided.SEARCH_LIMIT):
        run.ask(*step)
        if run.totals.get("title", 0) > guided.SEARCH_LIMIT:
            return f"every match: too many ({run.totals['title']})"
    have = {(p["doi"] or "").lower() for p in run.pile.papers.values()}
    got = sum(doi in have for doi in known)
    return f"every match: {len(have)} papers, {got} of {len(known)} known"


def trace(doi, papers, run, sources):
    """Find out what became of a well-known paper.

    Arguments:
    doi -- the paper
    papers -- the results, best first
    run -- the finished Search
    sources -- the Sources, to read what the database says about it

    Returns:
    (place, where): its place in the results from 1, or 0, and if it is not
    among them, whether it was found and left out or was never found.
    """
    for place, paper in enumerate(papers, 1):
        if (paper["doi"] or "").lower() == doi:
            return place, ""
    for paper in run.pile.papers.values():
        if (paper["doi"] or "").lower() == doi:
            facts = f"{paper['percent']} % {paper['group']} {paper['title']}"
            return 0, f"LEFT OUT, {facts}"
    from copris.model.net import NetError

    try:
        work = sources.work(doi)
    except NetError as e:
        return 0, f"NOT FOUND, {e}"
    return 0, f"NOT FOUND, {work.get('display_name') if work else 'no DOI'}"


def main():
    """Search for everything and print what was found."""
    sys.path.insert(0, str(ROOT))
    from copris.model.sources import Sources

    sources, missed = Sources(), []
    for one in json.loads(LIST.read_text("utf-8")):
        start = time.time()
        must, side, run = look(one["topic"], sources)
        papers = run.results()
        spent = time.time() - start
        about = sum(p["group"] == "direct" for p in papers)
        print(f"\n=== {one['topic']}")
        print(f"must: {must}\nside: {side}")
        print(f"{len(papers)} papers, {about} about it, {spent:.0f} s")
        print(f"totals: {run.totals} {run.missed or ''}")
        for p in papers[:SHOWN]:
            print(f"  {p['percent']:3} {p['group']:8} {p['title'][:110]}")
        for doi in one["known"]:
            place, where = trace(doi, papers, run, sources)
            print(f"  known {doi}: {place or where}")
            missed += [] if place else [one["topic"]]
        print("  " + every(one["topic"], one["known"], sources))
    print(f"\nKnown papers that were missed: {missed or 'none'}")


if __name__ == "__main__":
    main()
