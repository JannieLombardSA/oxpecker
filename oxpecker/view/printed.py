"""VIEW: the pages of a PDF as they were printed.

Qt's own page view can't highlight text yet, so this one draws the pages
itself. That way anything can be highlighted and explained, also from one page
to the next.
"""

from bisect import bisect_right
from collections import OrderedDict

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QKeySequence, QPainter
from PyQt6.QtPdf import QPdfDocument, QPdfPageRenderer, QPdfSearchModel
from PyQt6.QtWidgets import QAbstractScrollArea, QApplication

from . import theme

GAP = 12  # pixels between pages
KEPT = 8  # pages that stay drawn, so that scrolling back is quick
WIDEST = 1100  # pixels; wider pages are tiring to read, unless asked
BESIDE = 24  # pixels that stay free beside a page
STILL = 4  # pixels; a smaller movement is only a click
EDGE = 12  # pixels from the edge where the pages start to scroll along
SMALLEST, LARGEST = 440, 4400  # how wide the person can make a page


class PrintedPages(QAbstractScrollArea):
    """The pages below each other. Text can be highlighted."""

    turned = pyqtSignal(int)  # the page in view, from 0
    moved = pyqtSignal()  # the person is at another place
    found = pyqtSignal(int)  # how often the words were found

    def __init__(self, marking):
        """Make the view, without a document.

        Arguments:
        marking -- the Marking, which knows the words
        """
        super().__init__()
        self.doc = QPdfDocument(self)
        self.search = QPdfSearchModel(self)
        self.search.setDocument(self.doc)
        self.search.countChanged.connect(self._counted)
        self.now, self.hit = 0, -1
        self.wanted = WIDEST  # how wide the person wants a page
        self.beyond = False  # True if a page may be wider than the view
        # What is at the top of the view: 14.5 is halfway page 15. It stays
        # the same when the pages get another size.
        self.at, self.steady = 0.0, True
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.drawn = OrderedDict()  # (page, width) -> picture
        self.asked = {}  # what is being drawn: (page, width) -> number
        self.artist = QPdfPageRenderer(self)
        self.artist.setDocument(self.doc)
        self.artist.setRenderMode(QPdfPageRenderer.RenderMode.MultiThreaded)
        self.artist.pageRendered.connect(self._page_drawn)
        # Kept here: asking the PDF has to wait while a page is being drawn.
        self.sizes = []  # of each page, in points
        self.places = []  # the place of each page, before scrolling
        self.marking = marking  # the words, and what is highlighted
        self.began = None  # the word where the mouse was pressed
        self.pressed = self.mouse = QPointF()
        self.scroller = QTimer(self)
        self.scroller.setInterval(25)
        self.scroller.timeout.connect(self._scroll_on)
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ---- the document ----
    def open(self, path, marking):
        """Load a PDF.

        Arguments:
        path -- the file
        marking -- its Marking, which has no words yet

        Returns:
        How many pages it has.
        """
        self.drawn.clear()
        self.asked.clear()
        self.marking, self.began = marking, None
        self.hit, self.now, self.at = -1, 0, 0.0
        self.search.setSearchString("")
        self.doc.load(str(path))
        pages = range(self.doc.pageCount())
        self.sizes = [self.doc.pagePointSize(i) for i in pages]
        self._lay_out()
        return self.doc.pageCount()

    def _wide(self):
        """Return how wide a page is now, in pixels."""
        fits = max(1, self.viewport().width() - BESIDE)
        return self.wanted if self.beyond else min(self.wanted, fits)

    def _lay_out(self):
        """Work out where every page is."""
        room = self.viewport().width()
        width = self._wide()
        self.places, y = [], GAP
        for size in self.sizes:
            high = round(width * size.height() / max(1, size.width()))
            left = max(12, (room - width) // 2)
            self.places.append(QRectF(left, y, width, high))
            y += high + GAP
        bar, across = self.verticalScrollBar(), self.horizontalScrollBar()
        self.steady = False
        bar.setRange(0, max(0, y - self.viewport().height()))
        bar.setPageStep(self.viewport().height())
        bar.setSingleStep(60)
        across.setRange(0, max(0, width + BESIDE - room))
        across.setPageStep(room)
        self.steady = True
        self.go_to_place(self.at)
        self.viewport().update()

    def _scrolled(self, value):
        """Remember what is at the top of the view.

        Arguments:
        value -- how far down the view is
        """
        if not self.steady or not self.places:
            return  # the pages are getting another size
        tops = [place.top() - GAP for place in self.places]
        page = max(0, bisect_right(tops, value) - 1)
        part = (value - tops[page]) / (self.places[page].height() + GAP)
        self.at = page + min(max(part, 0.0), 0.999)
        self.moved.emit()

    def go_to_place(self, at):
        """Put a place at the top of the view.

        Arguments:
        at -- the place, as in self.at
        """
        page = int(at)
        if 0 <= page < len(self.places):
            place = self.places[page]
            down = (at - page) * (place.height() + GAP)
            self.steady = False
            self.verticalScrollBar().setValue(round(place.top() - GAP + down))
            self.steady = True
            self.at = at  # also if the window is too small to get there yet
            self.moved.emit()

    def resizeEvent(self, event):
        """Fit the pages to the window (called by Qt).

        When something opens beside the pages, such as the summary, they
        become narrower with the view, so that no line is cut off.

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.beyond = False
        self._lay_out()

    def resize_pages(self, step):
        """Make the pages larger or smaller.

        Arguments:
        step -- 1 or -1
        """
        factor = 1.15 if step > 0 else 1 / 1.15
        wide = round(self._wide() * factor)
        self.wanted = max(SMALLEST, min(LARGEST, wide))
        self.beyond = self.wanted > self.viewport().width() - BESIDE
        self._lay_out()
        # The text is in the middle of a page, not in its margin.
        across = self.horizontalScrollBar()
        across.setValue(across.maximum() // 2)

    # ---- drawing ----
    def _shift(self):
        """Return how far the pages are scrolled."""
        return QPointF(
            self.horizontalScrollBar().value(),
            self.verticalScrollBar().value(),
        )

    def _key(self, page):
        """Return what the picture of a page is kept under.

        Arguments:
        page -- its number, from 0

        Returns:
        (page, width in dots).
        """
        width = self.places[page].width() * self.devicePixelRatioF()
        return page, round(width)

    def _picture(self, page):
        """Return a page as a picture.

        A scanned page takes long to draw. So that happens in the background,
        and the window does not stand still.

        Arguments:
        page -- its number, from 0

        Returns:
        The picture, or None if it is still being drawn. While a page gets
        another size, that is the picture in the old size.
        """
        key = self._key(page)
        if key in self.drawn:
            self.drawn.move_to_end(key)
            return self.drawn[key]
        if key not in self.asked:
            high = self.places[page].height() * self.devicePixelRatioF()
            size = QSize(key[1], round(high))
            self.asked[key] = self.artist.requestPage(page, size)
        older = [k for k in self.drawn if k[0] == page]
        return self.drawn[older[-1]] if older else None

    def _page_drawn(self, page, size, picture, _how, number):
        """Show a page that was drawn in the background.

        Arguments:
        page -- its number, from 0
        size -- how large it was asked
        picture -- the page
        _how -- how it was drawn, which is not needed
        number -- what requestPage() called it
        """
        key = (page, size.width())
        if self.asked.get(key) != number:
            return  # it belongs to the paper that was open before
        del self.asked[key]
        picture.setDevicePixelRatio(self.devicePixelRatioF())
        self.drawn[key] = picture
        while len(self.drawn) > KEPT:
            self.drawn.popitem(last=False)
        self.viewport().update()

    def paintEvent(self, event):
        """Draw the pages that are in view (called by Qt).

        Arguments:
        event -- the part to draw
        """
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), QColor(theme.colour("line")))
        painter.translate(-self._shift())
        seen = QRectF(self.viewport().rect()).translated(self._shift())
        middle, now = seen.center().y(), self.now
        for i, place in enumerate(self.places):
            if not place.intersects(seen):
                continue
            if place.top() <= middle:
                now = i
            painter.fillRect(place, QColor(Qt.GlobalColor.white))
            picture = self._picture(i)
            if picture and picture.width() == self._key(i)[1]:
                painter.drawImage(place.topLeft(), picture)  # sharp
            elif picture:
                painter.drawImage(place, picture)
            self._mark(painter, i, place)
        # The next page is drawn before the person gets there.
        if now + 1 < len(self.places):
            self._picture(now + 1)
        if now != self.now:
            self.now = now
            self.turned.emit(now)

    def _mark(self, painter, page, place):
        """Colour what is highlighted and what was searched for.

        Arguments:
        painter -- draws on the view
        page -- the page, from 0
        place -- where it is
        """
        scale = place.width() / self.sizes[page].width()
        painter.save()
        painter.translate(place.topLeft())
        painter.scale(scale, scale)
        painter.setPen(Qt.PenStyle.NoPen)
        # Like a marker: the letters stay visible through the colour.
        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_Multiply
        )
        hits = self.search.resultsOnPage(page) if self.search.count() else []
        current = self._current() if hits else None
        for i, link in enumerate(hits):
            colour = QColor(255, 236, 130)
            if (page, i) == current:
                colour = QColor(255, 180, 90)
            painter.setBrush(colour)
            for box in link.rectangles():
                painter.drawRect(box)
        painter.setBrush(QColor(170, 212, 245))
        for x0, y0, x1, y1 in self.marking.boxes(page):
            painter.drawRect(QRectF(x0, y0, x1 - x0, y1 - y0))
        painter.restore()

    # ---- highlighting ----
    def set_marking(self, marking):
        """Take the words. Until then nothing can be highlighted.

        Arguments:
        marking -- the Marking with the words of the paper
        """
        self.marking, self.began = marking, None
        self.viewport().update()

    def _word(self, position):
        """Find the word under the mouse, or the closest one.

        Arguments:
        position -- where the mouse is in the view, or just outside it

        Returns:
        (page, number), or None if there is no text.
        """
        spot = QPointF(position) + self._shift()
        page = 0
        for i, place in enumerate(self.places):
            if place.top() - GAP / 2 <= spot.y():
                page = i
        if not self.places:
            return None
        place = self.places[page]
        scale = self.sizes[page].width() / place.width()
        point = (spot - place.topLeft()) * scale
        return self.marking.nearest(page, point.x(), point.y())

    def mousePressEvent(self, event):
        """Start to highlight (called by Qt).

        Arguments:
        event -- the mouse button
        """
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed = self.mouse = event.position()
            self.began = self._word(self.pressed)
            self._choose(None)

    def mouseDoubleClickEvent(self, event):
        """Highlight one word (called by Qt).

        Arguments:
        event -- the mouse button
        """
        if event.button() == Qt.MouseButton.LeftButton:
            self._choose(self._word(event.position()), whole=True)

    def mouseMoveEvent(self, event):
        """Highlight up to the mouse (called by Qt).

        Arguments:
        event -- where the mouse is now
        """
        self.mouse = event.position()
        if self.began is None:
            return
        moved = (self.mouse - self.pressed).manhattanLength()
        if moved < STILL and self.marking.start is None:
            return  # a click with an unsteady hand
        self._choose(self._word(self.mouse))
        if self._beyond():
            self.scroller.start()

    def _beyond(self):
        """Return how far the mouse is above (below 0) or below the view."""
        y, high = self.mouse.y(), self.viewport().height()
        return min(0, y - EDGE) + max(0, y - high + EDGE)

    def _scroll_on(self):
        """Scroll while the mouse is held at the edge, and highlight on."""
        far = self._beyond()
        if self.began is None or not far:
            self.scroller.stop()
            return
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + round(max(-60, min(60, far * 0.7))))
        self._choose(self._word(self.mouse))

    def _choose(self, word, whole=False):
        """Highlight from where the mouse was pressed to a word.

        Arguments:
        word -- (page, number), or None for nothing
        whole -- True to highlight only this word
        """
        if self.marking.mark(word if whole else self.began, word):
            self.viewport().update()

    def mouseReleaseEvent(self, _event):
        """Stop highlighting (called by Qt).

        Arguments:
        _event -- which button, which is not needed
        """
        self.began = None
        self.scroller.stop()

    def keyPressEvent(self, event):
        """Copy what is highlighted with Ctrl+C (called by Qt).

        Arguments:
        event -- the key
        """
        if event.matches(QKeySequence.StandardKey.Copy) and self.text():
            QApplication.clipboard().setText(self.text())
        else:
            super().keyPressEvent(event)

    def text(self):
        """Return the text that is highlighted."""
        return self.marking.text()

    def around(self):
        """Return the text around what is highlighted, with it."""
        return self.marking.around()

    def page_of_text(self):
        """Return the page where the highlighted text starts, from 1."""
        start = self.marking.start
        return (start[0] if start else self.now) + 1

    # ---- moving about ----
    def go_to(self, page, y=0.0):
        """Show a page.

        Arguments:
        page -- its number, from 0
        y -- how far down on it, in points
        """
        if not 0 <= page < len(self.places):
            return
        place = self.places[page]
        scale = place.width() / self.sizes[page].width()
        top = place.top() + max(0, y * scale - self.viewport().height() / 3)
        self.verticalScrollBar().setValue(round(top - GAP))

    def find(self, words):
        """Search for words, or go to the next place where they are.

        Arguments:
        words -- what to look for
        """
        if self.search.searchString() != words:
            self.hit = -1
            self.search.setSearchString(words)
        elif self.search.count():
            self._show_hit((self.hit + 1) % self.search.count())

    def _counted(self):
        """Tell how often the words were found, and show the first."""
        n = self.search.count()
        self.found.emit(n)
        if n and self.hit < 0:
            self._show_hit(0)
        self.viewport().update()

    def _show_hit(self, i):
        """Go to one of the places that were found.

        Arguments:
        i -- its number, from 0
        """
        self.hit = i
        link = self.search.resultAtIndex(i)
        self.go_to(link.page(), link.location().y())
        self.viewport().update()

    def _current(self):
        """Return the page of the current hit, and its number there."""
        if self.hit < 0 or self.hit >= self.search.count():
            return None
        page = self.search.resultAtIndex(self.hit).page()
        before = sum(len(self.search.resultsOnPage(p)) for p in range(page))
        return page, self.hit - before
