"""VIEW: read a paper, and get a summary of it beside the text."""

from PyQt6.QtCore import QEvent, QPoint, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QDesktopServices,
    QImage,
    QKeySequence,
    QPixmap,
    QShortcut,
    QTextCursor,
    QTextDocument,
)
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTextBrowser,
    QWidget,
)

from ...model.words import say
from ...viewmodel.cited_vm import CitedViewModel
from ...viewmodel.reader_vm import ReaderViewModel
from ...viewmodel.summary_vm import SummaryViewModel
from ...viewmodel.talk_vm import TalkViewModel
from .. import theme
from ..place import Place
from ..split import Split
from ..widgets import Chips, Flow, button, column, empty, label, set_role
from .assistant_panel import AssistantPanel

try:
    from ..printed import PrintedPages
except ImportError:
    # The package python3-pyqt6.qtpdf is missing. Easy reading still works.
    PrintedPages = None

BOOK, PAGES = "book", "pages"
# Paper colours of the book view: background and text
LOOKS = {
    "light": ("#ffffff", "#2b2520"),
    "sepia": ("#f4ecd8", "#43341f"),
    "dark": ("#1e1f22", "#d6d6d6"),
}
SHARES = [62, 38]  # percent of the room for the paper and the summary
NARROW = 760  # pixels; below this the summary goes under the text


class ReaderPage(Place, QWidget):
    """The paper as a book or as printed pages, with a summary beside it."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.setObjectName("page")
        self.nav, self.vm = nav, ReaderViewModel(app, nav.projects)
        summary = SummaryViewModel(app, nav.projects)
        talk = TalkViewModel(app, summary, nav.projects)
        cited = CitedViewModel(app, nav.projects, nav.guided)
        self.pictures = {}  # for easy reading
        self.room = 0  # the width that the pictures were made for
        self.shared = False  # True once the summary got its part of the room
        self.wide = -1  # the width for which the place in the book is right
        self.title = label("", "strong", wide=True)
        self.refit = QTimer(self, singleShot=True, interval=250)
        self.refit.timeout.connect(self._refit)
        self.book = QTextBrowser()
        self.book.setOpenLinks(False)
        self.book.anchorClicked.connect(self._open_picture)
        self.book.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.book.customContextMenuRequested.connect(self._menu)
        # A scroll bar that comes and goes would change the width of the text.
        self.book.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        )
        bar = self.book.verticalScrollBar()
        bar.valueChanged.connect(self._scrolled)
        bar.actionTriggered.connect(self._scrolls)
        self.book.viewport().installEventFilter(self)
        # The place is saved while the person reads, so it is not lost if
        # the app or the computer stops.
        self.saver = QTimer(self, singleShot=True, interval=800)
        self.saver.timeout.connect(self.remember)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.book)
        self._make_bar()
        if PrintedPages:
            self._make_pages()
        self.vm.book_ready.connect(self._book_ready)
        self.vm.words_ready.connect(self._words_ready)
        self.panel = AssistantPanel(
            summary, talk, cited, nav, self.show_sentence
        )
        self.panel.hide()
        self.split = Split(self.stack, self.panel)
        self.split.splitterMoved.connect(lambda *_: self.refit.start())
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        self.nothing = empty(
            say("reader.empty_title"),
            say("reader.empty_text"),
            button(
                say("nav.library"),
                lambda: nav.go("library"),
                "main",
                "library",
            ),
        )
        self.whole = QWidget()
        self.whole.setLayout(column(self.title, self.bar, self.split))
        self.whole.layout().setStretch(2, 1)
        self.lobby = QWidget()  # shown while no paper is open
        self.lobby.setLayout(
            column(label(say("nav.reader"), "title"), self.nothing, None)
        )
        self.lobby.layout().setContentsMargins(8, 10, 8, 0)
        self.lobby.layout().setSpacing(14)
        self.setLayout(column(self.lobby, self.whole))
        self.layout().setContentsMargins(20, 14, 20, 14)
        self.whole.hide()
        self._style()

    def _make_bar(self):
        """Make the row of controls above the text."""
        modes = [(BOOK, say("reader.book"))]
        if PrintedPages:
            modes.insert(0, (PAGES, say("reader.pages")))
        start = self.vm.way if self.vm.way in dict(modes) else BOOK
        self.mode = Chips(modes, start)
        self.mode.changed.connect(self._set_mode)
        smaller = button(say("reader.smaller"), lambda: self._resize(-1))
        larger = button(say("reader.larger"), lambda: self._resize(1))
        self.look = QComboBox()
        self.look.setAccessibleName(say("reader.looks_name"))
        for name in LOOKS:
            self.look.addItem(say(f"reader.looks.{name}"), name)
        self.look.setCurrentIndex(max(0, self.look.findData(self.vm.look)))
        self.look.currentIndexChanged.connect(self._set_look)
        self.page = QSpinBox()
        self.page.setPrefix(say("reader.page"))
        self.find = QLineEdit(placeholderText=say("reader.find"))
        self.find.setMaximumWidth(210)
        self.find.setAccessibleName(say("reader.find"))
        self.find.setToolTip(say("reader.find_tip"))
        self.page.setAccessibleName(say("reader.page").strip())
        self.find.returnPressed.connect(self.find_next)
        self.hits = QLabel()
        self.sum_button = button(
            say("reader.summarise"), self._toggle_summary, "main", "summary"
        )
        self.refs_button = button(
            say("talk.cited"), self._show_references, "", "library"
        )
        self.bar = QWidget()
        self.bar.setLayout(
            Flow(
                self.mode,
                smaller,
                larger,
                self.look,
                self.page,
                self.hits,
                self.find,
                self.sum_button,
                self.refs_button,
            )
        )
        self.bar.layout().setContentsMargins(0, 0, 0, 0)
        QShortcut(
            QKeySequence.StandardKey.Find, self, activated=self.find.setFocus
        )

    def _make_pages(self):
        """Make the view with the printed pages."""
        self.view = PrintedPages(self.vm.marking)
        self.view.turned.connect(self._page_turned)
        self.view.moved.connect(self._pages_moved)
        self.view.found.connect(self._show_hits)
        self.page.valueChanged.connect(self._go_to)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._pages_menu)
        self.stack.addWidget(self.view)

    # ---- for the bars at the top ----
    @property
    def has_tools(self):
        """Return True while a paper is open."""
        return self.is_open

    def spot(self):
        """Return the paper that is open."""
        paper = self.vm.paper if self.is_open else None
        return (self.vm.path, paper) if paper else (None, None)

    def go_to(self, load):
        """Open a paper again.

        Arguments:
        load -- the paper dictionary, or None if none was open

        Returns:
        False if its PDF is gone.
        """
        if not load or (self.is_open and load is self.vm.paper):
            return True
        path = self.nav.app.pdf_of(load)
        return bool(path) and self.open(load, path)

    def path(self):
        """Return the title of the paper."""
        return [(self.vm.paper["title"], None)] if self.is_open else []

    def can(self):
        """Return what can be done with the paper."""
        if not self.is_open:
            return {}
        file = QUrl.fromLocalFile(str(self.vm.path))
        return {
            "find": self.find.setFocus,
            # The program of the computer for PDFs prints it.
            "print": lambda: QDesktopServices.openUrl(file),
        }

    # ---- opening ----
    def open(self, paper, path):
        """Open a paper where the person stopped last time.

        Arguments:
        paper -- the paper dictionary
        path -- its PDF

        Returns:
        True, or False if the PDF is gone.
        """
        self.remember()
        if not self.vm.open(paper, path):
            return False
        self.title.setText(paper["title"])
        self.find.clear()
        self.lobby.hide()
        self.whole.show()
        self.pictures = {}
        self._write_book()
        place = self.vm.page
        if PrintedPages:
            n = self.view.open(path, self.vm.marking)
            self.page.blockSignals(True)
            self.page.setRange(1, max(1, n))
            self.page.setSuffix(say("reader.of", n=n))
            self.page.setValue(int(place) + 1)
            self.page.blockSignals(False)
            self.view.go_to_place(place)
        self._show_mode()
        self.vm.load()
        self.panel.open(paper, self.vm.path)
        return True

    def _words_ready(self):
        """Let the person highlight text, now that its places are known."""
        if PrintedPages:
            self.view.set_marking(self.vm.marking)

    # ---- easy reading ----
    def _book_ready(self):
        """Show the paper for easy reading, now that it is worked out."""
        self.pictures = {i: QImage(f) for i, f in self.vm.pictures.items()}
        self._write_book()

    def _write_book(self):
        """Put the paper in the easy-reading view, where the person was."""
        self.wide = -1  # what the scroll bar does now is not the person
        document = self.book.document()
        kind = QTextDocument.ResourceType.ImageResource
        document.clear()
        for i, picture in self.pictures.items():
            document.addResource(kind, QUrl(f"picture:{i}"), picture)
        sizes = {i: (p.width(), p.height()) for i, p in self.pictures.items()}
        room = max(200, self.book.viewport().width() - 30)
        self.room = room
        self.book.setHtml(self.vm.html(sizes, room))
        # Lay the text out now, or the place to go to is not known yet.
        document.documentLayout().documentSize()
        self._to_spot()

    def _to_spot(self):
        """Go to where the person was in easy reading."""
        self.wide = -1
        bar = self.book.verticalScrollBar()
        if self.vm.blocks and self.vm.spot:
            place = QTextCursor(self.book.document())
            last = self.book.document().characterCount() - 1
            place.setPosition(min(last, round(self.vm.spot * last)))
            bar.setValue(bar.value() + self.book.cursorRect(place).top())
        else:
            bar.setValue(0)
        self.wide = self.book.viewport().width()

    def _scrolls(self, _action):
        """Fit the text first if someone scrolls before that was done.

        Otherwise the page would jump back a moment later.

        Arguments:
        _action -- what the person does with the scroll bar
        """
        if self.refit.isActive():
            self.refit.stop()
            self._refit()

    def _scrolled(self, _value):
        """Remember where the person is in easy reading.

        Arguments:
        _value -- the scroll bar, which is not needed: the same letter is
            at another height when the text gets another width
        """
        if not self.vm.blocks or self.wide != self.book.viewport().width():
            return  # the text is still loading, or getting another width
        first = self.book.cursorForPosition(QPoint(2, 2)).position()
        last = max(1, self.book.document().characterCount() - 1)
        self.vm.spot = first / last
        self.saver.start()

    def _pages_moved(self):
        """Remember where the person is on the printed pages."""
        self.vm.page = self.view.at
        self.saver.start()

    def _refit(self):
        """Fit the pictures to the new width of the text."""
        self._margins()
        room = max(200, self.book.viewport().width() - 30)
        if self.vm.blocks and room == self.room:
            self._to_spot()
        elif self.vm.blocks:
            place = self.book.textCursor()
            start, end = place.anchor(), place.position()
            self._write_book()
            # What was highlighted stays highlighted.
            place = self.book.textCursor()
            place.setPosition(start)
            place.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            self.wide = -1
            self.book.setTextCursor(place)
            self._to_spot()

    def _open_picture(self, url):
        """Show a figure or table as large as it is.

        Arguments:
        url -- "picture:3"
        """
        name = url.toString().partition(":")[2]
        picture = self.pictures.get(int(name)) if name.isdigit() else None
        if picture is None:
            return
        window = QDialog(self)
        window.setWindowTitle(say("reader.picture"))
        shown = QLabel()
        shown.setPixmap(QPixmap.fromImage(picture))
        area = QScrollArea()
        area.setWidget(shown)
        window.setLayout(column(area))
        window.resize(
            min(1200, picture.width() + 60), min(850, picture.height() + 60)
        )
        window.exec()

    @property
    def is_open(self):
        """Return True if there is a paper to read."""
        return self.lobby.isHidden()

    def refresh(self):
        """Bring the page up to date before it is shown."""

    def remember(self):
        """Save where the person stopped reading."""
        self.saver.stop()
        self.vm.remember()

    # ---- how it looks ----
    def _style(self):
        """Give the book view its colours and letter size."""
        back, ink = LOOKS[self.look.currentData()]
        size = self.vm.size
        # The one style that is not in the style file, because the person
        # sets it: the paper colour and the letter size.
        self.book.setStyleSheet(
            f"QTextBrowser {{background:{back}; color:{ink}; "
            f"font-size:{size}pt; border:none}}"
        )
        self.book.document().setDefaultStyleSheet(
            f"p {{line-height:150%; margin:0 0 {size}px 0; "
            f"text-align:justify}}"
            f"h1 {{font-size:{round(size * 1.35)}pt; margin:0 0 {size}px 0}}"
            f"h2 {{font-size:{round(size * 1.2)}pt; "
            f"margin:{size * 2}px 0 {size // 2}px 0}}"
            f"h3 {{font-size:{round(size * 1.05)}pt; "
            f"margin:{size}px 0 {size // 2}px 0}}"
            f".small, .caption {{font-size:{max(8, size - 2)}pt}}"
            f".caption {{font-weight:600; margin-bottom:{size * 2}px}}"
            f".picture {{line-height:100%; margin:{size}px 0}}"
        )
        self._margins()
        self._write_book()

    def _margins(self):
        """Keep the lines at about 60 letters, also in a wide window."""
        width = self.vm.size * 48  # pixels
        side = max(16, (self.book.width() - width) // 2)
        self.book.setViewportMargins(side, 12, side, 12)

    def resizeEvent(self, event):
        """Fit the text to the window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        # A narrow window has no room for text and summary side by side.
        way = Qt.Orientation
        narrow = self.width() < NARROW
        self.split.setOrientation(way.Vertical if narrow else way.Horizontal)
        self._margins()
        self.refit.start()

    def eventFilter(self, watched, event):
        """Go back to the same place when the text got another width.

        Arguments:
        watched -- the part of the window with the text
        event -- what happened to it (called by Qt)

        Returns:
        False: the text itself also has to know.
        """
        if event.type() == QEvent.Type.Resize:
            self.refit.start()
        return super().eventFilter(watched, event)

    def _resize(self, step):
        """Make the text or the pages larger or smaller.

        Arguments:
        step -- 1 or -1
        """
        if self.stack.currentIndex() == 0:
            self.vm.resize(step)
            self._style()
            return
        self.view.resize_pages(step)

    def _set_look(self, _index):
        """Change the colours of the book view.

        Arguments:
        _index -- the place of the choice, which is not needed
        """
        self.vm.look = self.look.currentData()
        self._style()

    def _set_mode(self, name):
        """Switch between book and pages.

        Arguments:
        name -- BOOK or PAGES
        """
        self.vm.way = name
        self._show_mode(name)

    def _show_mode(self, name=None):
        """Show the chosen view and only the controls that belong to it.

        Arguments:
        name -- BOOK or PAGES, or None for the one that is chosen
        """
        name = name or self.mode.value
        book = name == BOOK
        self.stack.setCurrentIndex(0 if book else 1)
        self.look.setVisible(book)
        self.page.setVisible(not book)
        self.hits.clear()

    # ---- moving about ----
    def _go_to(self, number):
        """Go to a printed page.

        Arguments:
        number -- the page, from 1
        """
        self.view.go_to(number - 1)

    def _page_turned(self, number):
        """Show which page is in view.

        Arguments:
        number -- the page, from 0
        """
        self.page.blockSignals(True)
        self.page.setValue(number + 1)
        self.page.blockSignals(False)

    def find_next(self):
        """Go to the next place where the words are."""
        words = self.find.text().strip()
        if not words:
            return
        if self.stack.currentIndex() == 0:
            here = self.book.find(words) or self._find_from_start(words)
            text = self.book.toPlainText().lower()
            n = text.count(words.lower()) if here else 0
            self._show_hits(n)
        else:
            self.view.find(words)

    def _find_from_start(self, words):
        """Look for words from the start of the book view.

        Arguments:
        words -- what to look for

        Returns:
        True if they were found.
        """
        self.book.moveCursor(QTextCursor.MoveOperation.Start)
        return self.book.find(words)

    def _show_hits(self, n):
        """Show how often the words are on the printed pages.

        Arguments:
        n -- how often
        """
        none = say("reader.not_found") if self.find.text().strip() else ""
        self.hits.setText(say("reader.hits", n=n) if n else none)

    # ---- explaining ----
    def _menu(self, place):
        """Show the menu for text that is highlighted in easy reading.

        Arguments:
        place -- where the person right-clicked
        """
        cursor = self.book.textCursor()
        # Qt marks the end of a paragraph with U+2029.
        text = cursor.selectedText().replace("\u2029", " ").strip()
        around = cursor.block().text()
        spot = self.book.viewport().mapToGlobal(place)
        self._show_menu(text, around, self.vm.page_of(text), spot)

    def _pages_menu(self, place):
        """Show the menu for text that is highlighted on a printed page.

        Arguments:
        place -- where the person right-clicked
        """
        spot = self.view.mapToGlobal(place)
        text, page = self.view.text(), self.view.page_of_text()
        self._show_menu(text, self.view.around(), page, spot)

    def _show_menu(self, text, around, page, spot):
        """Show what can be done with highlighted text.

        Arguments:
        text -- what is highlighted, or an empty text
        around -- the text around it
        page -- the page it stands on, or 0
        spot -- where to show the menu
        """
        menu = QMenu(self)
        if not text:
            menu.addAction(say("explain.menu_none")).setEnabled(False)
            menu.exec(spot)
            return
        menu.addAction(say("explain.menu"), lambda: self.explain(text, around))
        menu.addAction(
            say("explain.copy"),
            lambda: QApplication.clipboard().setText(text),
        )
        self.nav.project_menu(
            menu.addMenu(say("project.quote")),
            lambda number, section: self.vm.quote(number, text, page, section),
        )
        menu.exec(spot)

    def explain(self, text, around=""):
        """Explain a text beside the paper.

        Arguments:
        text -- what was highlighted
        around -- the paragraph it stands in
        """
        hidden = self.panel.isHidden()
        self.panel.explain(text, around)
        if hidden:
            self._toggle_summary()

    # ---- summary ----
    def _toggle_summary(self):
        """Show or hide the summary."""
        show = self.panel.isHidden()
        self.panel.setVisible(show)
        if show and not self.shared:
            # Only the first time: after that the person may have moved it.
            self.shared = True
            flat = self.split.orientation() == Qt.Orientation.Horizontal
            room = self.split.width() if flat else self.split.height()
            self.split.setSizes([room * part // 100 for part in SHARES])
        key = "reader.hide" if show else "reader.summarise"
        self.sum_button.setText(say(key))
        set_role(self.sum_button, "" if show else "main")
        # The icon has the colour that belongs to the role.
        sign = ("summary", "accent" if show else "on_accent")
        self.sum_button.setProperty("sign", sign)
        self.sum_button.setIcon(theme.icon(*sign))
        self.refs_button.setVisible(not show)  # the panel has it too
        if show:
            self.panel.start()
        self.refit.start()

    def _show_references(self):
        """Show what the paper refers to, beside the paper."""
        hidden = self.panel.isHidden()
        self.panel.show_references()
        if hidden:
            self._toggle_summary()

    def show_sentence(self, sentence, page):
        """Show where a sentence stands in the paper.

        Arguments:
        sentence -- its text
        page -- its page, from 1
        """
        # The PDF can break a sentence differently, so a few words from its
        # start are enough to find it.
        words = sentence.split()
        if self.stack.currentIndex() == 1:
            self.view.go_to(page - 1)
            self.find.setText(" ".join(words[:5]))
            self.view.find(self.find.text())
            return
        if self._find_from_start(" ".join(words[:7])):
            self.book.setFocus()
        elif PrintedPages:
            self.mode.choose(PAGES)
            self.view.go_to(page - 1)
