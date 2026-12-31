"""VIEW: the window, with the menu at the side and the pages beside it."""

import os
import subprocess
import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QWidget,
)

from ..model.words import count, say
from ..viewmodel.guided_vm import GuidedViewModel
from ..viewmodel.library_vm import LibraryViewModel
from ..viewmodel.link_vm import LinkViewModel
from ..viewmodel.projects_vm import ProjectsViewModel
from . import theme
from .hands import Hands
from .link_bar import LinkBar
from .pages.browser import BrowserPage
from .pages.data import DataPage
from .pages.find import FindPage
from .pages.guided import GuidedPage
from .pages.home import HomePage
from .pages.learn import LearnPage
from .pages.library import LibraryPage, ListPage
from .pages.paper import PaperPage
from .pages.projects import ProjectsPage
from .pages.reader import ReaderPage
from .pages.settings import SettingsPage
from .pages.write import WritePage
from .widgets import button, column, label, row
from .work_panel import WorkPanel

# The pages in the menu, in order. The others are opened from a page.
MENU = (
    ("home", HomePage),
    ("find", FindPage),
    ("library", LibraryPage),
    ("reader", ReaderPage),
    ("projects", ProjectsPage),
    ("write", WritePage),
    ("guided", GuidedPage),
    ("learn", LearnPage),
    ("data", DataPage),
    ("settings", SettingsPage),
)
_ICONS = {
    "reader": "read",
    "projects": "project",
}  # where the icon has another name
INSTALLED = "/usr/bin/copris"  # where the package puts the command
TEST_WORDS = ("--test", "--new-test")  # open or renew the test library
UNDO_FOR = 12000  # the same for a message with an Undo button
SAID_FOR = 6000  # how long a message stays, in milliseconds


class MainWindow(QMainWindow):
    """The window. Pages use it to go to other pages."""

    def __init__(self, app):
        """Make the window.

        Arguments:
        app -- the AppViewModel
        """
        super().__init__()
        self.app = app
        self.setWindowTitle(say("app.name"))
        self.resize(1180, 820)
        self.setMinimumSize(480, 420)
        self.pages, self.buttons = {}, {}
        self.projects = ProjectsViewModel(app)
        self.library = LibraryViewModel(app, self.projects)
        self.guided = GuidedViewModel(app)
        self.link = LinkViewModel(app, self.projects, app.link_folder)
        self.link.changed.connect(self._link_changed)
        self.here, self.before = "", []
        self.stack = QStackedWidget()
        self.back = button(say("nav.back"), self.go_back, "link", "back")
        self._make_pages()
        head = QWidget()
        head.setObjectName("page")
        head.setLayout(row(self.back, None))
        head.layout().setContentsMargins(24, 6, 24, 0)
        self.head = head
        right = column(
            LinkBar(self.link), WorkPanel(app.jobs), head, self.stack
        )
        right.setSpacing(0)
        right.setStretch(3, 1)
        whole = QWidget()
        whole.setObjectName("page")
        whole.setLayout(row(self._make_side(), right))
        whole.layout().setSpacing(0)
        whole.layout().setContentsMargins(0, 0, 0, 0)
        whole.layout().setStretch(1, 1)
        self.setCentralWidget(whole)
        self._make_message()
        app.told.connect(self.tell)
        app.taken_out.connect(self._taken_out)
        app.refused.connect(self.browse)
        app.update_found.connect(self._update_found)
        # A few seconds later, so that the window opens quickly
        self.first_look = QTimer(self, singleShot=True, interval=4000)
        self.first_look.timeout.connect(lambda: app.look_for_update(False))
        self.first_look.start()
        app.opened.connect(self.open_paper)
        app.jobs.failed.connect(self._failed)
        self.hands = Hands(self, self.link)
        self._link_changed()
        self.go("home")
        self.stack.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.stack.setFocus()  # not on the first button of the menu
        self._make_shortcuts()

    def _make_shortcuts(self):
        """Let the keyboard do what the mouse can: go to a page, or leave."""
        for i, (name, _) in enumerate(MENU):
            QShortcut(
                QKeySequence(f"Ctrl+{(i + 1) % 10}"),  # the tenth is Ctrl+0
                self,
                activated=lambda n=name: self.go(n),
            )
        QShortcut(QKeySequence("Alt+Left"), self, activated=self._back_key)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.close)

    def _back_key(self):
        """Go back, where the page offers it."""
        if self.back.isVisible():
            self.go_back()

    def _make_pages(self):
        """Make every page once."""
        for name, kind in MENU:
            self.pages[name] = kind(self.app, self)
        self.pages["paper"] = PaperPage(self.app, self)
        self.pages["list"] = ListPage(self.app, self)
        self.pages["browser"] = BrowserPage(self.app, self)
        for page in self.pages.values():
            self.stack.addWidget(page)

    def _make_side(self):
        """Return the menu."""
        self.side = QWidget()
        self.side.setObjectName("side")
        self.brand = label(say("app.name"), "title")
        box = column(self.brand, 12)
        for name, _ in MENU:
            one = button(say(f"nav.{name}"), lambda n=name: self.go(n))
            one.setCheckable(True)
            one.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.buttons[name] = one
            box.addWidget(one)
        box.addStretch(1)
        box.setSpacing(4)
        box.setContentsMargins(12, 20, 12, 16)
        self.side.setLayout(box)
        self._draw_icons()
        return self.side

    def _draw_icons(self):
        """Draw the icons of the menu in the colours of the look."""
        for name, one in self.buttons.items():
            sign = _ICONS.get(name, name)
            one.setIcon(theme.icon(sign, "side_ink"))
            one.setIconSize(theme.ICON_SIZE)

    def resizeEvent(self, event):
        """Show only the icons of the menu in a narrow window.

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        wide = self.width() > 860
        self.side.setFixedWidth(200 if wide else 68)
        self.brand.setVisible(wide)
        for name, one in self.buttons.items():
            one.setText(say(f"nav.{name}") if wide else "")
            keys = f"Ctrl+{(list(self.buttons).index(name) + 1) % 10}"
            words = {"name": say(f"nav.{name}"), "keys": keys}
            one.setToolTip(say("nav.tip", **words))
            one.setAccessibleName(words["name"])
        self._place_message()

    # ---- going to pages ----
    def _show(self, name):
        """Show a page.

        Arguments:
        name -- its name
        """
        if self.here == "reader":
            self.pages["reader"].remember()
        if self.here and self.here != name:
            self.before.append(self.here)
            del self.before[:-20]  # 20 steps back are enough
        self.here = self.link.here = name
        # A page that is not in the menu belongs to the one it came from.
        if name in self.buttons:
            for n, one in self.buttons.items():
                one.setChecked(n == name)
        # The pages in the menu do not need a way back.
        deep = name in ("paper", "list", "reader", "browser") and bool(
            self.before
        )
        if name == "reader" and not self.pages["reader"].is_open:
            deep = False
        self.back.setVisible(deep)
        self.stack.setCurrentWidget(self.pages[name])

    def go(self, name):
        """Go to a page of the menu.

        Arguments:
        name -- its name
        """
        self._show(name)
        self.pages[name].refresh()

    def settings(self, part):
        """Open a part of the settings.

        Arguments:
        part -- its name, for example "search"
        """
        self.go("settings")
        self.pages["settings"].open(part)

    def go_back(self):
        """Go back to the page before this one."""
        if self.here == "reader":
            self.pages["reader"].remember()
        while self.before:
            name = self.before.pop()
            if name != self.here:
                self.here = ""  # going back is not a new step
                self._show(name)
                return

    def open_paper(self, paper):
        """Show everything about a paper.

        Arguments:
        paper -- the paper dictionary
        """
        self._show("paper")
        self.pages["paper"].open(paper)

    def read(self, paper):
        """Open a paper in the reader.

        Arguments:
        paper -- the paper dictionary
        """
        path = self.app.pdf_of(paper)
        if path and self.pages["reader"].open(paper, path):
            self._show("reader")
        else:
            QMessageBox.information(self, say("app.name"), say("reader.gone"))

    def read_at(self, paper, quote, page):
        """Open a paper at a sentence.

        Arguments:
        paper -- the paper dictionary
        quote -- the sentence
        page -- the page it stands on, or 0
        """
        self.read(paper)
        if self.here == "reader":
            self.pages["reader"].show_sentence(quote, page or 1)

    def browse(self, paper):
        """Open the web page of a paper, to download it there.

        Arguments:
        paper -- the paper dictionary
        """
        self._browsing(self.pages["browser"].open(paper))

    def browse_address(self, address, title):
        """Open a web page that belongs to a finding.

        Arguments:
        address -- where it is
        title -- what it is
        """
        page = self.pages["browser"]
        self._browsing(page.open_address(address, title))

    def _browsing(self, problem):
        """Show the browser, or why it did not open.

        Arguments:
        problem -- an empty text if all is well
        """
        if problem:
            QMessageBox.information(self, say("app.name"), problem)
        else:
            self._show("browser")

    # ---- projects ----
    def project_menu(self, menu, action):
        """Fill a menu with the projects, and a line to start a new one.

        Arguments:
        menu -- the QMenu
        action -- called with the number of the project that is chosen, and
            a section of it or an empty text
        """
        for number, name, sections in self.projects.choices():
            if not sections:
                menu.addAction(name, lambda n=number: action(n, ""))
                continue
            more = menu.addMenu(name)
            for one, words in sections:
                more.addAction(words, lambda n=number, s=one: action(n, s))
        if not menu.isEmpty():
            menu.addSeparator()
        menu.addAction(say("project.new"), lambda: self._new_project(action))

    def _new_project(self, action):
        """Start a project from a menu.

        Arguments:
        action -- called with its number
        """
        name, ok = QInputDialog.getText(
            self, say("project.new"), say("project.name")
        )
        if ok and name.strip():
            action(self.projects.create(name.strip()), "")

    def open_project(self, number):
        """Show a project.

        Arguments:
        number -- its number
        """
        self._show("projects")
        self.pages["projects"].open(number)

    def open_review(self, number):
        """Go on with a guided review.

        Arguments:
        number -- its number
        """
        self._show("guided")
        self.pages["guided"].open(number)

    # ---- updates ----
    def _update_found(self, release, asked):
        """Mention a newer version that was found by itself.

        Arguments:
        release -- the Release, or None
        asked -- True if the person is looking at Settings already
        """
        if release and not asked:
            self.tell(say("update.told", n=release.version))

    def restart(self):
        """Close the app and start the new version."""
        starts_itself = self.app.replace()
        self.close()
        if starts_itself:
            return
        if os.access(INSTALLED, os.X_OK):
            # Not the copy that is running: that can be an older one.
            os.execv(INSTALLED, [INSTALLED, *sys.argv[1:]])
        os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])

    def change_library(self, test):
        """Start again with the test library, or with the person's own.

        Arguments:
        test -- True for a fresh copy of the library, in which anything can
            be tried
        """
        self._start([TEST_WORDS[1]] if test else [])

    def start_again(self):
        """Start again with the library that is open now."""
        self._start([TEST_WORDS[0]] if self.link.is_test else [])

    def _start(self, words):
        """Close the app and start it again.

        Arguments:
        words -- what to add to the command, about the test library
        """
        given = [a for a in sys.orig_argv[1:] if a not in TEST_WORDS]
        given += words
        self.close()
        if sys.platform == "win32":
            subprocess.Popen([sys.executable, *given])
            QApplication.quit()
        else:
            os.execv(sys.executable, [sys.executable, *given])

    def _link_changed(self):
        """Use dialogs that an assistant can see while one may connect."""
        own = Qt.ApplicationAttribute.AA_DontUseNativeDialogs
        QApplication.setAttribute(own, self.link.is_on)

    def lesson(self, key):
        """Open a lesson of the Academy.

        Arguments:
        key -- its name, for example "scoping/chart"
        """
        self._show("learn")
        self.back.show()  # it was opened from a step of the review
        self.pages["learn"].open(key)

    def show_list(self, name):
        """Show the page for checking a reference list.

        Arguments:
        name -- the name of the document
        """
        self.pages["list"].start(name)
        self._show("list")

    # ---- messages and look ----
    def _make_message(self):
        """Make the message that floats over the page.

        It is not part of the page, so the page does not move for it.
        """
        self.said = label("", wide=True)
        self.undo = button(say("word.undo"), self._undo, "link")
        self.message = QFrame(self)
        self.message.setProperty("role", "message")
        self.message.setLayout(row(self.said, self.undo))
        self.message.layout().setContentsMargins(18, 8, 18, 8)
        self.message.hide()
        self.quiet = QTimer(self, singleShot=True)
        self.quiet.timeout.connect(self.message.hide)
        self.removed = []  # what Undo puts back

    def _place_message(self):
        """Put the message at the bottom, in the middle of the page."""
        side = self.side.width()
        room = self.width() - side
        self.said.setMaximumWidth(max(200, room - 200))
        self.message.adjustSize()
        x = side + (room - self.message.width()) // 2
        # Above the bar that some pages have at the bottom
        self.message.move(x, self.height() - self.message.height() - 80)

    def tell(self, text, removed=()):
        """Show a short message for a few seconds.

        Arguments:
        text -- the message
        removed -- papers that were just taken out, to offer Undo
        """
        self.removed = list(removed)
        self.said.setText(text)
        room = self.width() - self.side.width() - 200
        long = self.said.fontMetrics().horizontalAdvance(text) > room
        self.said.setWordWrap(long)
        self.said.setMinimumWidth(room if long else 0)
        self.undo.setVisible(bool(removed))
        self._place_message()
        self.message.show()
        self.message.raise_()
        self.quiet.start(UNDO_FOR if removed else SAID_FOR)

    def _taken_out(self, papers):
        """Say that papers were taken out, and offer to put them back.

        Arguments:
        papers -- the paper dictionaries
        """
        self.tell(count("library.removed", len(papers)), papers)

    def _undo(self):
        """Put back what was just taken out."""
        self.message.hide()
        self.app.put_back(self.removed)
        self.pages["library"].restored()

    def _failed(self, text):
        """Show that something went wrong.

        Arguments:
        text -- what, in words
        """
        QMessageBox.warning(self, say("app.name"), text)

    def fault(self, kind, what, trace):
        """Go on after a fault in the app, and say that it happened.

        Arguments:
        kind, what, trace -- as Python gives them
        """
        if issubclass(kind, KeyboardInterrupt):
            self.close()
            return
        self.app.note_fault(kind, what, trace)
        self.tell(say("fault.told"))

    def set_look(self, name):
        """Change the look of the whole app.

        Arguments:
        name -- "light" or "dark"
        """
        self.app.look_name = name
        theme.apply(QApplication.instance(), name)
        self._draw_icons()
        for one in self.findChildren(QPushButton):
            sign = one.property("sign")
            if sign:
                one.setIcon(theme.icon(*sign))
        self.pages["write"].show_look()

    def closeEvent(self, event):
        """Save the place in the paper and stop the jobs (called by Qt).

        Arguments:
        event -- the wish to close
        """
        if not self.pages["write"].close_down():
            event.ignore()  # the person wants to save the document first
            return
        self.first_look.stop()
        self.link.close()
        self.pages["reader"].remember()
        self.pages["browser"].close_down()
        self.app.close()
        event.accept()
