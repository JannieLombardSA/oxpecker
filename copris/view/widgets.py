"""VIEW: the building blocks that every page uses.

Pages never style themselves. They put these blocks together, and the style
file decides how a "title", a "card" or a "main" button looks.
"""

import sys

from PyQt6.QtCore import QPoint, QRect, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ..model.words import TERM_LINK, has_terms, marked, say, tip
from . import theme
from .explanation import explain

# Labels that carry a message: they are not shown while there is none
MESSAGES = ("good", "warn", "danger")
CARD_WIDTH, MOST_COLUMNS = 540, 4  # pixels a card needs; columns
FIELDS = (QLineEdit, QPlainTextEdit, QComboBox, QSpinBox)
SHOW = 24  # cards shown at a time, so that long lists stay quick
COLUMN = 420  # pixels; in a narrower column text is not justified
DOT = 14  # pixels for the dot of a list
# A page with a form: a field, a text and a card are then equally wide.
EDGES = 38  # pixels: the room and the border at both sides of a card
FORM = theme.LINE + 160 + 56 + EDGES
SHORT = 24  # letters; a text this short never needs a second line


class Text(QLabel):
    """A piece of text that knows how high it is, and explains terms."""

    def __init__(self, text=""):
        """Make the text.

        Arguments:
        text -- what it says
        """
        super().__init__(text)
        self.box = None  # the explanation that was opened last
        self.linkActivated.connect(self._follow)

    def _follow(self, link):
        """Explain a term, or open a link in the web browser.

        Arguments:
        link -- the link that was clicked
        """
        if link.startswith(TERM_LINK):
            name = link.removeprefix(TERM_LINK)
            self.box = explain(name, self, sys.modules[__name__])
        else:
            QDesktopServices.openUrl(QUrl(link))

    def heightForWidth(self, width):
        """Return the height at a width (called by Qt).

        Arguments:
        width -- in pixels. A layout can offer more than the label may
            use, and the height would then be too small for all the lines.
        """
        return super().heightForWidth(min(width, self.maximumWidth()))

    def resizeEvent(self, event):
        """Give running text straight edges, as in a paper (called by Qt).

        Arguments:
        event -- the new size. In a narrow column, straight edges would tear
            holes between the words. Headings, messages and names are
            never justified.
        """
        super().resizeEvent(event)
        plain = self.property("role") in (None, "", "soft", "reading", "quote")
        room = event.size().width()
        long = self.fontMetrics().horizontalAdvance(self.text()) > room
        # A path or an address has hardly any spaces to share the room.
        words = self.text().count(" ") > 4
        running = long and words and room > COLUMN
        sides = Qt.AlignmentFlag
        side = sides.AlignJustify if plain and running else sides.AlignLeft
        if not self.alignment() & side:
            self.setAlignment(side | sides.AlignVCenter)

    def setText(self, text):
        """Change the text, and hide a message that is empty.

        Arguments:
        text -- the new text
        """
        if self.property("plain"):
            # A term with a question mark needs a link, and that needs HTML.
            rich = has_terms(text)
            kinds = Qt.TextFormat
            self.setTextFormat(kinds.RichText if rich else kinds.PlainText)
            self.setWordWrap(len(text) > SHORT)
            super().setText(marked(text) if rich else text)
        else:
            super().setText(text)
        if self.property("role") in MESSAGES:
            self.setVisible(bool(text))


def label(text, role="", wide=False):
    """Make a piece of text.

    Arguments:
    text -- plain text, in which [[kappa]] is a term with a question mark
    role -- how it looks: "title", "heading", "strong", "soft", ...
    wide -- True to let a line run over the whole width

    Returns:
    A QLabel that wraps and whose text can be copied.
    """
    out = Text()
    out.setProperty("plain", True)
    out.setProperty("role", role)
    out.setText(text)
    out.setWordWrap(len(text) > SHORT or not text)
    can = Qt.TextInteractionFlag
    out.setTextInteractionFlags(
        can.TextSelectableByMouse
        | can.LinksAccessibleByMouse
        | can.LinksAccessibleByKeyboard
    )
    if not wide and role not in ("title", "heading"):
        out.setMaximumWidth(theme.LINE + 160)
    if role in MESSAGES and not text:
        out.hide()
    return out


def notes_label():
    """Make a text for notes with headings and lists, written as Markdown.

    Returns:
    A QLabel. Lists have real dots, and are not stretched to both sides.
    """
    out = Text()
    out.setProperty("role", "notes")
    out.setTextFormat(Qt.TextFormat.MarkdownText)
    out.setWordWrap(True)
    out.setMaximumWidth(theme.LINE + 160)
    out.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return out


def rich_label(html):
    """Make a piece of text with bold words and links.

    Arguments:
    html -- safe HTML

    Returns:
    A QLabel. Links open in the web browser, and terms are explained.
    """
    out = Text(html)
    out.setTextFormat(Qt.TextFormat.RichText)
    out.setWordWrap(True)
    can = Qt.TextInteractionFlag
    out.setTextInteractionFlags(
        can.TextSelectableByMouse
        | can.LinksAccessibleByMouse
        | can.LinksAccessibleByKeyboard
    )
    out.setMaximumWidth(theme.LINE + 160)
    return out


def badge(text, tone=""):
    """Make a small tag.

    Arguments:
    text -- one to four words
    tone -- "", "warn", "danger" or "soft"

    Returns:
    A QLabel.
    """
    out = QLabel(text)
    out.setProperty("role", f"badge_{tone}" if tone else "badge")
    out.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)
    return out


class Button(QPushButton):
    """A button that explains itself while the mouse rests on it.

    The explanations are in the language file, by the words on the button.
    So the same button has the same explanation on every page.
    """

    def __init__(self, text=""):
        """Make the button.

        Arguments:
        text -- the words on it
        """
        super().__init__(text)
        self.setToolTip(tip(text))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def setText(self, text):
        """Change the words, and the explanation with them.

        Arguments:
        text -- the new words
        """
        super().setText(text)
        self.setToolTip(tip(text))


class MenuButton(Button):
    """A button that opens a menu, with an arrow that shows it."""

    def __init__(self, text=""):
        """Make the button. setMenu() gives it its menu.

        Arguments:
        text -- the words on it
        """
        super().__init__(text)
        self.setProperty("opens", "menu")


def button(text, action, role="", icon=""):
    """Make a button.

    Arguments:
    text -- what it does, in one to four words
    action -- the function to call, without arguments
    role -- "", "main", "link", "chip", "step" or "title"
    icon -- the name of an icon, or an empty text

    Returns:
    A QPushButton.
    """
    out = Button(text)
    out.setProperty("role", role)
    if icon:
        tone = "on_accent" if role == "main" else "accent"
        out.setProperty("sign", (icon, tone))
        out.setIcon(theme.icon(icon, tone))
        out.setIconSize(theme.ICON_SIZE)
    # A click also sends True or False, which the action does not need.
    out.clicked.connect(lambda *_: action())
    return out


def set_role(widget, role):
    """Change how a block looks.

    Arguments:
    widget -- the block
    role -- its new role
    """
    widget.setProperty("role", role)
    # Qt only reads the property again when the style is put on again.
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def fill(layout, *items):
    """Put things in a layout.

    Arguments:
    layout -- the layout to fill
    items -- widgets, layouts, None for a stretch, or a number of pixels

    Returns:
    The layout.
    """
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, int):
            layout.addSpacing(item)
        elif isinstance(item, QLayout):
            layout.addLayout(item)
        else:
            layout.addWidget(item)
    return layout


def row(*items):
    """Put things next to each other.

    Arguments:
    items -- as in fill()

    Returns:
    A QHBoxLayout.
    """
    out = fill(QHBoxLayout(), *items)
    out.setSpacing(10)
    for i, item in enumerate(items):
        # A long text keeps its width, and only what is left stays empty.
        if isinstance(item, QLabel) and item.wordWrap():
            out.setStretch(i, 100)
    return out


def column(*items):
    """Put things below each other.

    Arguments:
    items -- as in fill()

    Returns:
    A QVBoxLayout.
    """
    out = QVBoxLayout()
    out.setSpacing(8)
    return fill(out, *items)


def page_of(widget):
    """Return the Page that a widget is on, or None.

    Arguments:
    widget -- the widget
    """
    while widget and not isinstance(widget, Page):
        widget = widget.parentWidget()
    return widget


def _pass_focus_on(widget):
    """Give the keyboard to the page before a widget disappears.

    Otherwise Qt gives it to the next button it finds, such as Home, and that
    lights up for no reason.

    Arguments:
    widget -- the widget that is about to go
    """
    focus = QApplication.focusWidget()
    if focus and (focus is widget or widget.isAncestorOf(focus)):
        page = page_of(widget)
        if page:
            page.setFocus()


def replace(layout, old, new):
    """Put a widget in the place of another one.

    Arguments:
    layout -- the layout they are in
    old, new -- the widgets
    """
    _pass_focus_on(old)
    layout.replaceWidget(old, new)
    old.hide()
    old.deleteLater()


def table_view():
    """Make a table for looking: whole rows are chosen, nothing is typed.

    Returns:
    A QTableView without a model.
    """
    out = QTableView()
    out.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
    out.setSelectionMode(QTableView.SelectionMode.SingleSelection)
    out.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
    out.setTabKeyNavigation(False)  # Tab goes on to the next button
    out.setWordWrap(False)
    out.setShowGrid(True)  # lines between the columns, down to the last row
    out.setAlternatingRowColors(True)
    out.verticalHeader().setDefaultSectionSize(32)
    left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    out.horizontalHeader().setDefaultAlignment(left)
    return out


def open_folder(folder):
    """Show a folder in the file manager.

    Arguments:
    folder -- its path
    """
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def clear(layout):
    """Take everything out of a layout.

    Arguments:
    layout -- the layout to empty
    """
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            _pass_focus_on(item.widget())
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


def named(words, field, help_text=""):
    """Put the name of a field above it, and what it is for below it.

    Arguments:
    words -- the name
    field -- the QLineEdit, QComboBox or other widget to fill in
    help_text -- one line of help, or an empty text

    Returns:
    A QVBoxLayout. A screen reader also says the name with the field.
    """
    name = label(words, "strong")
    name.setBuddy(field)
    field.setAccessibleName(words)
    out = column(name, field)
    out.setSpacing(6)
    if help_text:
        field.setAccessibleDescription(help_text)
        out.addWidget(label(help_text, "soft"))
    return out


def name_fields(widget):
    """Give every field without a name the words that stand above it.

    A screen reader then says what a field is for.

    Arguments:
    widget -- the page or window with the fields
    """
    last = ""
    for one in widget.findChildren((QLabel, *FIELDS)):
        if isinstance(one, QLabel):
            if one.property("role") == "strong":
                last = one.text()
            continue
        if one.accessibleName() or isinstance(one.parentWidget(), FIELDS):
            continue  # it has a name, or it is a part of another field
        hint = getattr(one, "placeholderText", lambda: "")()
        one.setAccessibleName(last or hint)


def points(lines):
    """Show short texts as a list with dots.

    Arguments:
    lines -- the texts

    Returns:
    A QVBoxLayout. The second line of a point starts below the first one.
    """
    out = column()
    for line in lines:
        dot = label("\u2022")
        dot.setFixedWidth(DOT)
        one = row(dot, label(line))
        one.setStretch(1, 1)
        one.setAlignment(dot, Qt.AlignmentFlag.AlignTop)
        out.addLayout(one)
    return out


class Card(QFrame):
    """A white block with a border. Its colour can carry a message."""

    def __init__(self, *items, role="card"):
        """Make a card.

        Arguments:
        items -- what is in it, below each other
        role -- "card", "good", "warn" or "danger"
        """
        super().__init__()
        self.setProperty("role", role)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(18, 14, 18, 14)
        self.box.setSpacing(8)
        fill(self.box, *items)


class Flow(QLayout):
    """A row that goes on to the next line when it is full.

    This is what keeps buttons and tags readable in a narrow window.
    """

    # Qt can still ask for the size while Python is clearing the row away.
    items = ()

    def __init__(self, *widgets):
        """Make the row.

        Arguments:
        widgets -- what is in it
        """
        super().__init__()
        self.items = []
        self.setSpacing(8)
        for w in widgets:
            self.addWidget(w)

    def addItem(self, item):
        """Add an item (called by Qt).

        Arguments:
        item -- the QLayoutItem
        """
        self.items.append(item)

    def count(self):
        """Return how many items there are (called by Qt)."""
        return len(self.items)

    def itemAt(self, i):
        """Return an item, or None (called by Qt).

        Arguments:
        i -- its place, from 0
        """
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        """Take an item out and return it, or None (called by Qt).

        Arguments:
        i -- its place, from 0
        """
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def hasHeightForWidth(self):
        """Return True: a narrow row is a high one (called by Qt)."""
        return True

    def heightForWidth(self, width):
        """Return the height at a width (called by Qt).

        Arguments:
        width -- in pixels
        """
        return self._place(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        """Put every item in its place (called by Qt).

        Arguments:
        rect -- the room there is
        """
        super().setGeometry(rect)
        self._place(rect, True)

    def sizeHint(self):
        """Return the size on one line (called by Qt)."""
        sizes = [i.sizeHint() for i in self.items if not i.isEmpty()]
        width = sum(s.width() + self.spacing() for s in sizes)
        return QSize(width, max((s.height() for s in sizes), default=0))

    def minimumSize(self):
        """Return the size of the largest item (called by Qt)."""
        size = QSize()
        for i in self.items:
            size = size.expandedTo(i.minimumSize())
        return size

    def _place(self, rect, move):
        """Work out the lines.

        Arguments:
        rect -- the room there is
        move -- True to also move the items

        Returns:
        The height that is needed.
        """
        x, y, line = rect.x(), rect.y(), []

        def close(line, y):
            """Finish a line: everything on it stands on one middle.

            Arguments:
            line -- (item, x, size) of everything on the line
            y -- where the line starts

            Returns:
            The height of the line.
            """
            high = max((size.height() for _, _, size in line), default=0)
            for item, left, size in line if move else ():
                down = (high - size.height()) // 2
                item.setGeometry(QRect(QPoint(left, y + down), size))
            return high

        for item in self.items:
            if item.isEmpty():
                continue
            size = item.sizeHint()
            # Nothing may stick out, also a button with a very long name.
            size.setWidth(min(size.width(), max(1, rect.width())))
            if line and x + size.width() > rect.right() + 1:
                y += close(line, y) + self.spacing()
                x, line = rect.x(), []
            line.append((item, x, size))
            x += size.width() + self.spacing()
        return y + close(line, y) - rect.y()


ABOVE = 14  # pixels of room above what must stay in sight


class Page(QScrollArea):
    """A page that scrolls and uses the room there is."""

    def __init__(self, width=0):
        """Make an empty page.

        Arguments:
        width -- the widest the content may be, in pixels, for pages with
            text or a form; 0 to use the whole window
        """
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        body = QWidget()
        body.setObjectName("pageBody")
        inner = self.inner = QWidget()
        if width:
            inner.setMaximumWidth(width)
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(28, 24, 28, 28)
        self.box.setSpacing(14)
        outer = QHBoxLayout(body)
        outer.setContentsMargins(0, 0, 0, 0)
        # Every page starts at the same place at the left, however wide its
        # content is, so the eye does not have to look for the start.
        outer.addWidget(inner, 1000)
        outer.addStretch(1)
        self.setWidget(body)

    def widen(self, width):
        """Change how wide the content may be.

        Arguments:
        width -- in pixels
        """
        self.inner.setMaximumWidth(width)

    def showEvent(self, event):
        """Name the fields that have no name yet (called by Qt).

        Arguments:
        event -- the page becoming visible
        """
        super().showEvent(event)
        name_fields(self)

    def top(self):
        """Scroll to the start."""
        self.verticalScrollBar().setValue(0)

    def keep_place(self, draw, anchor=None):
        """Draw a part again without the page jumping.

        Arguments:
        draw -- the function that draws it
        anchor -- returns None, or (widget, pin). The page scrolls so that
            the widget starts at the top: always if pin is True, and
            otherwise only if its start is above the window.
        """
        bar = self.verticalScrollBar()
        before = bar.value()
        self.setUpdatesEnabled(False)
        draw()

        def settle():
            """Go back, once the new parts have their size."""
            found, place = anchor() if anchor else None, before
            if found and found[0]:
                one, pin = found
                spot = one.mapTo(self.widget(), one.rect().topLeft()).y()
                top = max(0, spot - ABOVE)
                place = top if pin else min(before, top)
            bar.setValue(place)
            self.setUpdatesEnabled(True)
            name_fields(self)

        QTimer.singleShot(0, settle)


class Halves(QWidget):
    """Two parts: side by side in a wide window, else below each other."""

    def __init__(self, left, right, wide):
        """Put the parts together.

        Arguments:
        left -- the widgets of the first part
        right -- the widgets of the second part
        wide -- from how many pixels they stand side by side
        """
        super().__init__()
        self.wide = wide
        self.halves = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self.halves.setContentsMargins(0, 0, 0, 0)
        self.halves.setSpacing(28)
        for part in (left, right):
            half = column(*part)
            half.setSpacing(14)
            half.addStretch(1)
            self.halves.addLayout(half, 1)

    def resizeEvent(self, event):
        """Choose how the parts stand (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        turn(self.halves, event.size().width() < self.wide)


class Answer(QPushButton):
    """An answer to choose. A long one goes on to the next line."""

    def __init__(self, text, action):
        """Make the button.

        Arguments:
        text -- the answer
        action -- the function to call, without arguments
        """
        super().__init__()
        self.setProperty("role", "answer")
        self.setAccessibleName(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.words = QLabel(text)
        self.words.setWordWrap(True)
        # A click on the words is a click on the button.
        see_through = Qt.WidgetAttribute.WA_TransparentForMouseEvents
        self.words.setAttribute(see_through)
        self.sign = QLabel()
        self.sign.setFixedWidth(theme.ICON_SIZE.width())
        self.sign.setAttribute(see_through)
        inside = row(self.words, self.sign)
        inside.setStretch(0, 1)
        inside.setContentsMargins(12, 10, 12, 10)
        self.setLayout(inside)
        policy = QSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.clicked.connect(lambda *_: action())

    def hasHeightForWidth(self):
        """Return True: a narrow answer is a high one (called by Qt)."""
        return True

    def heightForWidth(self, width):
        """Return the height at a width (called by Qt).

        Arguments:
        width -- in pixels
        """
        # The border of the style is not part of the layout.
        return self.layout().totalHeightForWidth(width) + 4

    def sizeHint(self):
        """Return the size that fits the words (called by Qt)."""
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        """Return the smallest size (called by Qt)."""
        return self.layout().minimumSize()

    def show_as(self, role, icon=""):
        """Show whether the answer was right.

        Arguments:
        role -- "answer_right", "answer_wrong" or "answer"
        icon -- the name of an icon, or an empty text
        """
        set_role(self, role)
        tone = "danger" if role == "answer_wrong" else "accent"
        size = theme.ICON_SIZE
        self.sign.setPixmap(
            theme.icon(icon, tone).pixmap(size) if icon else QPixmap()
        )


class Cards(QWidget):
    """Cards in as many columns as fit in the window."""

    def __init__(self, cards):
        """Make the columns.

        Arguments:
        cards -- the widgets to show
        """
        super().__init__()
        self.cards, self.columns = list(cards), 0
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(12)
        self._place(1)

    def _place(self, columns):
        """Put the cards in columns.

        Arguments:
        columns -- how many
        """
        if columns == self.columns:
            return
        for i in range(max(columns, self.columns)):
            self.grid.setColumnStretch(i, int(i < columns))
        self.columns = columns
        for i, card in enumerate(self.cards):
            self.grid.addWidget(card, i // columns, i % columns)

    def resizeEvent(self, event):
        """Fit the columns to the window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        self._place(max(1, min(MOST_COLUMNS, self.width() // CARD_WIDTH)))


class Meter(QProgressBar):
    """A bar that shows how much of something there is."""

    def __init__(self, value, most=100, width=120):
        """Make the bar.

        Arguments:
        value -- how much
        most -- what a full bar means
        width -- in pixels, or 0 for all the room there is
        """
        super().__init__()
        self.setTextVisible(False)
        self.setRange(0, max(1, most))
        self.setValue(value)
        if width:
            self.setFixedWidth(width)


class Fold(QWidget):
    """A button that shows or hides what is below it."""

    def __init__(self, more, less, *items):
        """Make it, closed.

        Arguments:
        more -- the words on the button while it is closed
        less -- the words while it is open
        items -- what to show and hide
        """
        super().__init__()
        self.more, self.less = more, less
        self.switch = button(more, self.toggle, "link")
        self.inside = QWidget()
        self.inside.setLayout(column(*items))
        self.inside.layout().setContentsMargins(0, 0, 0, 0)
        self.inside.hide()
        box = column(self.switch, self.inside)
        box.setContentsMargins(0, 0, 0, 0)
        self.setLayout(box)

    def toggle(self):
        """Open it if it is closed, and the other way round."""
        # isHidden and not isVisible: the page itself may not be shown yet
        opened = self.inside.isHidden()
        self.inside.setVisible(opened)
        self.switch.setText(self.less if opened else self.more)


class Chips(QWidget):
    """Buttons of which one is chosen, such as a filter."""

    changed = pyqtSignal(str)

    def __init__(self, choices, start):
        """Make the buttons.

        Arguments:
        choices -- (name, words) pairs
        start -- the name that is chosen first
        """
        super().__init__()
        self.value = start
        self.buttons = {}
        flow = Flow()
        for name, words in choices:
            one = Button(words)
            one.setProperty("role", "chip")
            one.setCheckable(True)
            one.clicked.connect(lambda _, n=name: self.choose(n))
            self.buttons[name] = one
            flow.addWidget(one)
        flow.setContentsMargins(0, 0, 0, 0)
        self.setLayout(flow)
        self._show()

    def _show(self):
        """Mark the button that is chosen."""
        for name, one in self.buttons.items():
            one.setChecked(name == self.value)

    def choose(self, name):
        """Choose a button and tell the page.

        Arguments:
        name -- its name
        """
        self.value = name
        self._show()
        self.changed.emit(name)

    def show_chosen(self, name):
        """Mark a button without telling the page.

        Arguments:
        name -- its name
        """
        self.value = name
        self._show()

    def words(self, name, text):
        """Change the words on a button.

        Arguments:
        name -- its name
        text -- the new words
        """
        self.buttons[name].setText(text)


class Note(QPlainTextEdit):
    """A box for a few lines of text that grows with them."""

    def __init__(self, text="", hint="", lines=3):
        """Make the box.

        Arguments:
        text -- what is in it
        hint -- grey text while it is empty
        lines -- its smallest height in lines
        """
        super().__init__(text)
        self.setPlaceholderText(hint)
        self.setTabChangesFocus(True)
        self.setMaximumWidth(theme.LINE + 160)
        self.lines = lines
        self.textChanged.connect(self._fit)
        self._fit()

    def resizeEvent(self, event):
        """Fit the height again when the lines get another length.

        Arguments:
        event -- the new size (called by Qt)
        """
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self._fit()

    def showEvent(self, event):
        """Fit the height once the letters have their real size.

        Arguments:
        event -- what happened (called by Qt)
        """
        super().showEvent(event)
        self._fit()

    def _fit(self):
        """Make the box as high as its text, up to twelve lines."""
        # For plain text Qt gives the height in lines, with long ones wrapped.
        there = round(self.document().size().height())
        count = min(12, max(self.lines, there))
        self.setFixedHeight(count * self.fontMetrics().lineSpacing() + 28)


def empty(title, text, *buttons):
    """Make the message for a page with nothing on it yet.

    Arguments:
    title -- what is missing
    text -- what to do about it
    buttons -- the next step

    Returns:
    A Card.
    """
    return Card(
        label(title, "heading"),
        label(text, "soft"),
        *([row(*buttons, None)] if buttons else []),
    )


def turn(layout, narrow):
    """Put a row below each other in a narrow window.

    Arguments:
    layout -- a QBoxLayout
    narrow -- True for below each other, False for next to each other
    """
    way = QBoxLayout.Direction
    layout.setDirection(way.TopToBottom if narrow else way.LeftToRight)


def more_button(left, action):
    """Make the button that shows more of a long list.

    Arguments:
    left -- how many are not shown yet
    action -- the function to call

    Returns:
    A QPushButton.
    """
    return button(say("word.more", n=min(left, SHOW)), action)
