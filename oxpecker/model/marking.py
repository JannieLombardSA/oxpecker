"""MODEL: highlighting text on the pages as they were printed.

The place of every word is read from the PDF once. After that, finding what
the mouse has passed takes no time, and it can run on over several pages.

A word is named by (page, number), both from 0, in reading order. Places are
in points (1/72 inch) from the top left corner of the page.
"""

from bisect import bisect_right
from dataclasses import dataclass

NEAR = 400  # letters on each side that show what a text is about
# To the side of a line the mouse still means that line. So a distance up or
# down counts more than one to the side.
UPRIGHT = 8


@dataclass(slots=True)
class Word:
    """One printed word."""

    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    line: int  # words with one number stand on one line
    running: bool = False  # in the running title, or the page number


class Marking:
    """The words of a paper, and what is highlighted."""

    def __init__(self, pages=()):
        """Start with nothing highlighted.

        Arguments:
        pages -- for each page, its Word objects in reading order
        """
        self.pages = list(pages)
        self.start = self.end = None  # the first and last word

    def nearest(self, page, x, y):
        """Find the word that the mouse is on, or closest to.

        Arguments:
        page -- the page, from 0
        x, y -- the place on it

        Returns:
        (page, number), or None if the page has no words.
        """
        if not 0 <= page < len(self.pages) or not self.pages[page]:
            return None
        best, least = 0, float("inf")
        for i, w in enumerate(self.pages[page]):
            aside = max(w.x0 - x, 0, x - w.x1)
            away = aside + UPRIGHT * max(w.y0 - y, 0, y - w.y1)
            if away < least:
                best, least = i, away
        return page, best

    def mark(self, one, other):
        """Highlight from one word to another, whichever comes first.

        Arguments:
        one, other -- words as (page, number), or None for nothing

        Returns:
        True if something else is highlighted now than before.
        """
        before = self.start, self.end
        if one is None or other is None:
            self.start = self.end = None
        else:
            self.start, self.end = sorted((one, other))
        return before != (self.start, self.end)

    def _part(self, page):
        """Return the highlighted words on a page.

        Arguments:
        page -- the page, from 0
        """
        if self.start is None or not self.start[0] <= page <= self.end[0]:
            return []
        first = self.start[1] if page == self.start[0] else 0
        last = self.end[1] + 1 if page == self.end[0] else None
        return self.pages[page][first:last]

    def boxes(self, page):
        """Return where to colour a page: one box for each line.

        Arguments:
        page -- the page, from 0

        Returns:
        A list of (x0, y0, x1, y1).
        """
        lines = {}
        for w in self._part(page):
            x0, y0, x1, y1 = lines.get(w.line, (w.x0, w.y0, w.x1, w.y1))
            lines[w.line] = (
                min(x0, w.x0),
                min(y0, w.y0),
                max(x1, w.x1),
                max(y1, w.y1),
            )
        return list(lines.values())

    def text(self):
        """Return the highlighted text.

        Over several pages, the running titles and page numbers in between
        are left out. They are not part of the sentence.
        """
        if self.start is None:
            return ""
        pages = range(self.start[0], self.end[0] + 1)
        words = [w for page in pages for w in self._part(page)]
        if len(pages) > 1:
            words = [w for w in words if not w.running]
        return " ".join(w.text for w in words)

    def around(self):
        """Return the highlighted text with some of the text around it."""
        if self.start is None:
            return ""
        first, last = self.start[0], self.end[0]
        words, starts, size = [], [], 0
        for page in range(first, last + 1):
            for w in self.pages[page]:
                starts.append(size)
                words.append(w.text)
                size += len(w.text) + 1
        ahead = sum(len(self.pages[p]) for p in range(first, last))
        low = starts[self.start[1]] - NEAR
        high = starts[ahead + self.end[1]] + NEAR
        return " ".join(
            words[bisect_right(starts, low) : bisect_right(starts, high)]
        )
