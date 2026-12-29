"""MODEL: papers from Zenodo, the open research library run by CERN."""

import re
from urllib.parse import urlencode

from .checker import clean

API = "https://zenodo.org/api/records"
PAGE = 25  # the most Zenodo gives to visitors without an account
KINDS = {
    "article": "article",
    "preprint": "preprint",
    "conferencepaper": "article",
    "report": "report",
    "thesis": "dissertation",
    "workingpaper": "preprint",
}


def search(sources, query, page, year_from=None, by=""):
    """Ask Zenodo for papers.

    Arguments:
    sources -- the online Sources
    query -- the words with AND and OR
    page -- which part of the answer, from 1
    year_from -- the earliest year, or None
    by -- the surname of an author, or an empty text for everybody

    Returns:
    (records, total).
    """
    if by:
        name = by.replace('"', " ")
        query = f'creators.name:"{name}"' + (query and f" AND {query}")
    q = query + (
        f" AND publication_date:[{int(year_from)}-01-01 TO *]"
        if year_from
        else ""
    )
    url = (
        API
        + "?"
        + urlencode(
            {
                "q": q,
                "type": "publication",
                "size": PAGE,
                "page": page,
                "sort": "bestmatch",
            }
        )
    )
    sources.log.append(url)
    got = sources._fetch(url, sources.email)["hits"]
    return got["hits"], got["total"]


def to_work(rec):
    """Write a Zenodo record in the shape of an OpenAlex work.

    Arguments:
    rec -- the record

    Returns:
    A dictionary, or None if the record is not a paper.
    """
    m = rec.get("metadata") or {}
    kind = KINDS.get((m.get("resource_type") or {}).get("subtype"))
    title = clean(m.get("title"))
    if not kind or not title:
        return None
    text = clean(m.get("description"))
    if _bare(title) in _bare(
        text
    ):  # often only the reference written out, not an abstract
        text = "" if len(text) < len(title) + 400 else text
    doi = (m.get("doi") or rec.get("doi") or "").lower()
    pdfs = (
        [
            f["links"]["self"]
            for f in rec.get("files") or []
            if f.get("key", "").lower().endswith(".pdf")
            and (f.get("links") or {}).get("self")
        ]
        if m.get("access_right") == "open"
        else []
    )
    journal = m.get("journal") or {}
    first, _, last = (journal.get("pages") or "").partition("-")
    words = {}
    for i, w in enumerate(text.split()):
        words.setdefault(w, []).append(i)
    return {
        "id": f"zenodo:{rec.get('id')}",
        "doi": f"https://doi.org/{doi}" if doi else "",
        "display_name": title,
        "type": kind,
        "publication_year": (
            # "2014-04-30" -> 2014
            int(m["publication_date"][:4])
            if re.match(r"\d{4}", m.get("publication_date") or "")
            else None
        ),
        "abstract_inverted_index": words,
        "authorships": [
            {"author": {"display_name": _name(c.get("name") or "")}}
            for c in m.get("creators") or []
        ],
        "primary_location": {
            "source": {
                "display_name": journal.get("title") or "Zenodo",
                "type": "journal" if journal.get("title") else "repository",
            },
            "landing_page_url": (rec.get("links") or {}).get("self_html")
            or "",
        },
        "locations": [{"is_oa": True, "pdf_url": u} for u in pdfs],
        "open_access": {"is_oa": bool(pdfs)},
        "biblio": {
            "volume": journal.get("volume"),
            "issue": journal.get("issue"),
            "first_page": first,
            "last_page": last,
        },
        "own_upload": doi.startswith("10.5281/zenodo")
        and not journal.get("title"),
    }


def _bare(s):
    """Return a text as small letters and digits only.

    Arguments:
    s -- the text
    """
    # "Black rhino, 2nd ed." -> "blackrhino2nded"
    return re.sub(r"\W+", "", s.lower())


def _name(s):
    """Return "Stringer, Andrew P." as "Andrew P. Stringer".

    Arguments:
    s -- the name
    """
    last, comma, first = s.partition(",")
    return f"{first.strip()} {last.strip()}" if comma else s
