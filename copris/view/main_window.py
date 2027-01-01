"""VIEW: the window, with the menu at the side and the pages beside it."""

import os
import subprocess
import sys

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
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
from ..viewmodel.history import History, Spot
from ..viewmodel.library_vm import LibraryViewModel
from ..viewmodel.link_vm import LinkViewModel
from ..viewmodel.projects_vm import ProjectsViewModel
from . import theme
from .commands import Commands
from .hands import Hands
from .help_form import HelpForm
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

    leaving = pyqtSignal()  # the app starts again right after this

    def __init__(self, app):
        """Make the window.

        Arguments:
        app -- the AppViewModel
        """
        super().__init__()
        self.app = app
        self.is_clean = True  # False if a job still runs after closing
        self.setWindowTitle(say("app.name"))
        self.resize(1180, 820)
        self.setMinimumSize(480, 420)
        self.pages, self.buttons = {}, {}
        self.projects = ProjectsViewModel(app)
        self.library = LibraryViewModel(app, self.projects)
        self.guided = GuidedViewModel(app)
        self.link = LinkViewModel(app, self.projects, app.link_folder)
        self.link.changed.connect(self._link_changed)
        self.here, self.root = "", "home"  # the page, and its menu page
        self.history = History()
        self.moving = False  # True while Back or Forward is at work
        self.stack = QStackedWidget()
        self._make_pages()
        side = self._make_side()
        self.removed = []  # papers that Undo puts back
        self.commands = Commands(self)
        self.addToolBar(self.commands.bar)
        self._draw_icons()
        right = column(
            self.commands.path,
            LinkBar(self.link),
            WorkPanel(app.jobs),
            self.stack,
        )
        right.setSpacing(0)
        right.setStretch(3, 1)
        whole = QWidget()
        whole.setObjectName("page")
        whole.setLayout(row(side, right))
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
        self.first_look.timeout.connect(
            lambda: app.updates.look_for_update(False)
        )
        self.first_look.start()
        app.opened.connect(self.open_paper)
        app.jobs.failed.connect(self._failed)
        self.hands = Hands(self, self.link)
        self._link_changed()
        self.go("home")
        self.stack.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.stack.setFocus()  # not on the first button of the menu
        self.commands.refresh()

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
        return self.side

    def _draw_icons(self):
        """Draw the icons of the menu in the colours of the look."""
        for name, one in self.buttons.items():
            sign = _ICONS.get(name, name)
            one.setIcon(theme.icon(sign, "side_ink"))
            one.setIconSize(theme.ICON_SIZE)
        self.commands.draw_icons()

    def resizeEvent(self, event):
        """Show only the icons of the menu in a narrow window.

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        self.commands.fit(self.width())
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
            self.note_spot()
            self.pages[self.here].keep()
        self.here = self.link.here = name
        # A page that is not in the menu belongs to the one it came from.
        if name in self.buttons:
            self.root = name
            for n, one in self.buttons.items():
                one.setChecked(n == name)
        self.stack.setCurrentWidget(self.pages[name])

    def go(self, name):
        """Go to a page of the menu.

        Arguments:
        name -- its name
        """
        page, was_here = self.pages[name], self.here == name
        self._show(name)
        if was_here and not page.has_tools:
            page.go_to(None)  # from something inside it to its start
        page.refresh()
        self.commands.refresh()

    def note_spot(self):
        """Remember where the person is now, for Back."""
        if self.here and not self.moving:
            key, load = self.pages[self.here].spot()
            self.history.see(Spot(self.here, key, load))

    def travel(self, by):
        """Go back or forward through the places the person has been.

        Arguments:
        by -- -1 for back and 1 for forward
        """
        self.note_spot()
        spot = self.history.step(by)
        self.moving = True  # the way there is not a new place
        try:
            while spot:
                self._show(spot.page)
                if self.pages[spot.page].go_to(spot.load):
                    break
                self.history.drop()  # it was deleted in the meantime
                spot = self.history.step(1) if by > 0 else None
                spot = spot or self.history.now
        finally:
            self.moving = False
        if spot:
            # A page can end up somewhere near, for example at another step.
            key, load = self.pages[spot.page].spot()
            self.history.spots[self.history.at] = Spot(spot.page, key, load)
        self.commands.refresh()

    def go_back(self):
        """Go back to the place before this one."""
        self.travel(-1)

    def levels(self):
        """Return the path to where the person is, as (words, load)."""
        inside = self.pages[self.here].path()
        if self.here in self.buttons:
            return [(say(f"nav.{self.here}"), None), *inside]
        # A paper or a web page, opened from one of the pages in the menu
        return [(say(f"nav.{self.root}"), self.root), *inside]

    def go_up(self, load):
        """Go to a level of the path.

        Arguments:
        load -- the second value of that level
        """
        if self.here not in self.buttons:
            self._show(self.root)
            self.pages[self.root].refresh()
        else:
            self.pages[self.here].go_to(load)
        self.commands.refresh()

    # ---- commands that are the same everywhere ----
    def do_close(self):
        """Go one level up: close what is open on this page."""
        self.go_up(self.levels()[-2][1])

    def do_help(self):
        """Explain the page that is open."""
        HelpForm(self, self.here, lambda: self.go("learn")).exec()

    def do_privacy(self):
        """Show everything about privacy."""
        self.go("settings")
        self.pages["settings"].open("privacy")

    def do_quit(self):
        """Close the app."""
        self.close()

    def do_full(self):
        """Use the whole screen, or go back to a window."""
        if self.isFullScreen():
            self.showMaximized()
        else:
            self.showFullScreen()

    def do_look(self):
        """Change between the light and the dark look."""
        dark = self.app.look_name == "dark"
        self.set_look("light" if dark else "dark")

    def do_new_document(self):
        """Start a document."""
        self.go("write")
        self.pages["write"].start_new()

    def do_open(self):
        """Open a Word document from this computer."""
        self.go("write")
        self.pages["write"].choose_other()

    def do_new_project(self):
        """Start a project."""
        self._new_project(lambda number, _: self.open_project(number))

    def do_import(self):
        """Bring papers from another program in the library."""
        self.go("library")
        self.pages["library"].bring_in()

    def do_backup(self):
        """Make a backup of the library."""
        self.pages["data"].vm.backup()

    def do_order(self):
        """Put every file in its fixed place."""
        self.settings("files")
        self.pages["settings"].put_in_order()

    def do_recheck(self):
        """Look whether papers were retracted since the last time."""
        self.go("library")
        self.app.checks.recheck_library()

    def settings(self, part):
        """Open a part of the settings.

        Arguments:
        part -- its name, for example "search"
        """
        self.go("settings")
        self.pages["settings"].open(part)
        self.commands.refresh()

    def do_settings(self):
        """Open the settings."""
        self.go("settings")

    def do_updates(self):
        """Look for a newer version."""
        self.settings("general")
        self.pages["settings"].vm.look()

    def do_words(self):
        """Show every term that the app explains."""
        self.go("learn")
        self.pages["learn"].show_words()

    def do_about(self):
        """Show who made the app, and what it is built on."""
        self.settings("about")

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
        starts_itself = self.app.updates.replace()
        if not self.close():
            return  # the person wants to save the document first
        self.leaving.emit()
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
        if not self.close():
            return  # the person wants to save the document first
        self.leaving.emit()
        if sys.platform == "win32":
            subprocess.Popen([sys.executable, *given])
            QApplication.quit()
        else:
            os.execv(sys.executable, [sys.executable, *given])

    def come_forward(self):
        """Show the window, because somebody started the app again."""
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        QApplication.alert(self)  # where a window may not come by itself
        self.tell(say("single.open"))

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
        self.undo = button(say("word.undo"), self.put_back, "link")
        self.message = QFrame(self)
        self.message.setProperty("role", "message")
        self.message.setLayout(row(self.said, self.undo))
        self.message.layout().setContentsMargins(18, 8, 18, 8)
        self.message.hide()
        self.quiet = QTimer(self, singleShot=True)
        self.quiet.timeout.connect(self.message.hide)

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
        if removed:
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

    def put_back(self):
        """Put back what was just taken out."""
        self.message.hide()
        papers, self.removed = self.removed, []
        self.app.put_back(papers)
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
        self.pages[self.here].keep()
        self.commands.timer.stop()
        self.first_look.stop()
        self.link.close()
        self.pages["reader"].remember()
        self.pages["browser"].close_down()
        self.is_clean = self.app.close()
        event.accept()
