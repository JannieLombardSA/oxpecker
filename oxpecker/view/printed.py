"""VIEW: the pages of a PDF as they were printed.

Qt's own page view can't highlight text yet, so this one draws the pages
itself. That way anything on a page can be highlighted and explained.
"""

from collections import OrderedDict

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPolygonF
from PyQt6.QtPdf import QPdfDocument, QPdfSearchModel
from PyQt6.QtWidgets import QAbstractScrollArea

from . import theme

GAP = 12  # pixels between pages
KEPT = 8  # pages that stay drawn, so that scrolling back is quick
WIDEST = 1100  # pixels; wider pages are tiring to read
SMALLEST, LARGEST = 0.4, 4.0  # how far the pages can be made smaller, larger


class PrintedPages(QAbstractScrollArea):
    """The pages below each other. Text can be highlighted."""

    turned = pyqtSignal(int)  # the page in view, from 0
    found = pyqtSignal(int)  # how often the words were found

    def __init__(self):
        """Make the view, without a document."""
        super().__init__()
        self.doc = QPdfDocument(self)
        self.search = QPdfSearchModel(self)
        self.search.setDocument(self.doc)
        self.search.countChanged.connect(self._counted)
        self.zoom, self.now, self.hit = 1.0, 0, -1
        self.drawn = OrderedDict()  # (page, width) -> picture
        self.places = []  # the place of each page, before scrolling
        self.chosen = None  # what is highlighted: (page, selection)
        self.began = None  # where the mouse was pressed: (page, point)
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ---- the document ----
    def open(self, path):
        """Load a PDF.

        Arguments:
        path -- the file

        Returns:
        How many pages it has.
        """
        self.drawn.clear()
        self.chosen, self.hit, self.now = None, -1, 0
        self.search.setSearchString("")
        self.doc.load(str(path))
        self._lay_out()
        self.verticalScrollBar().setValue(0)
        return self.doc.pageCount()

    def _lay_out(self):
        """Work out where every page is."""
        room = self.viewport().width()
        width = round(min(room - 24, WIDEST) * self.zoom)
        self.places, y = [], GAP
        for i in range(self.doc.pageCount()):
            size = self.doc.pagePointSize(i)
            high = round(width * size.height() / max(1, size.width()))
            left = max(12, (room - width) // 2)
            self.places.append(QRectF(left, y, width, high))
            y += high + GAP
        bar, across = self.verticalScrollBar(), self.horizontalScrollBar()
        bar.setRange(0, max(0, y - self.viewport().height()))
        bar.setPageStep(self.viewport().height())
        bar.setSingleStep(60)
        across.setRange(0, max(0, width + 24 - room))
        across.setPageStep(room)
        self.viewport().update()

    def resizeEvent(self, event):
        """Fit the pages to the window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        page = self.now
        self._lay_out()
        self.go_to(page)

    def resize_pages(self, step):
        """Make the pages larger or smaller.

        Arguments:
        step -- 1 or -1
        """
        page = self.now
        factor = 1.15 if step > 0 else 1 / 1.15
        self.zoom = max(SMALLEST, min(LARGEST, self.zoom * factor))
        self._lay_out()
        self.go_to(page)

    # ---- drawing ----
    def _shift(self):
        """Return how far the pages are scrolled."""
        return QPointF(
            self.horizontalScrollBar().value(),
            self.verticalScrollBar().value(),
        )

    def _picture(self, page):
        """Return a page as a picture.

        Arguments:
        page -- its number, from 0
        """
        dense = self.devicePixelRatioF()
        place = self.places[page]
        key = (page, round(place.width() * dense))
        if key not in self.drawn:
            size = QSize(key[1], round(place.height() * dense))
            picture = self.doc.render(page, size)
            picture.setDevicePixelRatio(dense)
            self.drawn[key] = picture
            while len(self.drawn) > KEPT:
                self.drawn.popitem(last=False)
        self.drawn.move_to_end(key)
        return self.drawn[key]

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
            painter.drawImage(place.topLeft(), self._picture(i))
            self._mark(painter, i, place)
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
        scale = place.width() / self.doc.pagePointSize(page).width()
        painter.save()
        painter.translate(place.topLeft())
        painter.scale(scale, scale)
        painter.setPen(Qt.PenStyle.NoPen)
        # Like a marker: the letters stay visible through the colour.
        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_Multiply
        )
        for i, link in enumerate(self.search.resultsOnPage(page)):
            colour = QColor(255, 236, 130)
            if (page, i) == self._current():
                colour = QColor(255, 180, 90)
            painter.setBrush(colour)
            for box in link.rectangles():
                painter.drawRect(box)
        if self.chosen and self.chosen[0] == page:
            painter.setBrush(QColor(170, 212, 245))
            for shape in self.chosen[1].bounds():
                painter.drawPolygon(QPolygonF(shape))
        painter.restore()

    # ---- highlighting ----
    def _point(self, position):
        """Find the page and the place on it under the mouse.

        Arguments:
        position -- where the mouse is in the view

        Returns:
        (page, point in points), or None between the pages.
        """
        spot = QPointF(position) + self._shift()
        for i, place in enumerate(self.places):
            if place.top() - GAP <= spot.y() <= place.bottom():
                scale = self.doc.pagePointSize(i).width() / place.width()
                return i, (spot - place.topLeft()) * scale
        return None

    def mousePressEvent(self, event):
        """Start to highlight (called by Qt).

        Arguments:
        event -- the mouse button
        """
        if event.button() == Qt.MouseButton.LeftButton:
            self.began = self._point(event.position())
            self.chosen = None
            self.viewport().update()

    def mouseMoveEvent(self, event):
        """Highlight up to the mouse (called by Qt).

        Arguments:
        event -- where the mouse is now
        """
        here = self._point(event.position())
        if not self.began or not here or here[0] != self.began[0]:
            return
        page = here[0]
        chosen = self.doc.getSelection(page, self.began[1], here[1])
        self.chosen = (page, chosen) if chosen.text() else None
        self.viewport().update()

    def mouseReleaseEvent(self, _event):
        """Stop highlighting (called by Qt).

        Arguments:
        _event -- which button, which is not needed
        """
        self.began = None

    def text(self):
        """Return the text that is highlighted."""
        if not self.chosen:
            return ""
        return " ".join(self.chosen[1].text().split())

    def around(self):
        """Return the text of the page around what is highlighted."""
        if not self.chosen:
            return ""
        page, chosen = self.chosen
        whole = self.doc.getAllText(page).text()
        first, last = chosen.startIndex(), chosen.endIndex()
        return " ".join(whole[max(0, first - 400) : last + 400].split())

    def page_of_text(self):
        """Return the page of the highlighted text, from 1."""
        return (self.chosen[0] if self.chosen else self.now) + 1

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
        scale = place.width() / self.doc.pagePointSize(page).width()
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
