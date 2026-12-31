"""VIEW: two parts beside each other, with a border that can be moved.

While the border moves, only a line follows the mouse. The parts get their
new size when the mouse is let go. To lay out a whole paper again for every
pixel takes too long, and the border would lag behind the mouse.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QSplitter, QSplitterHandle, QWidget

from . import theme

HANDLE = 10  # pixels, wide enough to take hold of
LINE = 4  # pixels of the line that follows the mouse
DOTS = 3  # on the border, to show that it can be moved


class _Line(QWidget):
    """The line that follows the mouse."""

    def __init__(self, parent):
        """Make the line.

        Arguments:
        parent -- the Split
        """
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, _):
        """Fill the line with the colour of the look (called by Qt)."""
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.colour("accent")))


class _Handle(QSplitterHandle):
    """The border itself."""

    def __init__(self, way, split):
        """Make the border.

        Arguments:
        way -- the orientation of the Split
        split -- the Split
        """
        super().__init__(way, split)
        self.line = _Line(split)
        self.start = None  # where in the border the mouse took hold

    def paintEvent(self, _):
        """Draw a few dots (called by Qt)."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.colour("scroll")))
        middle = self.rect().center()
        for i in range(DOTS):
            step = (i - DOTS // 2) * 8
            x, y = (0, step) if self._is_upright() else (step, 0)
            painter.drawEllipse(middle.x() - 1 + x, middle.y() + y, 4, 4)

    def _is_upright(self):
        """Return True if the parts stand beside each other."""
        return self.orientation() == Qt.Orientation.Horizontal

    def _along(self, point):
        """Return the part of a point that counts for this border.

        Arguments:
        point -- the point
        """
        return point.x() if self._is_upright() else point.y()

    def _place(self, event):
        """Return where the border would be, within what is allowed.

        Arguments:
        event -- of the mouse
        """
        point = self.mapToParent(event.position().toPoint())
        where = self._along(point) - self.start
        return self.closestLegalPosition(where)

    def mousePressEvent(self, event):
        """Take hold of the border (called by Qt).

        Arguments:
        event -- of the mouse
        """
        if event.button() == Qt.MouseButton.LeftButton:
            self.start = self._along(event.position().toPoint())

    def mouseMoveEvent(self, event):
        """Let the line follow the mouse (called by Qt).

        Arguments:
        event -- of the mouse
        """
        if self.start is None:
            return
        where = self._place(event) + (HANDLE - LINE) // 2
        if self._is_upright():
            self.line.setGeometry(where, 0, LINE, self.height())
        else:
            self.line.setGeometry(0, where, self.width(), LINE)
        self.line.show()
        self.line.raise_()

    def mouseReleaseEvent(self, event):
        """Give the parts their new size (called by Qt).

        Arguments:
        event -- of the mouse
        """
        if self.start is None:
            return
        where, self.start = self._place(event), None
        self.line.hide()
        self.moveSplitter(where)


class Split(QSplitter):
    """Two parts beside each other."""

    def __init__(self, left, right):
        """Put the parts beside each other.

        Arguments:
        left, right -- the parts
        """
        super().__init__(Qt.Orientation.Horizontal)
        self.setHandleWidth(HANDLE)
        self.addWidget(left)
        self.addWidget(right)
        self.setCollapsible(0, False)

    def createHandle(self):
        """Return the border (called by Qt)."""
        return _Handle(self.orientation(), self)
