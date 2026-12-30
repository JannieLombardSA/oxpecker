"""VIEW: the small box that explains a term where it stands.

It opens with a click or the Enter key on the question mark, never by itself.
It stays until the person closes it, with Escape or a click next to it.
"""

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QFrame, QVBoxLayout, QWidget

from ..model.words import say, terms

WIDTH = 440  # pixels


class Explanation(QFrame):
    """What one term means, why it matters, and an example."""

    def __init__(self, name, parent, blocks):
        """Make the box.

        Arguments:
        name -- the term, as in lang/terms
        parent -- the widget with the question mark
        blocks -- the module with the building blocks, which itself needs
            this one
        """
        super().__init__(parent, Qt.WindowType.Popup)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setProperty("role", "explain")
        self.setAccessibleName(say("ask.sign", name=terms()[name]["title"]))
        term = terms()[name]
        self.lesson, self.window_of = term["lesson"], parent.window()
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 14, 18, 14)
        box.setSpacing(8)
        box.addWidget(blocks.label(term["title"], "heading"))
        box.addWidget(blocks.label(term["text"]))
        for part in ("why", "example", "wrong"):
            box.addWidget(
                blocks.rich_label(
                    f"<b>{say(f'ask.{part}')}</b>" + blocks.marked(term[part])
                )
            )
        buttons = [blocks.button(say("ask.close"), self.close)]
        # A form that is open would be left halfway, so not from there.
        if hasattr(self.window_of, "lesson"):
            more = blocks.button(say("ask.more"), self._teach, "main", "learn")
            buttons.insert(0, more)
        box.addLayout(blocks.row(*buttons, None))
        self.setFixedWidth(WIDTH)
        buttons[0].setFocus()

    def _teach(self):
        """Open the lesson about this term."""
        window, lesson = self.window_of, self.lesson
        self.close()
        window.lesson(lesson)

    def open_at(self, place):
        """Show the box, as a whole on the screen.

        Arguments:
        place -- the point on the screen where the question mark is
        """
        # The border and the fonts of the look are only known from here on.
        self.ensurePolished()
        for part in self.findChildren(QWidget):
            part.ensurePolished()
        self.layout().invalidate()
        self.setFixedHeight(self.heightForWidth(WIDTH))
        room = self.parent().screen().availableGeometry()
        x = min(place.x(), room.right() - WIDTH - 8)
        y = place.y() + 14
        if y + self.height() > room.bottom():
            y = max(room.top(), place.y() - self.height() - 14)
        self.move(QPoint(max(room.left(), x), y))
        self.show()


def explain(name, widget, blocks):
    """Explain a term next to the mouse, or below a widget.

    Arguments:
    name -- the term, as in lang/terms
    widget -- the text with the question mark
    blocks -- the module with the building blocks

    Returns:
    The Explanation that was opened.
    """
    place, corner = QCursor.pos(), widget.mapToGlobal(QPoint(0, 0))
    # With the keyboard, the mouse can be anywhere.
    if not widget.rect().contains(widget.mapFromGlobal(place)):
        place = corner + QPoint(0, widget.height())
    box = Explanation(name, widget, blocks)
    box.open_at(place)
    return box
