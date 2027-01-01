"""VIEW: a small web browser, to get papers that programs may not fetch.

It is Qt WebEngine, which is built on Chromium. It is only loaded when the
person needs it, so the app starts quickly. A PDF that is downloaded here goes
straight to the library.

It only shows websites that model/websites.py knows. Any other page is blocked
before it is loaded, also when a known website passes the person on to it.
"""

import tempfile
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from ...model.words import say
from ...viewmodel.browser_vm import BrowserViewModel
from ..place import Place
from ..widgets import Flow, Meter, button, label, set_role


def _guarded(kind, vm, blocked):
    """Make the class of a web page that refuses unknown websites.

    Arguments:
    kind -- QWebEnginePage, which is only loaded when it is needed
    vm -- the BrowserViewModel, which knows the websites
    blocked -- called with the name of a website that was refused

    Returns:
    The class.
    """

    class Guarded(kind):
        """A web page that asks before it goes anywhere."""

        def acceptNavigationRequest(self, url, _way, main):
            """Decide about a page before it is loaded (called by Qt).

            Arguments:
            url -- where it wants to go
            _way -- a click, a redirect, a script, ...
            main -- False for a frame within the page

            Returns:
            True to load it.
            """
            address = url.toString()
            if url.scheme() in ("about", "data", "blob"):
                return True  # made by the page itself
            if not main:
                return vm.may_load(address)
            if vm.is_known(address):
                return True
            # Later: the browser may not be touched while it asks this.
            host = url.host() or address[:60]
            QTimer.singleShot(0, lambda: blocked(host))
            return False

    return Guarded


class BrowserPage(Place, QWidget):
    """One web page, with a line that says what to do."""

    def __init__(self, app, nav):
        """Make the page, without the browser itself.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.setObjectName("page")
        self.nav, self.vm = nav, BrowserViewModel(app)
        self.web, self.profile = None, None
        self.loads = []  # downloads that are running; Qt forgets them else
        self.title = label("", "strong", wide=True)
        self.help = label(say("browser.help"), "soft", wide=True)
        self.message = label("", "good", wide=True)
        self.meter = Meter(0, 100, 0)
        self.meter.hide()
        self.read = button(
            say("browser.read"),
            lambda: nav.read(self.vm.paper),
            "main",
            "read",
        )
        self.site = label("", "soft")
        self.again = button(say("browser.again"), self._again)
        self.mine = button(say("browser.mine"), self._mine, "link", "web")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(20, 10, 20, 14)
        self.box.addWidget(self.title)
        self.box.addWidget(self.help)
        self.box.addLayout(Flow(self.read, self.again, self.mine, self.site))
        self.box.addWidget(self.message)
        self.box.addWidget(self.meter)
        app.in_browser.connect(self._result)

    # ---- for the bars at the top ----
    def spot(self):
        """Return the web page that was opened."""
        paper = self.vm.paper
        return (self.vm.start_of(paper), paper) if paper else (None, None)

    def go_to(self, load):
        """Open a web page again.

        Arguments:
        load -- the paper dictionary it belongs to

        Returns:
        False if it can't be opened.
        """
        return bool(load) and (load is self.vm.paper or not self.open(load))

    def path(self):
        """Return what the web page is about."""
        return [(self.vm.paper["title"], None)] if self.vm.paper else []

    def can(self):
        """Return the ways back and forward between web pages."""
        if not self.web:
            return {}
        past, out = self.web.history(), {}
        if past.canGoBack():
            out["in_back"] = self.web.back
        if past.canGoForward():
            out["in_forward"] = self.web.forward
        return out

    # ---- opening ----
    def _load(self):
        """Load the browser the first time it is needed.

        Returns:
        False if it is not installed.
        """
        if self.web:
            return True
        try:
            from PyQt6.QtWebEngineCore import (
                QWebEnginePage,
                QWebEngineProfile,
                QWebEngineSettings,
            )
            from PyQt6.QtWebEngineWidgets import QWebEngineView
        except ImportError:
            return False
        # With a name it remembers sign-ins, such as at a university library.
        self.profile = QWebEngineProfile("copris", self)
        self.profile.setPersistentStoragePath(self.vm.folder)
        self.profile.downloadRequested.connect(self._download)
        self.web = QWebEngineView()
        page = _guarded(QWebEnginePage, self.vm, self._blocked)(
            self.profile, self.web
        )
        self.web.setPage(page)
        # Without its own PDF viewer it downloads PDFs, which is the point.
        page.settings().setAttribute(
            QWebEngineSettings.WebAttribute.PdfViewerEnabled, False
        )
        # A link that wants a new window opens in this one.
        page.newWindowRequested.connect(lambda wish: wish.openIn(page))
        self.web.urlChanged.connect(self._moved)
        self.web.loadProgress.connect(self._progress)
        self.box.addWidget(self.web, 1)
        return True

    def clear_cookies(self):
        """Forget what websites left on this computer."""
        if self._load():
            self.profile.cookieStore().deleteAllCookies()
            self.profile.clearHttpCache()

    def open(self, paper):
        """Open the page of a paper.

        Arguments:
        paper -- the paper dictionary

        Returns:
        An empty text, or why it can't be opened.
        """
        address = self.vm.start_of(paper)
        if not address:
            return say("browser.no_address")
        if not self._load():
            return say("browser.missing")
        self.vm.paper = paper
        self.title.setText(paper["title"])
        self.message.setText("")
        self.help.show()
        self.read.hide()
        self.web.setUrl(QUrl(address))
        return ""

    def open_address(self, address, title):
        """Open a page that is not the page of a paper.

        Arguments:
        address -- for example the notice of a retraction
        title -- what it is

        Returns:
        An empty text, or why it can't be opened.
        """
        paper = {"title": title, "doi": "", "page": address, "pdfs": []}
        return self.open({**paper, "free": False})

    def _moved(self, url):
        """Show the name of the website, and check it once more.

        Arguments:
        url -- where the browser is now
        """
        self.site.setText(url.host())
        known = self.vm.is_known(url.toString())
        self.mine.setVisible(known)
        if url.host() and not known:
            QTimer.singleShot(0, lambda: self._blocked(url.host()))

    def _blocked(self, host):
        """Say that a website was not opened.

        Arguments:
        host -- the name of the website
        """
        self.web.stop()
        self.web.setHtml("")
        self.mine.hide()
        self._say(say("browser.blocked", host=host), False)

    def close_down(self):
        """Take the browser apart in the right order, before the app ends."""
        if self.web:
            self.web.stop()
            self.web.page().deleteLater()  # before its profile
            self.web.deleteLater()
            self.web = None

    def _again(self):
        """Go to the page of the paper again."""
        self.web.setUrl(QUrl(self.vm.address))

    def _mine(self):
        """Open the paper in the person's own web browser."""
        address = self.web.url().toString()
        if self.vm.is_known(address):  # never pass on what is not checked
            QDesktopServices.openUrl(QUrl(address))
            self.vm.gone_outside()

    # ---- downloading ----
    def _progress(self, percent):
        """Show how far something is.

        Arguments:
        percent -- 0 to 100
        """
        self.meter.setValue(percent)
        self.meter.setVisible(percent < 100)

    def _download(self, load):
        """Save a file that the person downloads.

        Arguments:
        load -- the QWebEngineDownloadRequest
        """
        name = load.downloadFileName()
        if load.mimeType() != "application/pdf" and not (
            name.lower().endswith(".pdf")
        ):
            load.cancel()
            self._say(say("browser.not_pdf"), False)
            return
        place = QStandardPaths.StandardLocation.TempLocation
        folder = tempfile.mkdtemp(
            prefix="copris-", dir=QStandardPaths.writableLocation(place)
        )
        load.setDownloadDirectory(folder)
        load.setDownloadFileName(self.vm.file)
        paper = self.vm.paper
        load.receivedBytesChanged.connect(
            lambda: self._progress(
                100 * load.receivedBytes() // max(1, load.totalBytes())
            )
        )
        load.isFinishedChanged.connect(lambda: self._finished(load, paper))
        self.loads.append(load)
        self._say(say("browser.saving"), True)
        load.accept()

    def _finished(self, load, paper):
        """Pass a file on that has been saved.

        Arguments:
        load -- the QWebEngineDownloadRequest
        paper -- the paper whose page was open when it began
        """
        self.meter.hide()
        done = load.state() == load.DownloadState.DownloadCompleted
        path = Path(load.downloadDirectory()) / load.downloadFileName()
        self.loads.remove(load)
        if done:
            self.vm.add(paper, path)
        else:
            self._say(say("browser.failed"), False)

    def _result(self, text, well):
        """Say what came of the download.

        Arguments:
        text -- in words
        well -- True if the paper was added
        """
        self._say(text, well)
        self.help.setVisible(not well)
        self.read.setVisible(well)

    def _say(self, text, well):
        """Show a message above the web page.

        Arguments:
        text -- the message
        well -- False if something went wrong
        """
        set_role(self.message, "good" if well else "warn")
        self.message.setText(text)
