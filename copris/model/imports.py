"""MODEL: read reference lists exported by other databases.

Scopus, Web of Science, Sabinet and Zotero can all export RIS, BibTeX or
CSV. This turns any of them into the app's own paper dictionaries.
"""

import csv
import io
import re
from pathlib import Path
from urllib.parse import unquote

from .documents import find_dois
from .review import basic_paper
from .words import say

# RIS tags -> our names. "TI  - Black rhino diet"
_RIS = {
    "TI": "title",
    "T1": "title",
    "AB": "abstract",
    "N2": "abstract",
    "PY": "year",
    "Y1": "year",
    "JO": "journal",
    "JF": "journal",
    "T2": "journal",
    "DO": "doi",
    "UR": "page",
    "VL": "volume",
    "IS": "issue",
    "SP": "first",
    "EP": "last",
    "L1": "file",
    "PB": "publisher",
}
# The kind of document in a RIS file -> our names. Any other is "other".
_RIS_KINDS = {
    "JOUR": "article",
    "JFULL": "article",
    "MGZN": "article",
    "THES": "dissertation",
    "RPRT": "report",
    "GOVDOC": "report",
    "BOOK": "book",
    "EDBOOK": "book",
    "CHAP": "book-chapter",
    "ECHAP": "book-chapter",
    "CONF": "conference-paper",
    "CPAPER": "conference-paper",
    "UNPB": "preprint",
}
# Words in the "type" of a CSV or BibTeX file -> our names. The first that is
# found counts: "Book Chapter" is a chapter, "Review Article" an article.
_KIND_WORDS = (
    ("chapter", "book-chapter"),
    ("inbook", "book-chapter"),
    ("incollection", "book-chapter"),
    ("book", "book"),
    ("thesis", "dissertation"),
    ("dissertation", "dissertation"),
    ("guideline", "guideline"),
    ("report", "report"),
    ("proceeding", "conference-paper"),
    ("conference", "conference-paper"),
    ("article", "article"),
    ("review", "article"),
    ("journal", "article"),
)
# Column headings in CSV files -> our names, all in small letters
_CSV = {
    "title": "title",
    "article title": "title",
    "abstract": "abstract",
    "year": "year",
    "publication year": "year",
    "source title": "journal",
    "journal": "journal",
    "doi": "doi",
    "link": "page",
    "authors": "authors",
    "author full names": "authors",
    "publisher": "publisher",
    "type": "type",
    "document type": "type",
}


def _kind(text):
    """Return our name for a kind of document.

    Arguments:
    text -- as a CSV or BibTeX file calls it, for example "Article"

    Returns:
    Our name, "other", or an empty text if the file does not say it.
    """
    low = text.strip().lower()
    known = (kind for word, kind in _KIND_WORDS if word in low)
    return next(known, "other" if low else "")


def _paper(fields, name):
    """Make a paper from the fields of one record.

    Arguments:
    fields -- our names and their values
    name -- where the record came from

    Returns:
    A paper dictionary, or None if the record has no title.
    """
    title = " ".join(fields.get("title", "").split())
    if not title:
        return None
    paper = basic_paper({"display_name": title})
    for k in ("abstract", "journal", "page", "volume", "issue"):
        paper[k] = " ".join(fields.get(k, "").split())
    # A report has no journal, but it does have a publisher.
    paper["journal"] = paper["journal"] or fields.get("publisher", "").strip()
    paper["type"] = fields.get("type", "")
    paper["first"], paper["last"] = fields.get("first", ""), fields.get(
        "last", ""
    )
    dois = find_dois(fields.get("doi", "") + " " + fields.get("page", ""))
    paper["doi"] = dois[0] if dois else ""
    # "2016/05/01" -> 2016
    year = re.search(r"\b(1[89]|20)\d\d\b", fields.get("year", ""))
    paper["year"] = int(year.group(0)) if year else ""
    paper["authors"] = [
        " ".join(a.split()) for a in fields.get("authors", []) if a.strip()
    ]
    paper["sources"] = [name]
    if fields.get("file"):
        paper["file"] = fields["file"]
    paper["id"] = paper["doi"] or f"{name}:{title.lower()}"
    return paper


def pdf_of(paper, folder):
    """Find the PDF that a list has for a paper, as Zotero writes it.

    Arguments:
    paper -- from read()
    folder -- the folder of the list

    Returns:
    The Path, or None if there is no such file on this computer.
    """
    # "Full Text:files/12/Smit.pdf:application/pdf" -> "files/12/Smit.pdf"
    for part in re.split(r";|(?<!^[A-Za-z]):(?![\\/])", paper.get("file", "")):
        name = unquote(part.strip().removeprefix("file://"))
        if name.lower().endswith(".pdf") and (Path(folder) / name).is_file():
            return Path(folder) / name  # a full path stays as it is
    return None


def _read_ris(text):
    """Split a RIS file into records.

    Arguments:
    text -- the file

    Returns:
    A list of field dictionaries.
    """
    records, now = [], {}
    for line in text.splitlines():
        # "AU  - Smith, John" -> "AU", "Smith, John"
        m = re.match(r"^([A-Z][A-Z0-9])  - ?(.*)$", line)
        if not m:
            continue
        tag, value = m.groups()
        if tag == "ER":
            records.append(now)
            now = {}
        elif tag == "TY":
            now["type"] = _RIS_KINDS.get(value.strip().upper(), "other")
        elif tag in ("AU", "A1"):
            now.setdefault("authors", []).append(value)
        elif tag in _RIS:
            now.setdefault(_RIS[tag], value)
    return records + ([now] if now else [])


def _read_bib(text):
    """Split a BibTeX file into records.

    Arguments:
    text -- the file

    Returns:
    A list of field dictionaries.
    """
    records = []
    # Each record starts with "@article{key,"
    parts = re.split(r"(?m)^\s*@(\w+)\s*\{", text)[1:]
    for kind, part in zip(parts[::2], parts[1::2]):
        fields = {}
        # "title = {Black {Rhino} diet}," or "year = 2016,"
        pattern = (
            r"(?ms)^\s*(\w+)\s*=\s*" r"(?:\{(.*?)\}|\"(.*?)\"|(\w+))\s*,?\s*$"
        )
        for m in re.finditer(pattern, part):
            value = m.group(2) or m.group(3) or m.group(4) or ""
            fields[m.group(1).lower()] = value.translate(
                {ord(c): None for c in "{}"}
            )
        fields["authors"] = fields.pop("author", "").split(" and ")
        # A thesis names its school, and a report its institution.
        places = ("publisher", "booktitle", "school", "institution")
        fields["publisher"] = next(
            (fields[p] for p in places if fields.get(p)), ""
        )
        fields["type"] = _kind(kind)
        records.append(fields)
    return records


def _read_csv(text):
    """Split a CSV file into records.

    Arguments:
    text -- the file

    Returns:
    A list of field dictionaries.
    """
    records = []
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        fields = {}
        for heading, value in row.items():
            name = _CSV.get((heading or "").strip().lower())
            if name and value and name not in fields:
                fields[name] = value
        # Scopus separates authors with ";", some others with ","
        names = fields.get("authors", "")
        fields["authors"] = names.split(";" if ";" in names else ",")
        fields["type"] = _kind(fields.get("type", ""))
        records.append(fields)
    return records


def read(path, name):
    """Read a reference list.

    Arguments:
    path -- a .ris, .bib or .csv file
    name -- the database it came from, as the person calls it

    Returns:
    A list of paper dictionaries.
    """
    path = Path(path)
    readers = {".ris": _read_ris, ".bib": _read_bib, ".csv": _read_csv}
    reader = readers.get(path.suffix.lower())
    if reader is None:
        raise ValueError(say("import.wrong_kind"))
    records = reader(path.read_text("utf-8", "replace"))
    papers = [p for p in (_paper(r, name) for r in records) if p]
    if not papers:
        raise ValueError(say("import.nothing"))
    return papers
