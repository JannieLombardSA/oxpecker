"""MODEL: fetch free, legal copies of papers.

Nothing here goes around a paywall or a website's refusal.
"""

import re
import shutil
import subprocess
import time
from pathlib import Path

from . import documents, websites
from .net import NetError, get_bytes

# What came of a download. The words for each are in the language file.
SAVED, SCAN, ODD, REFUSED, REFUSED_KEY, NO_PDF, NOT_FREE = (
    "saved",
    "scan",
    "odd",
    "refused",
    "refused_key",  # refused, but a free OpenAlex key would help
    "no_pdf",
    "not_free",
)


def file_name(paper):
    """Return a file name a person can recognise.

    Arguments:
    paper -- the paper dictionary

    Returns:
    For example "Tatman 2000 Ranging behaviour and habitat usage.pdf".
    """
    author = (paper["authors"] or [""])[0].split()
    first = author[-1] if author else ""
    # Keep letters, digits, spaces and hyphens; the rest upsets some disks
    title = " ".join(re.sub(r"[^\w\s-]", " ", paper["title"]).split())
    name = f"{first} {paper['year']} {title[:90]}"
    return re.sub(r"[^\w -]", "", name).strip() + ".pdf"


def folder_name(topic):
    """Return a folder name for a topic.

    Arguments:
    topic -- what the person typed

    Returns:
    The topic without characters that are not allowed in names.
    """
    # "Lion/leopard: diet?" -> "Lion leopard diet"
    return " ".join(re.sub(r"[^\w\s-]", " ", topic).split())[:60]


def _places(paper, sources):
    """Give the addresses of free copies, best first.

    Arguments:
    paper -- the paper dictionary
    sources -- the online Sources

    Returns:
    A generator of addresses. Later ones are only looked up when needed.
    """
    yield from filter(websites.known, paper["pdfs"])
    if paper["doi"] and sources.email:
        try:
            found = sources.unpaywall(paper["doi"])
            yield from filter(websites.known, found)
        except NetError:
            pass  # one source less to try, the others may still work
    if paper["copy"] and sources.key:
        yield sources.with_key(paper["copy"])


def fetch(paper, folder, sources, get=get_bytes):
    """Save one paper.

    Arguments:
    paper -- the paper dictionary
    folder -- where to save it
    sources -- the online Sources
    get -- the function that downloads one address (tests replace it)

    Returns:
    (path, outcome, text): the file, or an empty text if none could be
    fetched; one of the outcomes above; and the text of the PDF.
    """
    target = Path(folder) / file_name(paper)
    if target.exists():
        return _judge(target, paper)
    tried = set()
    for address in _places(paper, sources):
        if address in tried:
            continue
        tried.add(address)
        try:
            data = get(address, sources.email)
        except NetError:
            continue
        # A PDF starts with "%PDF". Anything else is a web page or a sign-in
        # screen, not the paper.
        if b"%PDF" not in data[:1024]:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        part.write_bytes(data)
        part.replace(target)
        return _judge(target, paper)
    if paper["copy"] and not sources.key:
        return "", REFUSED_KEY, ""
    if tried:
        return "", REFUSED, ""
    return "", NO_PDF if paper["free"] else NOT_FREE, ""


def site_of(paper):
    """Return the website that has the free copy.

    Arguments:
    paper -- the paper dictionary

    Returns:
    For example "www.tandfonline.com", or an empty text.
    """
    places = map(websites.host_of, paper["pdfs"])
    return next(filter(None, places), "")


def new_pdfs(folder, since):
    """Return PDFs that were saved in a folder after a moment.

    Arguments:
    folder -- where the web browser saves files
    since -- the moment, in seconds as given by time.time()

    Returns:
    Paths, newest first. Files that are still growing are left out: a
    browser changes them up to the last second.
    """
    found = []
    for path in Path(folder).glob("*.[pP][dD][fF]"):
        try:
            facts = path.stat()
        except OSError:
            continue  # it was moved or renamed just now
        if since <= facts.st_mtime <= time.time() - 1 and facts.st_size:
            found.append((facts.st_mtime, path))
    return [path for _, path in sorted(found, reverse=True)]


def match(paths, papers, folder):
    """Find papers among PDFs, and copy each into the library's folder.

    Arguments:
    paths -- PDFs, for example from new_pdfs()
    papers -- the papers that are waited for
    folder -- where to put the copies; the first files stay where they are

    Returns:
    A generator of (paper, path of the copy, text).
    """
    left = list(papers)
    for path in paths:
        text = text_of(path)
        for paper in left:
            if text and documents.matches_title(text, paper["title"]):
                target = Path(folder) / file_name(paper)
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    shutil.copy2(path, target)
                left.remove(paper)
                yield paper, str(target), text
                break


def _judge(path, paper):
    """Look whether a file really is the paper.

    Arguments:
    path -- the PDF
    paper -- the paper dictionary

    Returns:
    (path, outcome, text), as in fetch().
    """
    text = text_of(path)
    if not text:
        return str(path), SCAN, ""
    if documents.matches_title(text, paper["title"]):
        return str(path), SAVED, text
    return str(path), ODD, ""


def text_of(path):
    """Read the text of a PDF without raising an error.

    Arguments:
    path -- the PDF

    Returns:
    The text, or an empty text if it can't be read.
    """
    try:
        return documents.read_text(path)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return ""
