"""VIEW: the text editor, a page that comes with the app.

It is made in the folder "editor" and runs in Qt WebEngine. It has nothing to
do with the page for browsing: it has its own profile that is kept nowhere,
it can only read its own files, and every request to the internet is refused.
"""

import base64
import json
from pathlib import Path

from PyQt6.QtCore import (
    QEvent,
    QObject,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget

from ..model.words import say
from . import theme

_HOME = Path(__file__).resolve().parent.parent / "resources" / "editor"
_START = 30000  # milliseconds; if it is not there by then, something is wrong
# The colours of the editor, and what they are called in theme.json
_COLOURS = {
    "--background": "card",
    "--foreground": "ink",
    "--card": "card",
    "--card-foreground": "ink",
    "--popover": "card",
    "--popover-foreground": "ink",
    "--primary": "accent",
    "--primary-foreground": "on_accent",
    "--muted": "page",
    "--muted-foreground": "soft",
    "--accent": "tint",
    "--accent-foreground": "ink",
    "--border": "line",
    "--input": "line",
    "--ring": "accent",
}


class Bridge(QObject):
    """What the editor can tell the app. Its names are used in editor.jsx."""

    started = pyqtSignal()
    changed = pyqtSignal()
    given = pyqtSignal(int, bytes)  # ticket, the document
    codes = pyqtSignal(str)
    marked = pyqtSignal(str)  # the text that is highlighted
    at_page = pyqtSignal(int, int)
    wrong = pyqtSignal(str)
    link = pyqtSignal(str)

    @pyqtSlot()
    def ready(self):
        """The editor can take a document."""
        self.started.emit()

    @pyqtSlot()
    def touched(self):
        """Something was typed."""
        self.changed.emit()

    @pyqtSlot(int, str)
    def saved(self, ticket, data):
        """Here is the document that was asked for.

        Arguments:
        ticket -- the number of the question
        data -- the document as base64 text, empty if that failed
        """
        self.given.emit(ticket, base64.b64decode(data))

    @pyqtSlot(str)
    def cited(self, codes):
        """These citations are in the text now.

        Arguments:
        codes -- their codes in the order of the text, as JSON
        """
        self.codes.emit(codes)

    def told_codes(self, codes):
        """The same, for the light editor, which is not a web page.

        Arguments:
        codes -- a list of codes
        """
        self.codes.emit(json.dumps(codes))

    @pyqtSlot(str)
    def selected(self, text):
        """This is highlighted.

        Arguments:
        text -- the text, empty if nothing is
        """
        self.marked.emit(text)

    @pyqtSlot(int, int)
    def pages(self, page, total):
        """This page is shown.

        Arguments:
        page -- its number
        total -- how many there are
        """
        self.at_page.emit(page, total)

    @pyqtSlot(str)
    def failed(self, text):
        """The editor had a problem.

        Arguments:
        text -- what it said
        """
        self.wrong.emit(text)

    @pyqtSlot(str)
    def follow(self, address):
        """A link in the text was opened.

        Arguments:
        address -- where it leads
        """
        self.link.emit(address)


def _guard(kind):
    """Make the class that refuses every request to the outside.

    Arguments:
    kind -- QWebEngineUrlRequestInterceptor, only loaded when it is needed

    Returns:
    The class.
    """
    own = QUrl.fromLocalFile(str(_HOME)).toString() + "/"
    inside = (own, "qrc:/qtwebchannel/", "data:", "blob:")

    class Guard(kind):
        """Lets the editor read its own files and nothing else."""

        def interceptRequest(self, info):
            """Decide about a request (called by Qt).

            Arguments:
            info -- what is asked for
            """
            address = info.requestUrl().toString()
            # Qt writes the address of its own files with one slash or three.
            address = address.replace("qrc:///", "qrc:/")
            info.block(not address.startswith(inside))

    return Guard


class EditorView(QWidget):
    """The editor. It is loaded for a document, and released after it."""

    failed = pyqtSignal(str)
    crashed = pyqtSignal()

    def __init__(self):
        """Start without the engine."""
        super().__init__()
        self.setObjectName("page")
        self.web = self.profile = self.guard = None
        self.is_ready, self.waiting = False, None
        self.bridge = Bridge(self)
        self.bridge.started.connect(self._started)
        self.bridge.wrong.connect(self.failed)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.late = QTimer(self, singleShot=True, interval=_START)
        self.late.timeout.connect(
            lambda: self.failed.emit(say("write.no_start"))
        )

    # ---- the engine ----
    def _load(self):
        """Load the engine and the page.

        Returns:
        False if the engine is not installed.
        """
        try:
            from PyQt6.QtWebChannel import QWebChannel
            from PyQt6.QtWebEngineCore import (
                QWebEnginePage,
                QWebEngineProfile,
                QWebEngineSettings,
                QWebEngineUrlRequestInterceptor,
            )
            from PyQt6.QtWebEngineWidgets import QWebEngineView
        except ImportError:
            return False
        self.profile = QWebEngineProfile(self)  # without a name: not kept
        self.guard = _guard(QWebEngineUrlRequestInterceptor)()
        self.profile.setUrlRequestInterceptor(self.guard)
        self.web = QWebEngineView()
        page = QWebEnginePage(self.profile, self.web)
        page.setBackgroundColor(theme.qcolour("page"))
        self.web.setPage(page)
        # The editor has its own menu for the right mouse button.
        self.web.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        may = QWebEngineSettings.WebAttribute
        for one in (
            may.LocalContentCanAccessFileUrls,  # its own letter types
            may.JavascriptCanAccessClipboard,
            may.JavascriptCanPaste,
        ):
            page.settings().setAttribute(one, True)
        channel = QWebChannel(page)
        channel.registerObject("bridge", self.bridge)
        page.setWebChannel(channel)
        page.renderProcessTerminated.connect(self._ended)
        self.box.addWidget(self.web)
        self.web.setUrl(QUrl.fromLocalFile(str(_HOME / "index.html")))
        self.late.start()
        return True

    def _ended(self, how, _code):
        """React when the engine stops by itself (called by Qt).

        Arguments:
        how -- the reason
        _code -- its number
        """
        if how.name != "NormalTerminationStatus":
            self.release()
            # Later: the engine may not be taken apart while it reports.
            QTimer.singleShot(0, self.crashed.emit)

    def release(self):
        """Take the engine apart and give its memory back."""
        self.late.stop()
        self.is_ready, self.waiting = False, None
        if self.web:
            self.web.stop()
            self.web.page().deleteLater()  # before its profile
            self.web.deleteLater()
            self.profile.deleteLater()
            self.web = self.profile = self.guard = None

    def _run(self, script, answer=None):
        """Let the editor do something.

        Arguments:
        script -- the code
        answer -- called with the result
        """
        if not self.is_ready:
            return
        if answer:
            # The engine gives no second answer while the first one is being
            # used, so what follows waits until it is done.
            self.web.page().runJavaScript(
                script, lambda got: QTimer.singleShot(0, lambda: answer(got))
            )
        else:
            self.web.page().runJavaScript(script)

    def _call(self, name, *values, answer=None):
        """Call one of the functions in window.copris.

        Arguments:
        name -- the function
        values -- what to give it
        answer -- called with the result
        """
        given = ", ".join(json.dumps(v) for v in values)
        self._run(f"window.copris.{name}({given})", answer)

    def _started(self):
        """Show the document that is waiting."""
        self.late.stop()
        self.is_ready = True
        self.show_look()
        if self.waiting:
            self._call("open", *self.waiting)
            self.waiting = None

    # ---- what the app asks ----
    def open(self, data, author):
        """Show a document.

        Arguments:
        data -- the content of a .docx file
        author -- the name for comments and changes

        Returns:
        False if the engine is not installed.
        """
        text = base64.b64encode(data).decode("ascii")
        self.waiting = (text, author, "fit-width")
        if self.is_ready:
            self._started()
        elif not self.web:
            return self._load()
        return True

    def ask(self, ticket):
        """Ask for the document. The bridge gives it.

        Arguments:
        ticket -- a number that comes back with it
        """
        # "void": a promise has no answer that Python can take
        self._run(f"void window.copris.save({int(ticket)})")

    def has_changes(self, answer):
        """Look whether something was typed since the last save.

        Arguments:
        answer -- called with True or False
        """
        self._call("hasChanges", answer=answer)

    def cite(self, code, text, answer):
        """Put a citation at the cursor.

        Arguments:
        code -- its code
        text -- what it shows
        answer -- called with True if it is there, or "title" if the cursor
            is in the title
        """
        self.web.setFocus()
        self._call("cite", code, text, answer=answer)

    def write(self, codes, texts, listed):
        """Show what the citations and the reference list say now.

        Arguments:
        codes -- their codes, as JSON
        texts -- a text for each
        listed -- the paragraphs of the reference list
        """
        self._call("write", codes, texts, listed)

    def write_names(self, names):
        """Write scientific names in italics from now on.

        Arguments:
        names -- the names; without any, nothing is changed
        """
        self._call("names", names)

    def has_list(self, answer):
        """Look for the place of the reference list.

        Arguments:
        answer -- called with True or False
        """
        self._call("hasList", answer=answer)

    def add_contents(self):
        """Put a table of contents at the cursor."""
        self._call("contents", say("write.contents"))

    def refresh_fields(self):
        """Work out page numbers and the table of contents again."""
        self._run("void window.copris.refresh()")

    def type_text(self, text):
        """Put text at the cursor.

        Arguments:
        text -- plain text
        """
        self.web.setFocus()
        self._call("type", text)

    def print_to(self, path, done):
        """Write the pages to a PDF, exactly as they are on the screen.

        Arguments:
        path -- the file
        done -- called with True if it was written
        """
        page = self.web.page()

        def ready(there):
            """Print the pages once they are laid out.

            Arguments:
            there -- False if there are no pages
            """
            if not there:
                done(False)
                return
            page.pdfPrintingFinished.connect(finished)
            page.printToPdf(str(path))

        def finished(_path, well):
            """Show the editor again.

            Arguments:
            _path -- the file
            well -- True if it was written
            """
            page.pdfPrintingFinished.disconnect(finished)
            self._call("finish")
            done(well)

        self._call("prepare", answer=ready)

    def edit(self, what):
        """Undo, redo, cut, copy, paste, or choose everything.

        Arguments:
        what -- "undo", "redo", "cut", "copy", "paste" or "all"
        """
        page = self.web.focusProxy() if self.web else None
        if not page:
            return
        self.web.setFocus()
        keys = Qt.Key
        key, shift = {
            "undo": (keys.Key_Z, False),
            "redo": (keys.Key_Z, True),
            "cut": (keys.Key_X, False),
            "copy": (keys.Key_C, False),
            "paste": (keys.Key_V, False),
            "all": (keys.Key_A, False),
        }[what]
        # The editor keeps its own list of changes, and only listens to keys.
        with_keys = Qt.KeyboardModifier.ControlModifier
        if shift:
            with_keys |= Qt.KeyboardModifier.ShiftModifier
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QApplication.postEvent(page, QKeyEvent(kind, key, with_keys))

    def find(self, text):
        """Show the next place with some words.

        Arguments:
        text -- the words, or an empty text to stop
        """
        if self.web:
            self.web.page().findText(text)

    def show_look(self):
        """Use the colours of the app."""
        colours = {k: theme.colour(v) for k, v in _COLOURS.items()}
        colours["--copris-font"] = self.font().family()
        self._call("look", colours)
