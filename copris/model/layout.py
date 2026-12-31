"""MODEL: find out how the pages of a PDF are built up.

A PDF only says where each letter stands. This works out what the letters
are: the title, headings, paragraphs in one or two columns, captions, and the
places where there is a figure or a table. The easy-reading view is made from
that. Figures and tables are cut out of the page as pictures, so they look
exactly as printed.

All places on a page are in points (1/72 inch) from its top left corner.
"""

import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from html import escape, unescape
from unicodedata import normalize

from .documents import tidy_symbols
from .marking import Word
from .system import QUIET, program

# pdftohtml counts in pixels, 1.5 for each point
SCALE = 1.5
DOTS = 36  # dots per inch at which a page is searched for ink
DOT = 72 / DOTS  # points for each dot
PAPER = 225  # shades above this (of 255) are paper, not ink
BAR = 12  # points; smaller loose spots are not the bars of a graph
GAP = 14  # points between parts that still belong to one picture
SMALLEST = (60, 34)  # width and height of a picture, in points
NUMBER_MARGIN = 0.16  # the same for a page number, which can stand higher
MARGIN = 0.09  # part of the page at the top and bottom with its running title

# "Figure 2.", "Fig. 3", "TABLE 1. -", "Box 1", also in some other languages
_CAPTION = re.compile(
    r"^(?:(?P<table>table|tabel|tableau|tabla)|fig\s?ure|fig|gambar|figura|box"
    r"|plate|map|plaat|figuur)s?\.?\s*(?:\d{1,2}|[IVX]+)\b"
    r"\s*[.:|\u2014\u2013-]?",
    re.I,
)
# "3.", "2.1 Study area"
_NUMBERED = re.compile(r"^(?:\d{1,2}\.)+\d{0,2}\s+[A-Z]")
_KNOWN_HEAD = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:abstract|summary|r[\u00e9e]sum[\u00e9e]"
    r"|introduction|background|(?:materials?|study area) and methods?"
    r"|methods?|methodology|study (?:area|site)s?|data (?:analysis|collection)"
    r"|results?(?: and discussion)?|discussion|conclusions?"
    r"|management implications|acknowledge?ments?|references"
    r"|literature cited|supporting information)\s*:?$",
    re.I,
)
# "Smit GN. 1989", "van der Waal, C.", "[12] A. Smith": an entry begins
_ENTRY = re.compile(
    r"^(?:\[?\d{1,3}[.\]]\s+|(?:(?:van|von|de|du|der|den|le|la)\s+)*"
    r"[A-Z\u00c0-\u00de][\w\u2019'-]+(?:\s[A-Z][\w\u2019'-]+)?,?"
    r"\s(?:[A-Z]{1,4}\b|(?:[A-Z]\.[ -]?)+))"
)
# An item of a list: "\u2022 Grewia flava", "1. Each plot was", "(a) height"
_ITEM = re.compile(
    r"^(?:[\u2022\u25cf\u25aa\uf0b7]|\d{1,2}[.)]|\([a-z\d]\))\s+\S"
)
# Only the number or dot of an item
_MARK = re.compile(
    r"(?:[\u2022\u25cf\u25aa\uf0b7\u2013-]|\d{1,2}[.)]|\([a-z\d]\))"
)
# "12", "- 12 -", "xiv", "Page 3 of 84" and nothing else on the line
_PAGE_NUMBER = re.compile(
    r"^(?:page\s+)?[-\u2013\u2014|\s]*(?:\d{1,4}|[ivxlc]{1,7})"
    r"(?:\s*(?:of|/)\s*\d{1,4})?[-\u2013\u2014|\s]*$",
    re.I,
)
# Pages that websites put in front of a paper
_COVER = re.compile(
    r"To cite this (?:article|version)|Your use of the JSTOR archive"
    r"|View Crossmark data|HAL is a multi-disciplinary",
    re.I,
)
_ENDS = re.compile(r"[.!?:;][\"'\u2019\u201d)\]]*$")  # the end of a sentence


@dataclass
class Line:
    """One printed line."""

    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    block: int  # lines with one number were printed close together
    html: str = ""
    size: float = 0.0  # of the letters, in points
    bold: bool = False
    italic: bool = False

    @property
    def width(self):
        """Return how long the line is."""
        return self.x1 - self.x0


@dataclass
class Block:
    """One part of the paper."""

    kind: str  # "title", "head", "sub", "text", "small", "caption", "picture"
    page: int  # from 1
    html: str = ""
    text: str = ""
    box: tuple = field(default=())  # x0, y0, x1, y1


def _run(name, *command):
    """Run a program from poppler-utils.

    Arguments:
    name -- its name
    command -- its arguments

    Returns:
    What it writes, as bytes. Empty if it fails.
    """
    try:
        done = subprocess.run(
            [program(name) or name, *command],
            capture_output=True,
            timeout=120,
            check=False,
            **QUIET,
        )
    except (OSError, subprocess.TimeoutExpired):
        return b""
    return done.stdout


# ---- reading the lines ----
def _lines(path):
    """Read every line with its place, in reading order.

    Arguments:
    path -- the PDF

    Returns:
    A list with, for each page, (width, height, list of Line).
    """
    raw = _run("pdftotext", "-bbox-layout", str(path), "-").decode(
        "utf-8", "replace"
    )
    pages, block = [], 0
    # <page width="..">, <block ..>, <line xMin="..">, <word ..>text</word>
    parts = re.compile(
        r'<page width="([\d.]+)" height="([\d.]+)"|(<block)'
        r'|<line xMin="(-?[\d.]+)" yMin="(-?[\d.]+)" xMax="(-?[\d.]+)" '
        r'yMax="(-?[\d.]+)"|<word [^>]*>(.*?)</word>',
        re.S,
    )
    for m in parts.finditer(raw):
        if m[1]:
            pages.append((float(m[1]), float(m[2]), []))
        elif m[3]:
            block += 1
        elif m[4] and pages:
            place = [float(m[i]) for i in (4, 5, 6, 7)]
            pages[-1][2].append(Line(*place, "", block))
        elif m[8] is not None and pages and pages[-1][2]:
            line = pages[-1][2][-1]
            line.text = f"{line.text} {_readable(unescape(m[8]))}".strip()
    return pages


def words(path):
    """Read every word with its place, to highlight text.

    Arguments:
    path -- the PDF

    Returns:
    For each page, a list of Word in reading order.
    """
    # The crop box is the part of the page that a reader shows.
    raw = _run("pdftotext", "-bbox-layout", "-cropbox", str(path), "-")
    pages, sheets = [], []  # words, and lines as _lines() gives them
    # <page width="..">, <line ..>, or
    # <word xMin=".." yMin=".." xMax=".." yMax="..">text</word>
    parts = re.compile(
        r'<page width="([\d.]+)" height="([\d.]+)"|(<line)'
        r'|<word xMin="(-?[\d.]+)" yMin="(-?[\d.]+)" xMax="(-?[\d.]+)" '
        r'yMax="(-?[\d.]+)">(.*?)</word>',
        re.S,
    )
    for m in parts.finditer(raw.decode("utf-8", "replace")):
        if m[1]:
            pages.append([])
            sheets.append((float(m[1]), float(m[2]), []))
        elif m[3] and sheets:
            sheets[-1][2].append(Line(1e6, 1e6, 0, 0, "", 0))
        elif m[4] and sheets and sheets[-1][2]:
            lines = sheets[-1][2]
            place = [float(m[i]) for i in (4, 5, 6, 7)]
            text = _readable(unescape(m[8]))
            pages[-1].append(Word(*place, text, len(lines) - 1))
            line = lines[-1]
            line.text = f"{line.text} {text}".strip()
            line.y0, line.y1 = min(line.y0, place[1]), max(line.y1, place[3])
    titles = _running_titles(sheets) - {""}
    for found, (_, high, lines) in zip(pages, sheets):
        extra = {
            i
            for i, x in enumerate(lines)
            if _in_margin(x, high) and _no_numbers(x.text) in titles
        }
        extra |= _page_numbers(lines, high, extra)
        for w in found:
            w.running = w.line in extra
    return pages


def _page_numbers(lines, high, titles):
    """Find the page number: a number alone, above or below all text.

    Arguments:
    lines -- the lines of the page
    high -- the height of the page
    titles -- the places of its running titles in the list

    Returns:
    The places of such lines in the list.
    """
    maybe = {
        i
        for i, x in enumerate(lines)
        if _PAGE_NUMBER.match(x.text)
        and not NUMBER_MARGIN * high
        < (x.y0 + x.y1) / 2
        < (1 - NUMBER_MARGIN) * high
    }
    text = [
        x
        for i, x in enumerate(lines)
        if x.text and i not in maybe and i not in titles
    ]
    if not text:
        return maybe
    top, bottom = min(x.y0 for x in text), max(x.y1 for x in text)
    return {i for i in maybe if lines[i].y1 <= top or lines[i].y0 >= bottom}


def _readable(text):
    """Repair signs that a PDF names wrongly.

    Arguments:
    text -- a part of the text, or HTML

    Returns:
    The text. A sign nobody can know becomes U+FFFD, and is not guessed.
    """
    text = tidy_symbols(text)
    # Printers join "ff", "fi" and "fl" into one sign. Nobody can search it.
    text = re.sub(r"[\ufb00-\ufb06]", lambda m: normalize("NFKC", m[0]), text)
    # Some journals print "0.93" with a raised dot, under a code of its own.
    text = re.sub(r"(?<=\d)[\x01-\x06](?=\d)", "\u00b7", text)
    return re.sub(r"[\x00-\x08\x0e-\x1f\ue000-\uf8ff]", "\ufffd", text)


def _styles(path, pages):
    """Note the size and the bold and italic parts of every line.

    Arguments:
    path -- the PDF
    pages -- from _lines(); the lines are filled in
    """
    raw = _run("pdftohtml", "-xml", "-i", "-stdout", str(path)).decode(
        "utf-8", "replace"
    )
    sizes = {
        m[1]: int(m[2]) / SCALE
        for m in re.finditer(r'<fontspec id="(\d+)" size="(-?\d+)"', raw)
    }
    # <text top="90" left="54" width="210" ...>Some <b>words</b></text>
    piece = re.compile(
        r'<text top="(-?\d+)" left="(-?\d+)" width="(-?\d+)" '
        r'height="(-?\d+)" font="(\d+)">(.*?)</text>',
        re.S,
    )
    for (_, _, lines), page in zip(pages, raw.split("<page ")[1:]):
        pieces = []
        for m in piece.finditer(page):
            top, left, width, height = (int(m[i]) / SCALE for i in range(1, 5))
            # Links are left out: they lead away from the paper.
            inner = _readable(re.sub(r"</?a\b[^>]*>", "", m[6]))
            pieces.append((top + height / 2, left, width, sizes[m[5]], inner))
        for line in lines:
            _style(line, pieces)


def _style(line, pieces):
    """Fill in how one line is printed.

    Arguments:
    line -- the Line
    pieces -- (middle, left, width, size, html) of the texts on its page
    """
    mine = sorted(
        (
            p
            for p in pieces
            if line.y0 - 1 <= p[0] <= line.y1 + 1
            and p[1] < line.x1 - 1
            and p[1] + p[2] > line.x0 + 1
        ),
        key=lambda p: p[1],
    )
    line.html, line.size = escape(line.text), line.y1 - line.y0
    if not mine:
        return
    letters = Counter()
    for p in mine:
        # "<b>" and "</b>" are not letters
        plain = unescape(re.sub(r"<[^>]+>", "", p[4])).strip()
        letters[p[3]] += len(plain)
        letters["b"] += len(plain) * ("<b>" in p[4])
        letters["i"] += len(plain) * ("<i>" in p[4])
    bold, italic = letters.pop("b"), letters.pop("i")
    total = sum(letters.values()) or 1
    line.size = letters.most_common(1)[0][0]
    line.bold, line.italic = bold > 0.8 * total, italic > 0.8 * total
    made = ""
    for p in mine:
        inner = p[4]
        if p[3] < 0.8 * line.size and re.fullmatch(
            r"(?:<[bi]>)*[\d,*\u2020a-e\u2013 +-]{1,6}(?:</[bi]>)*", inner
        ):
            inner = f"<sup>{inner}</sup>"  # "10" and a small, raised "3"
        made += inner
    # The two programs can cut a page differently. Only trust the version
    # with bold and italic if it says the same.
    if _bare(re.sub(r"<[^>]+>", "", made)) == _bare(line.text):
        line.html = _with_spaces(line.text, made)


def _bare(text):
    """Return a text without spaces.

    Arguments:
    text -- plain text, or HTML without tags
    """
    # Any white space
    return re.sub(r"\s+", "", unescape(text))


def _with_spaces(text, html):
    """Put the spaces of the plain text into the version with bold.

    Arguments:
    text -- "Diceros bicornis in"
    html -- "<i>Diceros bicornis</i>in"

    Returns:
    "<i>Diceros bicornis</i> in"
    """
    # A tag, a sign such as &amp;, or one letter
    parts = re.findall(r"<[^>]+>|&[#\w]+;|.", html, re.S)
    out, at = [], 0
    for part in parts:
        if part.startswith("<") and len(part) > 1:
            out.append(part)
            continue
        if part.isspace():
            continue
        gap = at < len(text) and text[at].isspace()
        while at < len(text) and text[at].isspace():
            at += 1
        if gap:
            # A space goes before a tag that opens, not inside it.
            i = len(out)
            while i and re.fullmatch(r"<(?!/)[^>]+>", out[i - 1]):
                i -= 1
            out.insert(i, " ")
        out.append(part)
        at += len(unescape(part))
    return "".join(out)


# ---- what is not text ----
def _ink(path, number):
    """Make a small picture of a page.

    Arguments:
    path -- the PDF
    number -- the page, from 1

    Returns:
    (width, height, rows): for each row, one byte for each dot, 1 for ink.
    """
    data = _run(
        "pdftoppm", "-r", str(DOTS), "-gray", "-f", str(number), "-l",
        str(number), str(path),
    )  # fmt: skip
    # "P5\n298 421\n255\n" and then one byte for each dot
    m = re.match(rb"P5\s+(\d+)\s+(\d+)\s+\d+\s", data)
    if not m:
        return 0, 0, []
    wide, high = int(m[1]), int(m[2])
    table = bytes(int(shade <= PAPER) for shade in range(256))
    dots = data[m.end() :].translate(table)
    rows = [bytearray(dots[y * wide : (y + 1) * wide]) for y in range(high)]
    return wide, high, rows


def _is_large(box):
    """Return True if a box is large enough for a figure.

    Arguments:
    box -- the box
    """
    wide, high = box[2] - box[0], box[3] - box[1]
    return wide >= SMALLEST[0] and high >= SMALLEST[1]


def _wipe(rows, box, grow=1):
    """Take the ink away in a part of the page.

    Arguments:
    rows -- from _ink()
    box -- the part, in points
    grow -- dots to take away around it
    """
    x0, y0, x1, y1 = box
    left = max(0, int(x0 / DOT) - grow)
    right = int(x1 / DOT) + 1 + grow
    for row in rows[max(0, int(y0 / DOT) - grow) : int(y1 / DOT) + 1 + grow]:
        row[left:right] = bytes(len(row[left:right]))


def _patches(rows):
    """Find the places with ink that belong together.

    Arguments:
    rows -- from _ink(), without the running text

    Returns:
    A list of boxes in points.
    """
    boxes = []
    for y, row in enumerate(rows):
        x = row.find(1)
        while x >= 0:
            end = x
            while end + 1 < len(row) and any(row[end + 1 : end + 4]):
                end += 1
            boxes.append([x * DOT, y * DOT, (end + 1) * DOT, (y + 1) * DOT])
            x = row.find(1, end + 1)
    return _merge(boxes, GAP / 2)


def _merge(boxes, gap):
    """Join boxes that lie close together.

    Arguments:
    boxes -- lists of x0, y0, x1, y1
    gap -- how far apart they may be

    Returns:
    The boxes that are left.
    """
    done = []
    for box in sorted(boxes, key=lambda b: (b[1], b[0])):
        while True:
            near = next((d for d in done if _near(d, box, gap)), None)
            if near is None:
                break
            done.remove(near)
            box = [
                min(near[0], box[0]),
                min(near[1], box[1]),
                max(near[2], box[2]),
                max(near[3], box[3]),
            ]
        done.append(box)
    return done


def _near(a, b, gap):
    """Return True if two boxes touch, or almost.

    Arguments:
    a, b -- boxes
    gap -- how far apart they may be
    """
    return (
        a[0] - gap <= b[2]
        and b[0] - gap <= a[2]
        and a[1] - gap <= b[3]
        and b[1] - gap <= a[3]
    )


def _inside(line, box, slack=2):
    """Return True if the middle of a line lies in a box.

    Arguments:
    line -- a Line
    box -- the box
    slack -- points it may lie outside
    """
    x, y = (line.x0 + line.x1) / 2, (line.y0 + line.y1) / 2
    return (
        box[0] - slack <= x <= box[2] + slack
        and box[1] - slack <= y <= box[3] + slack
    )


class _Page:
    """One page while it is being worked out."""

    def __init__(self, number, size, lines, body):
        """Sort the lines into running text and the rest.

        Arguments:
        number -- the page, from 1
        size -- (width, height)
        lines -- its lines, without running titles
        body -- the size of ordinary letters in this paper
        """
        self.number, self.size, self.lines = number, size, lines
        self.body = body
        self.column = self._column_width()
        self.captions = [x for x in lines if self._is_caption(x)]
        self.pictures = []
        self.listing = False  # True where the list of references is

    def _column_width(self):
        """Return how wide a column of ordinary text is on this page."""
        widths = Counter()
        for line in self.lines:
            if abs(line.size - self.body) <= 1 and len(line.text) > 25:
                widths[round(line.width / 8)] += 1
        if not widths:
            return self.size[0] * 0.8
        most = max(widths.values())
        # The widest one that is common: short last lines do not count.
        return 8 * max(w for w, n in widths.items() if n >= most * 0.4)

    def _is_caption(self, line):
        """Return True if a line opens the caption of a figure or table.

        Arguments:
        line -- the Line
        """
        m = _CAPTION.match(line.text)
        if not m:
            return False
        above = [
            x
            for x in self.lines
            if x is not line
            and 0 <= line.y0 - x.y1 < 0.45 * self.body
            and x.x0 < line.x1
            and x.x1 > line.x0
            and abs(x.size - line.size) < 0.6
        ]
        # In "as shown in\nFigure 2 the ..." the line above runs straight on.
        runs_on = above and not _ENDS.search(above[0].text)
        stop = line.text[m.end() - 1 : m.end()] in ".:|\u2014\u2013-"
        return not runs_on and (stop or not above)

    def is_running(self, line):
        """Return True if a line is part of ordinary text.

        Arguments:
        line -- the Line
        """
        return (
            line.width > 0.72 * self.column
            and len(line.text) > 24
            and abs(line.size - self.body) <= 2.2
            and _letters(line.text) > 0.62
        )

    def find_pictures(self, path):
        """Find the figures and tables.

        Arguments:
        path -- the PDF
        """
        _, _, rows = _ink(path, self.number)
        rules = _rules(rows)
        tables = []
        for line in self.captions:
            if _CAPTION.match(line.text)["table"]:
                box = self._table(line, rules)
                if box:
                    tables.append(box)
        for line in self.lines:
            _wipe(rows, (line.x0, line.y0, line.x1, line.y1))
        for box in tables:
            _wipe(rows, box, 3)
        patches = _patches(rows)
        large = [b for b in patches if _is_large(b)]
        # The bars of a graph can stand loose. Together they are large.
        loose = [
            b
            for b in patches
            if b not in large and min(b[2] - b[0], b[3] - b[1]) >= BAR
        ]
        large += [b for b in self._parts_joined(loose) if _is_large(b)]
        found = [self._with_labels(b) for b in large]
        found = self._parts_joined(_merge(found, 2))
        found = [self._trimmed(b) for b in found if not self._is_frame(b)]
        self.pictures = [("figure", tuple(b)) for b in found]
        self.pictures += [("table", tuple(b)) for b in tables]

    def _parts_joined(self, boxes):
        """Join the parts of one figure, such as (a) and (b).

        Arguments:
        boxes -- the figures

        Returns:
        The boxes that are left.
        """
        for a in boxes:
            for b in boxes:
                if a is b or not _near(a, b, 45):
                    continue
                both = _merge([a, b], 45)[0]
                if not any(
                    self.is_running(x) and _inside(x, both, 0)
                    for x in self.lines
                ) and not any(_inside(c, both, 0) for c in self.captions):
                    rest = [x for x in boxes if x is not a and x is not b]
                    return self._parts_joined(rest + [both])
        return boxes

    def _trimmed(self, box):
        """Leave out lines of text that just reach into a figure.

        Arguments:
        box -- the figure

        Returns:
        The box, without a line of text at its top or bottom.
        """
        x0, y0, x1, y1 = box
        for line in self.lines:
            if not self.is_running(line) or line.x0 > x1 or line.x1 < x0:
                continue
            if line.y0 - 2 <= y0 < line.y1:
                y0 = line.y1
            if line.y0 < y1 <= line.y1 + 2:
                y1 = line.y0
        return [x0, y0, x1, y1]

    def _is_frame(self, box):
        """Return True if a box is only a line around the whole page.

        Arguments:
        box -- the box
        """
        area = (box[2] - box[0]) * (box[3] - box[1])
        return area > 0.85 * self.size[0] * self.size[1]

    def _with_labels(self, box):
        """Make a figure larger, so that the words along its sides fit.

        Arguments:
        box -- the ink of the figure

        Returns:
        The larger box.
        """
        box = list(box)
        for _ in range(3):  # a label can stand next to another label
            for line in self.lines:
                if line in self.captions or self.is_running(line):
                    continue
                if line.width > 0.8 * self.column and len(line.text) > 40:
                    continue
                place = [line.x0, line.y0, line.x1, line.y1]
                if self._after_caption(line):
                    continue
                if _near(box, place, 9) and line.size <= self.body + 1:
                    box = _merge([box, place], 9)[0]
        return box

    def _after_caption(self, line):
        """Return True if a line belongs to a caption that began above it.

        Arguments:
        line -- the Line
        """
        return any(
            c.block == line.block and c.y0 <= line.y0 for c in self.captions
        )

    def _table(self, caption, rules):
        """Work out where a table is, from its caption and its rules.

        Arguments:
        caption -- the first line of the caption
        rules -- long horizontal lines on the page

        Returns:
        A box, or None if there is no table under the caption.
        """
        under = sorted(
            r
            for r in rules
            if r[0] > caption.y0
            and r[1] < caption.x1 + self.column
            and r[2] > caption.x0 - 6
        )
        # The next caption ends the table.
        stop = min(
            (
                c.y0
                for c in self.captions
                if c.y0 > caption.y1
                and c.x0 < caption.x1
                and c.x1 > caption.x0
            ),
            default=self.size[1],
        )
        first = last = None
        left, right = caption.x0, caption.x1
        for y, x0, x1 in under:
            if y > stop or y > 0.97 * self.size[1]:
                break
            if first is None:
                if y - caption.y0 > 120:
                    return None
                first = last = y
                left, right = min(left, x0), max(right, x1)
                left, right = x0, x1
                continue
            if x0 < left - 40 or x1 > right + 40:
                continue  # wider than the table: a line across the page
            between = [
                x
                for x in self.lines
                if last < x.y0 < y
                and x.x0 < right
                and x.x1 > left
                and self.is_running(x)
            ]
            if len(between) > 2 and self._flows(between):
                break
            if y - last > 20 and not any(
                last < x.y0 < y and x.x0 < right and x.x1 > left
                for x in self.lines
            ):
                break  # nothing in between: this line is something else
            last = y
            left, right = min(left, x0), max(right, x1)
        if first is None or last - first < 12:
            return None
        last = self._rows_below(last, left, right, stop)
        return [left - 2, first - 2, right + 2, last + 3]

    def _rows_below(self, y, left, right, stop):
        """Follow a table that has no line under its last row.

        Arguments:
        y -- the last line that was found
        left, right -- the sides of the table
        stop -- where the next caption is

        Returns:
        The bottom of the last row.
        """
        rows = sorted(
            (
                x
                for x in self.lines
                if y - 2 < x.y0 < stop and x.x0 < right and x.x1 > left
            ),
            key=lambda x: x.y0,
        )
        for line in rows:
            words = self.is_running(line) or _letters(line.text) > 0.4
            if line.y0 - y > 14 or words:
                break
            y = max(y, line.y1)
        return y

    @staticmethod
    def _flows(lines):
        """Return True if lines are a paragraph and not cells of a table.

        Arguments:
        lines -- lines that look like ordinary text
        """
        # "Pasuka 75 86 11 Candidate companion": two numbers or more
        cells = sum(
            len(re.findall(r"\s\d[\d.,]*(?=\s)", x.text)) > 1 for x in lines
        )
        joined = sum(not _ENDS.search(x.text) for x in lines)
        return joined > len(lines) / 2 > cells


def _letters(text):
    """Return which part of a text is letters.

    Arguments:
    text -- any text
    """
    bare = text.replace(" ", "")
    return sum(c.isalpha() for c in bare) / max(1, len(bare))


def _rules(rows):
    """Find long horizontal lines, such as those of a table.

    Arguments:
    rows -- from _ink()

    Returns:
    A list of (y, x0, x1) in points.
    """
    found = []
    for y, row in enumerate(rows):
        for m in re.finditer(rb"\x01{45,}", bytes(row)):  # 90 points or more
            x0, x1 = m.start() * DOT, m.end() * DOT
            if found and y * DOT - found[-1][0] <= DOT:
                if abs(found[-1][1] - x0) < 8:
                    continue  # the same line, two dots thick
            found.append((y * DOT, x0, x1))
    return found


# ---- putting it together ----
def _running_titles(pages):
    """Find what is repeated at the top and bottom of the pages.

    Arguments:
    pages -- from _lines()

    Returns:
    The texts, without their numbers.
    """
    seen = Counter()
    for _, high, lines in pages:
        for text in {
            _no_numbers(x.text) for x in lines if _in_margin(x, high)
        }:
            seen[text] += 1
    return {t for t, n in seen.items() if n >= 2}


def _in_margin(line, high):
    """Return True if a line stands at the top or bottom of the page.

    Arguments:
    line -- the Line
    high -- the height of the page
    """
    return line.y1 < MARGIN * high or line.y0 > (1 - MARGIN) * high


def _no_numbers(text):
    """Return a text in small letters without numbers and spaces.

    Arguments:
    text -- "Pachyderm No. 58 July 2016\u2013June 2017   41"
    """
    # Numbers and white space: "58 July 2016"
    return re.sub(r"[\d\s]+", "", text).lower()


def _body_size(pages):
    """Return the size of ordinary letters: the one most letters have.

    Arguments:
    pages -- from _lines()
    """
    letters = Counter()
    for _, _, lines in pages:
        for line in lines:
            if len(line.text) > 25:
                letters[round(line.size, 1)] += len(line.text)
    return letters.most_common(1)[0][0] if letters else 10.0


def _kind(line, body, alone):
    """Tell what a line is.

    Arguments:
    line -- the Line
    body -- the size of ordinary letters
    alone -- True if it does not fill its column

    Returns:
    "head", "sub", "small" or "text".
    """
    text = line.text
    if _ITEM.match(text):
        return "text"
    short = len(text) < 110 and not text.endswith((".", ",", ";"))
    if _KNOWN_HEAD.match(text) and alone and text != text.lower():
        return "head"
    if _letters(text) < 0.5:
        return "small" if line.size < body - 1 else "text"
    if short and line.size >= body * 1.15:
        return "head"
    if short and alone and line.bold:
        return "sub" if _NUMBERED.match(text) or line.italic else "head"
    capitals = text.isupper() and len(text) > 5 and text[0].isalpha()
    if short and capitals:
        return "sub"
    if short and alone and line.italic and len(text) > 3:
        return "sub"
    return "small" if line.size < body - 1 else "text"


def analyse(path):
    """Work out the whole paper.

    Arguments:
    path -- the PDF

    Returns:
    A list of Block in reading order. Empty if the PDF has no text.
    """
    pages = _lines(path)
    if not any(lines for _, _, lines in pages):
        return []
    _styles(path, pages)
    titles, body = _running_titles(pages), _body_size(pages)
    out = []
    listing = False  # True from the heading "References" on
    for number, (wide, high, lines) in enumerate(pages, 1):
        if number == 1 and len(pages) > 1 and _is_cover(lines):
            continue
        lines = _with_marks(lines)
        lines = [
            x
            for x in lines
            if not (
                _in_margin(x, high)
                and (
                    _no_numbers(x.text) in titles
                    or x.text.strip().isdigit()
                    or not x.text.strip()
                )
            )
        ]
        page = _Page(number, (wide, high), lines, body)
        page.listing = listing
        page.find_pictures(path)
        out += _blocks(page)
        listing = page.listing
    return _tidied(_joined(_titled(out, pages)))


def _tidied(blocks):
    """Put hyphens back, and raised numbers against their word.

    Arguments:
    blocks -- all blocks

    Returns:
    The same list. "species-" at the end of a line may be half of
    "species-specific". If the paper has that word elsewhere, it is.
    """
    # "species-specific"
    pattern = re.compile(r"\b[a-z]{2,}-[a-z]{2,}\b")
    words = {w for b in blocks for w in pattern.findall(b.text)}
    lost = {w.replace("-", ""): w for w in words}
    # Any word in small letters
    word = re.compile(r"\b[a-z]{4,}\b")
    for b in blocks:
        b.text = word.sub(lambda m: lost.get(m[0], m[0]), b.text)
        b.html = word.sub(lambda m: lost.get(m[0], m[0]), b.html)
        b.html = b.html.replace(" <sup>", "<sup>")
        # "( <i>p</i> = 0.001) , and" -> "(<i>p</i> = 0.001), and"
        b.html = re.sub(r"\(\s+(?=\S)", "(", b.html)
        b.html = re.sub(r"(?<=\S)\s+(?=[,;)])", "", b.html)
        # "m<sup>2</sup>": without marks this must be "m2", not "m 2"
        for m in re.finditer(r"(\w+)<sup>([^<]+)</sup>", b.html):
            b.text = b.text.replace(f"{m[1]} {m[2]}", m[1] + m[2])
    return blocks


def _is_cover(lines):
    """Return True if a page was put in front of the paper by a website.

    Arguments:
    lines -- the lines of the page
    """
    return len(set(_COVER.findall(" ".join(x.text for x in lines)))) >= 1


def _with_marks(lines):
    """Put the number or dot of an item back in front of its text.

    Arguments:
    lines -- the lines of a page; often all numbers come first, as a column

    Returns:
    The lines, with "1." joined to the line that stands to its right.
    """
    marks = [x for x in lines if _MARK.fullmatch(x.text)]
    left = []
    for mark in marks:
        beside = [
            x
            for x in lines
            if x not in marks
            and abs((x.y0 + x.y1) - (mark.y0 + mark.y1)) < 5
            and 0 <= x.x0 - mark.x1 < 40
        ]
        if beside:
            line = min(beside, key=lambda x: x.x0)
            line.text = f"{mark.text} {line.text}"
            line.html = f"{mark.html} {line.html}"
        else:
            left.append(mark)
    return [x for x in lines if x not in marks or x in left]


def _blocks(page):
    """Turn the lines of a page into blocks, with its pictures in place.

    Arguments:
    page -- the _Page

    Returns:
    A list of Block.
    """
    out, now = [], []
    waiting = sorted(page.pictures, key=lambda p: (p[1][1], p[1][0]))
    lines = [
        x for x in page.lines if not any(_inside(x, b) for _, b in waiting)
    ]
    for i, line in enumerate(lines):
        last = now[-1] if now else None
        if last and _starts_new(page, last, line, now):
            out.append(_block(page, now))
            now = []
        now.append(line)
        # "REFERENCES" alone on a line
        if re.fullmatch(
            r"\W*(?:references|literature cited)\W*", line.text, re.I
        ):
            page.listing = True
        if i == len(lines) - 1:
            out.append(_block(page, now))
    # Loose numbers, such as the "1 2" of raised signs, say nothing alone.
    out = [b for b in out if not re.fullmatch(r"[\d\s,*]{1,8}", b.text)]
    for kind, box in waiting:
        out.insert(
            _place_for(out, kind, box), Block("picture", page.number, box=box)
        )
    return out


def _starts_new(page, last, line, now):
    """Return True if a line starts a new block.

    Arguments:
    page -- the _Page
    last -- the line before it
    line -- the line
    now -- the lines of the block so far
    """
    if line in page.captions:
        return True
    in_caption = now[0] in page.captions
    step = line.y0 - last.y1
    same_column = line.x0 < last.x1 and line.x1 > last.x0
    # The room of a line reaches into the next one when they stand close.
    same_column = same_column and step > -0.6 * line.size
    if in_caption:
        return not same_column or (
            step > 0.55 * page.body or abs(line.size - last.size) > 0.8
        )
    alone = line.width < 0.88 * page.column
    was_alone = last.width < 0.88 * page.column
    if page.listing and _kind(now[0], page.body, True) != "head":
        return _next_reference(line, last, now, same_column, step, page.body)
    if _ITEM.match(line.text) and same_column:
        return True
    alike = (last.bold, last.italic) == (line.bold, line.italic)
    if alike and same_column and not was_alone and step < 0.5 * page.body:
        if abs(line.size - last.size) < 0.4 and (line.bold or line.italic):
            return False  # the last line of a paragraph in italics
    kind = _kind(line, page.body, alone)
    was = _kind(last, page.body, was_alone)
    if kind != was:
        return True
    if kind in ("head", "sub"):
        other = max(line.size, last.size) > 1.12 * min(line.size, last.size)
        return step > 0.9 * line.size or not same_column or other
    if not same_column:
        return bool(_ENDS.search(last.text))
    if step > 0.75 * page.body:
        return True
    # A new paragraph is pushed in, after a line that ends a sentence.
    left = min(x.x0 for x in now[-6:] if x.x1 > line.x0 and x.x0 < line.x1)
    pushed_in = 5 < line.x0 - left < 40
    short = last.x1 < max(x.x1 for x in now[-6:] if x.x0 < line.x1) - 12
    ended = _ENDS.search(last.text) is not None
    return ended and (pushed_in or (short and line.text[:1].isupper()))


def _next_reference(line, last, now, same_column, step, body):
    """Return True if a line starts the next entry of the references.

    Arguments:
    line -- the line
    last -- the line before it
    now -- the lines of the entry so far
    same_column -- True if the line stands under the last one
    step -- the room between them, in points
    body -- the size of ordinary letters
    """
    if line.size >= 1.15 * body and line.bold:
        return True  # a heading after the references
    if _KNOWN_HEAD.match(line.text):
        return True
    if step > 0.6 * body and same_column:
        return True
    ended = re.search(r"[.\d)\]]$", last.text) is not None
    if not ended:
        return False
    if _ENTRY.match(line.text):
        return True
    # Lines that hang in, and then one that does not: the next entry.
    hangs = now[0].x0 < last.x0 - 4 and len(now) > 1
    return same_column and hangs and line.x0 < last.x0 - 4


def _block(page, lines):
    """Make one block from its lines.

    Arguments:
    page -- the _Page
    lines -- the lines

    Returns:
    A Block.
    """
    first = lines[0]
    alone = first.width < 0.88 * page.column
    kind = _kind(first, page.body, alone)
    if first in page.captions:
        kind = "caption"
    elif page.listing and not _KNOWN_HEAD.match(first.text):
        big = first.size >= 1.15 * page.body
        kind = "head" if big and first.bold else "small"
    if kind == "small" and not page.listing and len(lines) > 4:
        kind = "text"  # an abstract is often printed small
    html = _join([x.html for x in lines])
    if sum(x.bold for x in lines) > len(lines) / 2 and kind == "text":
        html = f"<b>{re.sub('</?b>', '', html)}</b>"
    return Block(
        kind,
        page.number,
        html,
        _join([x.text for x in lines]),
        (
            min(x.x0 for x in lines),
            min(x.y0 for x in lines),
            max(x.x1 for x in lines),
            max(x.y1 for x in lines),
        ),
    )


def _join(lines):
    """Join lines into one text.

    Arguments:
    lines -- plain text or HTML

    Returns:
    One line. "habi-" and "tat" become "habitat".
    """
    text = lines[0]
    for line in lines[1:]:
        # "habi-" followed by "tat", also when they are in italics
        cut = re.search(r"([a-z])[-\u2010\u00ad]((?:</\w+>)*)$", text)
        if cut and re.match(r"(?:<\w+>)*[a-z]", line):
            text = text[: cut.start()] + cut[1] + cut[2] + line
        else:
            text += " " + line
    # "</i> <i>" is what is left of a new line within italics.
    return re.sub(r"</([bi])>( ?)<\1>", r"\2", text)


def _place_for(blocks, kind, box):
    """Find where a picture belongs between the blocks of its page.

    Arguments:
    blocks -- the blocks so far
    kind -- "figure" or "table"
    box -- its place on the page

    Returns:
    The number of the block to put it before.
    """
    best, found = 90, None  # points; further away is another caption
    for i, b in enumerate(blocks):
        if b.kind != "caption":
            continue
        across = min(b.box[2], box[2]) - max(b.box[0], box[0])
        below, above = b.box[1] - box[3], box[1] - b.box[3]
        table = _CAPTION.match(b.text)["table"] is not None
        far = max(below, above, 0) + (40 if across < 0 else 0)
        # A caption stands above a table and below a figure.
        far += 30 * ((kind == "table") != table)
        if far < best:
            best, found = far, i + (1 if above > below else 0)
    if found is not None:
        return found
    # No caption: after the last block that stands above it in its column.
    place = 0
    for i, b in enumerate(blocks):
        if not b.box or b.box[2] < box[0] or b.box[0] > box[2]:
            continue
        if b.box[1] < box[1]:
            place = i + 1
    return place


def _titled(blocks, pages):
    """Mark the title of the paper.

    Arguments:
    blocks -- all blocks
    pages -- from _lines()

    Returns:
    The same list. The title is the largest text on the first two pages.
    """
    early = [
        b
        for b in blocks
        if b.page <= 2 and b.kind == "head" and len(b.text) > 20
    ]
    if early:
        sizes = {}
        for b in early:
            lines = pages[b.page - 1][2]
            sizes[id(b)] = max(
                (x.size for x in lines if _inside(x, b.box)), default=0
            )
        largest = max(early, key=lambda b: sizes[id(b)])
        largest.kind = "title"
    return blocks


def _joined(blocks):
    """Join a sentence that was cut by a new column or page.

    Arguments:
    blocks -- all blocks

    Returns:
    The blocks. A figure that stood in between comes after the sentence.
    """
    out = []
    for b in blocks:
        i = len(out) - 1
        while i >= 0 and out[i].kind in ("picture", "caption", "small"):
            i -= 1
        before = out[i] if i >= 0 else None
        if (
            b.kind == "text"
            and before
            and before.kind == "text"
            and before.page >= b.page - 1
            and not _ENDS.search(before.text)
            # A small letter, bracket or number goes on with a sentence.
            and re.match(r"[a-z(0-9]", b.text)
        ):
            before.html = _join([before.html, b.html])
            before.text = _join([before.text, b.text])
            continue
        out.append(b)
    return out


def cut_out(path, page, box, dots=170):
    """Cut a figure or table out of a page.

    Arguments:
    path -- the PDF
    page -- the page, from 1
    box -- its place, in points
    dots -- dots per inch of the picture

    Returns:
    A PNG as bytes. Empty if it could not be made.
    """
    k = dots / 72
    x, y = max(0, box[0] - 3), max(0, box[1] - 1)
    wide, high = box[2] + 3 - x, box[3] + 2 - y
    return _run(
        "pdftoppm", "-r", str(dots), "-png", "-f", str(page), "-l", str(page),
        "-x", str(int(x * k)), "-y", str(int(y * k)), "-W",
        str(int(wide * k)), "-H", str(int(high * k)), str(path),
    )  # fmt: skip
