"""MODEL: run every check on one paper and return a Report."""

import html
import re
from datetime import datetime

from .findings import RECORD, Level, Report, found
from .net import NetError, NotFound
from .textscan import scan
from .words import say

# Kinds of notice, as Crossref names them, and our name for each.
STOPS = {
    "retraction": "retracted",
    "withdrawal": "withdrawn",
    "removal": "removed",
    "partial_retraction": "partly_retracted",
}
CORRECTIONS = {"correction", "corrigendum", "erratum"}


def abstract_text(work):
    """Rebuild an abstract from OpenAlex's word index.

    Arguments:
    work -- an OpenAlex work; {"Lions": [0], "ate": [1]} is "Lions ate"

    Returns:
    The abstract, or an empty text if there is none.
    """
    index = (work or {}).get("abstract_inverted_index") or {}
    places = sorted((p, w) for w, spots in index.items() for p in spots)
    return " ".join(w for _, w in places)


def doi_of(work):
    """Return the DOI of an OpenAlex work without the web address.

    Arguments:
    work -- an OpenAlex work

    Returns:
    The DOI in small letters, or an empty text.
    """
    doi = work.get("doi") or ""
    return doi.replace("https://doi.org/", "").lower()


def clean(text):
    """Remove tags and spare spaces from a title or abstract.

    Arguments:
    text -- text that may hold HTML, or None

    Returns:
    Plain text.
    """
    # "<i>Diceros</i>" -> "Diceros"
    plain = re.sub(r"<[^>]+>", "", text or "")
    return " ".join(html.unescape(plain).split())


def quick_status(work):
    """Return what a search result already tells about a paper's standing.

    Arguments:
    work -- an OpenAlex work

    Returns:
    "retracted", "hijacked", "preprint" or an empty text.
    """
    source = (work.get("primary_location") or {}).get("source") or {}
    if work.get("is_retracted"):
        return "retracted"
    if source.get("is_suspected_hijacked"):
        return "hijacked"
    return "preprint" if work.get("type") == "preprint" else ""


def _notices(cross):
    """Collect the notices attached to a paper, each one once.

    Arguments:
    cross -- a Crossref record

    Returns:
    A list of dictionaries (kind, doi, time, date, who), oldest first. The
    same notice reported by the publisher and by Retraction Watch is one
    entry with both names.
    """
    out = {}
    for u in cross.get("updated-by") or []:
        # "expression-of-concern" -> "expression_of_concern"
        kind = re.sub(r"[- ]", "_", str(u.get("type", "")).lower())
        doi = (u.get("DOI") or "").lower()
        stamp = u.get("updated") or {}
        entry = out.setdefault(
            (kind, doi),
            {
                "kind": kind,
                "doi": doi,
                "time": stamp.get("timestamp") or 0,
                "date": (stamp.get("date-time") or "")[:10],
                "who": [],
            },
        )
        who = say("who." + str(u.get("source", "")).replace("-", "_"))
        if not who.startswith("who.") and who not in entry["who"]:
            entry["who"].append(who)
    return sorted(out.values(), key=lambda n: n["time"])


def _notice_findings(cross):
    """Turn a paper's notices into findings.

    Arguments:
    cross -- a Crossref record

    Returns:
    A list of findings.
    """
    notices = _notices(cross)
    back = [n["time"] for n in notices if n["kind"] == "reinstatement"]
    out = []
    for n in notices:
        kind = n["kind"]
        who = f" {say('word.and')} ".join(n["who"])
        more = {
            "link": f"https://doi.org/{n['doi']}" if n["doi"] else "",
            "source": (
                say("source.crossref_by", who=who)
                if who
                else say("source.crossref")
            ),
        }
        parts = {"date": n["date"] or say("word.unknown_date")}
        if kind in STOPS:
            undone = back and max(back) >= n["time"]
            name = "reinstated" if undone else STOPS[kind]
            level = Level.SERIOUS if undone else Level.STOP
            out.append(found(name, level, parts, **more))
        elif kind == "expression_of_concern":
            out.append(found("concern", Level.SERIOUS, parts, **more))
        elif kind in CORRECTIONS:
            out.append(found("corrected", Level.NOTE, parts, **more))
        elif kind != "reinstatement":
            parts["kind"] = kind.replace("_", " ") or say("word.unknown")
            out.append(found("other_notice", Level.NOTE, parts, **more))
    return out


def _standing(report, cross, work, missed):
    """Check for retractions and formal concerns.

    Arguments:
    report -- the Report to add to
    cross -- the Crossref record, or None if it could not be read
    work -- the OpenAlex work, or an empty dictionary
    missed -- why a source gave no answer, by its name
    """
    link = f"https://doi.org/{report.doi}" if report.doi else ""
    findings = _notice_findings(cross or {})
    serious = [f for f in findings if f.level >= Level.SERIOUS]
    if not serious and work.get("is_retracted"):
        serious = [
            found(
                "retracted_openalex",
                Level.STOP,
                link=link or work.get("id", ""),
                source=say("source.openalex_rw"),
            )
        ]
        findings += serious
    # A title such as "RETRACTED: Black rhino diet"
    elif not serious and re.match(
        r"\W*(retracted|withdrawn)\b", report.title, re.I
    ):
        serious = [
            found(
                "retracted_title",
                Level.SERIOUS,
                link=link,
                evidence=f"\u201c{report.title}\u201d",
                source=say("source.title"),
            )
        ]
        findings += serious
    report.findings += findings
    if cross is None:
        why = missed.get("Crossref") or say("found.no_doi")
        report.findings.append(
            found(
                "standing_unknown",
                Level.UNKNOWN,
                {"why": why},
                essential=True,
            )
        )
    elif not serious:
        report.findings.append(
            found(
                "standing_clear", Level.PASS, source=say("source.crossref_rw")
            )
        )


def _references(report, sources, work):
    """Check whether the paper's references include retracted papers.

    Arguments:
    report -- the Report to add to
    sources -- the online Sources
    work -- the OpenAlex work
    """
    refs = work.get("referenced_works") or []
    if not refs:
        report.findings.append(found("references_none", Level.UNKNOWN))
        return
    try:
        bad = sources.retracted_among(refs)
    except NetError as e:
        report.findings.append(
            found("references_unknown", Level.UNKNOWN, {"why": str(e)})
        )
        return
    parts = {"n": len(refs), "bad": len(bad)}
    source = say("source.openalex_rw")
    if not bad:
        report.findings.append(
            found("references_clear", Level.PASS, parts, source=source)
        )
        return
    listed = "\n".join(
        f"{clean(b.get('display_name'))} ({b.get('publication_year')}) "
        f"{b.get('doi') or ''}".strip()
        for b in bad
    )
    report.findings.append(
        found(
            "references_retracted",
            Level.CAUTION,
            parts,
            evidence=listed,
            source=source,
        )
    )


def _journal(report, cross, work):
    """Check where the paper was published.

    Arguments:
    report -- the Report to add to
    cross -- the Crossref record, or an empty dictionary
    work -- the OpenAlex work
    """
    source = (work.get("primary_location") or {}).get("source") or {}
    more = {"link": source.get("id", ""), "source": "OpenAlex"}
    posted = cross.get("type") == "posted-content"
    if work.get("type") == "preprint" or posted:
        report.findings.append(
            found("preprint", Level.CAUTION, source="OpenAlex")
        )
    if source.get("is_suspected_hijacked"):
        report.findings.append(found("hijacked", Level.SERIOUS, **more))
        return
    if source.get("type") != "journal":
        return
    lists = [
        say(f"journal_list.{k}")
        for k in ("is_core", "is_in_doaj")
        if source.get(k)
    ]
    if "dhet" in (source.get("listed_in") or []):
        lists.append(say("journal_list.dhet"))
    if lists:
        parts = {"lists": f" {say('word.and')} ".join(lists)}
        report.findings.append(
            found("journal_listed", Level.PASS, parts, **more)
        )
    elif source.get("is_core") is not None:
        report.findings.append(found("journal_unlisted", Level.NOTE, **more))


def _describe(report, cross, work):
    """Fill in the title, authors, year and journal.

    Arguments:
    report -- the Report to fill in
    cross -- the Crossref record, or an empty dictionary
    work -- the OpenAlex work, or an empty dictionary
    """
    title = work.get("display_name") or (cross.get("title") or [""])[0]
    report.title = clean(title) or report.doi or say("word.untitled")
    names = [
        (a.get("author") or {}).get("display_name", "")
        for a in work.get("authorships") or []
    ] or [
        f"{a.get('given', '')} {a.get('family', '')}".strip()
        for a in cross.get("author") or []
    ]
    report.authors = short_authors([n for n in names if n], 4)
    issued = (cross.get("issued") or {}).get("date-parts") or [[None]]
    year = work.get("publication_year") or (issued[0] or [None])[0]
    report.year = str(year or "")
    source = (work.get("primary_location") or {}).get("source") or {}
    journal = source.get("display_name")
    report.journal = clean(
        journal or (cross.get("container-title") or [""])[0]
    )


def short_authors(names, limit=3):
    """Return a list of authors that fits on one line.

    Arguments:
    names -- the authors' names
    limit -- how many to write out

    Returns:
    For example "A. Smith, B. Jones and 4 others", or "Authors not listed".
    """
    if not names:
        return say("word.no_authors")
    if len(names) <= limit:
        return ", ".join(names)
    more = len(names) - limit
    if more == 1:  # "and 1 others" is as long as the name itself
        return ", ".join(names)
    return say("word.others", names=", ".join(names[:limit]), n=more)


def check(sources, doi="", work=None, full_text="", watch=()):
    """Check one paper against the records and, if there is any, its text.

    Arguments:
    sources -- the online Sources
    doi -- the paper's DOI, or an empty text
    work -- what is already known from OpenAlex, or None
    full_text -- the text of the PDF, or an empty text
    watch -- the person's own (term, reason) pairs to look for

    Returns:
    A Report. A source that could not be reached is always reported, and
    never counts as a clean result.
    """
    now = datetime.now().astimezone()
    report = Report(doi=doi, checked=now.strftime("%Y-%m-%d %H:%M %z"))
    sources.log = report.requests
    cross, missed = None, {}
    if doi:
        try:
            cross = sources.crossref(doi)
        except NotFound:
            missed["Crossref"] = say("found.not_known", source="Crossref")
        except NetError as e:
            missed["Crossref"] = str(e)
        try:
            work = sources.work(doi)
        except NotFound:
            missed["OpenAlex"] = say("found.not_known", source="OpenAlex")
        except NetError as e:
            missed["OpenAlex"] = str(e)
    work = work or {}
    _describe(report, cross or {}, work)
    _standing(report, cross, work, missed)
    if work:
        _references(report, sources, work)
        _journal(report, cross or {}, work)
    elif doi:
        why = {"why": missed.get("OpenAlex", "")}
        report.findings.append(
            found("journal_unknown", Level.UNKNOWN, why, essential=True)
        )
    text = full_text or abstract_text(work)
    if text:
        report.text_scope = "full text" if full_text else "abstract"
        report.findings += scan(text, bool(full_text), watch)
    if not full_text:
        report.findings.append(found("no_full_text", Level.UNKNOWN))
    report.findings.sort(key=lambda f: (-f.level, f.kind != RECORD))
    return report
