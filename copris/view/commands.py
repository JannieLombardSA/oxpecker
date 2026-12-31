"""VIEW: the menu bar, the toolbar and the path at the top of the window.

They follow the guidelines of CERN for a good interface (Antcheva, Brun and
Rademakers): the most used commands stand at the top left, in one place on
every page, and what can't be used now is grey and does not disappear. The
order and the path follow the guidelines of KDE.
"""

from PyQt6.QtCore import QObject, Qt, QTimer
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QTextEdit,
    QToolBar,
)

from ..model.words import raw, say, tip
from . import theme
from .widgets import Flow, button, clear, label, row

QUIET = 4  # looks without a change before something is saved by itself
EVERY = 300  # milliseconds between two looks at what can be done
WORDS = 1000  # pixels: in a narrower window only the icons are shown
_BAR = (
    ("back", "forward", "home"),
    ("save", "undo", "redo"),
    ("print", "delete"),
    ("find", "help"),
)  # the groups of the toolbar
_ICONS = {"back": "arrow_left", "forward": "arrow_right", "delete": "bin"}
_KEYS = {
    "back": "Alt+Left",
    "forward": "Alt+Right",
    "home": "Alt+Home",
    "save": "Ctrl+S",
    "print": "Ctrl+P",
    "find": "Ctrl+F",
    "help": "F1",
    "close": "Ctrl+W",
    "new_document": "Ctrl+N",
    "open": "Ctrl+O",
    "quit": "Ctrl+Q",
    "full": "F11",
}
_EDITS = {
    "undo": "Ctrl+Z",
    "redo": "Ctrl+Shift+Z",
    "cut": "Ctrl+X",
    "copy": "Ctrl+C",
    "paste": "Ctrl+V",
    "all": "Ctrl+A",
}  # a text field takes these keys itself
_TEXTS = (QPlainTextEdit, QTextEdit)


def _is_text(widget):
    """Return True if a person can type in a widget.

    Arguments:
    widget -- the widget, or None
    """
    return isinstance(widget, (QLineEdit, *_TEXTS))


def _has(widget, what):
    """Return True if a text field can undo or redo something.

    Arguments:
    widget -- the field, or None
    what -- "undo" or "redo"
    """
    if not _is_text(widget) or widget.isReadOnly():
        return False
    of = widget.document() if isinstance(widget, _TEXTS) else widget
    return getattr(of, f"is{what.capitalize()}Available")()


PATH_HIGH = 26  # pixels, so that nothing moves from page to page


class TopLine(QFrame):
    """Back, or the path to what is open, and whether it is saved."""

    def __init__(self, go, back):
        """Make the line.

        Arguments:
        go -- called with the load of the level that was pressed
        back -- goes to the place before this one
        """
        super().__init__()
        self.setObjectName("path")
        self.go, self.shown = go, None
        self.parts = Flow()
        self.state = label("", "soft", wide=True)
        self.state.setWordWrap(False)
        self.state.setProperty("plain", False)  # always on one line
        self.back = button(say("bar.words.back"), back, "back", "arrow_left")
        self.back.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        line = row(self.back, self.parts, self.state)
        line.setStretch(1, 1)
        line.setContentsMargins(16, 4, 24, 4)
        self.setLayout(line)
        self.setFixedHeight(PATH_HIGH + 16)

    def show_back(self, may_go, state):
        """Show only the button Back.

        Arguments:
        may_go -- True if there is a place to go back to
        state -- whether everything is saved, in words
        """
        self.show_path([], state)
        self.back.setVisible(True)
        self.back.setEnabled(may_go)

    def show_path(self, levels, state):
        """Show a path, if it is another one than before.

        Arguments:
        levels -- (words, load) of every level, from the page downwards
        state -- whether everything is saved, in words
        """
        self.back.setVisible(False)  # the toolbar has it
        self.state.setText(state)
        if levels == self.shown:
            return
        self.shown = levels
        clear(self.parts)
        for i, (text, load) in enumerate(levels):
            short = text if len(text) < 48 else f"{text[:46]}\u2026"
            if i == len(levels) - 1:
                last = label(short, "strong", wide=True)
                last.setWordWrap(False)
                last.setMinimumHeight(PATH_HIGH)
                self.parts.addWidget(last)
                continue
            one = button(short, lambda x=load: self.go(x), "link")
            one.setMinimumHeight(PATH_HIGH)
            one.setToolTip(say("bar.up", name=text))
            self.parts.addWidget(one)
            self.parts.addWidget(label("\u203a", "soft"))


class Commands(QObject):
    """Every command, once. The menus and the toolbar show the same ones."""

    def __init__(self, window):
        """Make the bars.

        Arguments:
        window -- the main window
        """
        super().__init__(window)
        self.nav, self.actions = window, {}
        self.now = {}  # what can be done on the page now
        for name, words in raw("bar.words").items():
            self._make(name, words)
        self._make_menus()
        self.bar = self._make_bar()
        self.path = TopLine(self.nav.go_up, lambda: self.do("back"))
        self.typed = ("", 0)  # what was not saved yet, and for how long
        self.timer = QTimer(self, interval=EVERY)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    # ---- making them ----
    def _make(self, name, words):
        """Make one command.

        Arguments:
        name -- its name in "bar.words"
        words -- the words on it
        """
        one = QAction(words, self.nav)
        if name in _KEYS:
            one.setShortcut(QKeySequence(_KEYS[name]))
        if name in _EDITS:
            # Only shown: with a real shortcut a text would never get it.
            one.setText(f"{words}\t{_EDITS[name]}")
            one.setIconText(words)
        keys = _KEYS.get(name) or _EDITS.get(name)
        text = tip(words) or words.rstrip("\u2026")
        one.setToolTip(f"{text} ({keys})" if keys else text)
        one.triggered.connect(lambda _on, n=name: self.do(n))
        self.actions[name] = one
        self.nav.addAction(one)

    def _make_menus(self):
        """Fill the menu bar."""
        menus = self.nav.menuBar()
        # Inside the window on every desktop, also where it could be elsewhere
        menus.setNativeMenuBar(False)
        for title, names in raw("bar.menus").items():
            menu = QMenu(title, menus)
            for name in names:
                if name == "-":
                    menu.addSeparator()
                elif name == "pages":
                    self._add_pages(menu)
                else:
                    menu.addAction(self.actions[name])
            menu.aboutToShow.connect(self.refresh)
            menus.addMenu(menu)

    def _add_pages(self, menu):
        """Put every page in a menu.

        Arguments:
        menu -- the menu
        """
        for i, name in enumerate(self.nav.buttons):
            one = QAction(say(f"nav.{name}"), menu)
            one.setShortcut(QKeySequence(f"Ctrl+{(i + 1) % 10}"))
            one.triggered.connect(lambda _on, n=name: self.nav.go(n))
            menu.addAction(one)
            self.nav.addAction(one)

    def _make_bar(self):
        """Return the toolbar."""
        out = QToolBar(say("bar.name"))
        out.setObjectName("commands")
        out.setMovable(False)
        out.setIconSize(theme.ICON_SIZE)
        # The bar can't be put away by accident with a right-click.
        out.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        for group in _BAR:
            if out.actions():
                out.addSeparator()
            for name in group:
                out.addAction(self.actions[name])
                one = out.widgetForAction(self.actions[name])
                one.setCursor(Qt.CursorShape.PointingHandCursor)
                # The field that is typed in must keep the keyboard.
                one.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        return out

    def draw_icons(self):
        """Draw the icons in the colours of the look."""
        for name in (n for group in _BAR for n in group):
            sign = _ICONS.get(name, name)
            icon = theme.icon(sign, "accent")
            grey = theme.icon(sign, "line").pixmap(theme.ICON_SIZE)
            icon.addPixmap(grey, icon.Mode.Disabled)
            self.actions[name].setIcon(icon)

    def fit(self, width):
        """Show the words beside the icons if there is room.

        Arguments:
        width -- of the window, in pixels
        """
        styles = Qt.ToolButtonStyle
        with_words = styles.ToolButtonTextBesideIcon
        self.bar.setToolButtonStyle(
            with_words if width >= WORDS else styles.ToolButtonIconOnly
        )

    # ---- what can be done now ----
    def refresh(self):
        """Look where the person is and what can be done there."""
        nav = self.nav
        page = nav.pages.get(nav.here)
        if not page:
            return
        nav.note_spot()
        self.now = page.can()
        field = QApplication.focusWidget()
        texts = _is_text(field)
        allowed = {
            "back": nav.history.can(-1) or "in_back" in self.now,
            "forward": nav.history.can(1) or "in_forward" in self.now,
            "undo": _has(field, "undo")
            or "undo" in self.now
            or bool(nav.removed),
            "redo": _has(field, "redo") or "redo" in self.now,
            "cut": texts or "edit" in self.now,
            "copy": texts or "edit" in self.now,
            "paste": texts or "edit" in self.now,
            "all": texts or "edit" in self.now,
            "print": "print" in self.now,
            "delete": "delete" in self.now,
            "find": "find" in self.now,
            "close": len(nav.levels()) > 1,
        }
        for name, on in allowed.items():
            self.actions[name].setEnabled(bool(on))
        self._show_bars(page, bool(allowed["back"]))
        self._keep_soon(page)

    def _show_bars(self, page, may_go):
        """Show the menu and the toolbar only where someone works with them.

        Arguments:
        page -- the page that is shown
        may_go -- True if there is a place to go back to
        """
        with_tools = page.has_tools
        for one in (self.nav.menuBar(), self.bar):
            if one.isHidden() == with_tools:
                one.setVisible(with_tools)
        if with_tools:
            self.path.show_path(self.nav.levels(), page.saved_state())
        else:
            self.path.show_back(may_go, page.saved_state())

    def _keep_soon(self, page):
        """Save what was typed on a page that has no button for it.

        Arguments:
        page -- the page that is shown
        """
        if not page.keeps_itself or page.saved_state() != say("bar.not_yet"):
            self.typed = ("", 0)
            return
        now, (before, times) = page.unsaved(), self.typed
        self.typed = (now, times + 1 if now == before else 0)
        if self.typed[1] >= QUIET:
            page.keep()
            self.typed = ("", 0)

    def do(self, name):
        """Do a command.

        Arguments:
        name -- its name in "bar.words"
        """
        own = getattr(self, f"_{name}", None)
        if own:
            own()
        elif name in ("cut", "copy", "paste", "all"):
            self._edit(name)
        elif name in self.now:
            self.now[name]()
        elif name not in ("print", "delete", "find"):
            getattr(self.nav, f"do_{name}")()
        self.refresh()

    def _back(self):
        """Go back: first inside the page, as in a web page."""
        self.now.get("in_back", lambda: self.nav.travel(-1))()

    def _forward(self):
        """Go forward again."""
        self.now.get("in_forward", lambda: self.nav.travel(1))()

    def _home(self):
        """Go to the first page."""
        self.nav.go("home")

    def _save(self):
        """Save everything, and say so."""
        field = QApplication.focusWidget()
        if isinstance(field, QLineEdit):
            field.editingFinished.emit()  # it saves when it is left
        self.nav.pages[self.nav.here].keep()
        self.nav.tell(say("bar.saved"))

    def _undo(self):
        """Undo in the field, on the page, or what was taken out last."""
        self._turn_back("undo")

    def _redo(self):
        """Do again what was undone."""
        self._turn_back("redo")

    def _turn_back(self, what):
        """Undo or redo.

        Arguments:
        what -- "undo" or "redo"
        """
        field = QApplication.focusWidget()
        if _has(field, what):
            getattr(field, what)()
        elif what in self.now:
            self.now[what]()
        elif what == "undo" and self.nav.removed:
            self.nav.put_back()

    def _edit(self, name):
        """Cut, copy, paste or choose everything.

        Arguments:
        name -- "cut", "copy", "paste" or "all"
        """
        field = QApplication.focusWidget()
        if _is_text(field):
            getattr(field, "selectAll" if name == "all" else name)()
        elif "edit" in self.now:
            self.now["edit"](name)
