"""MODEL: which number is printed on a page of a PDF.

The first page of a file is seldom page 1 of the work: an article can start
on page 1064, and a thesis has pages with Roman numbers first. A citation
needs the printed number. It is only given if the pages around it agree.
"""

import re

AROUND = 6  # how many pages before and after a page are looked at
AGREE = 3  # how many of them must give the same start
_ENDS = 3  # how many lines at the top and bottom can hold the number


def _offers(text):
    """Return the numbers that can be the page number.

    Arguments:
    text -- the text of one page

    Returns:
    A set of numbers, from the first and last lines.
    """
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    ends = lines[:_ENDS] + lines[-_ENDS:]
    # "26", "Smit 26", "1070 K. G. Buk", "Page 26 of 90", but not "3.26"
    found = re.findall(
        r"(?:^|(?<=\s))(\d{1,5})(?=\s|$)", "\n".join(e[:160] for e in ends)
    )
    return {int(n) for n in found}


def _from_range(whole, page, pages):
    """Work the number out from the pages of an article in its journal.

    Arguments:
    whole -- the pages as in a reference, such as "1064-1075"
    page -- the place of the page in the file, from 1
    pages -- how many pages the file has

    Returns:
    The number as text. It is empty if the file is longer or shorter than
    the article, because then it is not known where the article starts.
    """
    # "1064-1075", also with a longer dash
    m = re.fullmatch(r"(\d+)\s*[-\u2010-\u2015]\s*(\d+)", whole.strip())
    if not m or int(m[2]) - int(m[1]) + 1 != pages:
        return ""
    return str(int(m[1]) + page - 1)


def printed(text, page, whole=""):
    """Find the number that is printed on a page.

    Arguments:
    text -- the text of the PDF, with a form feed after each page
    page -- the place of the page in the file, from 1
    whole -- the pages of the article in its journal, if they are known

    Returns:
    The number as text, or an empty text if the pages do not agree.
    """
    pages = text.split("\f")
    if not pages[-1].strip():
        pages.pop()  # a form feed stands after the last page as well
    if not 0 < page <= len(pages):
        return ""
    known = _from_range(whole, page, len(pages))
    votes = {}
    first = max(1, page - AROUND)
    for i in range(first, min(len(pages), page + AROUND) + 1):
        for n in _offers(pages[i - 1]):
            votes.setdefault(n - i, set()).add(i)
    if not votes:
        return known
    ranked = sorted(votes.items(), key=lambda v: -len(v[1]))
    start, seen = ranked[0]
    second = len(ranked[1][1]) if len(ranked) > 1 else 0
    # A year in the running title is on every page, but does not count up.
    if len(seen) < AGREE or len(seen) <= second or page + start < 1:
        return known
    return str(page + start)
