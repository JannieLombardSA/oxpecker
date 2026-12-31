"""VIEW: the papers the person chose to keep."""

from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QInputDialog,
    QLineEdit,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ...model.words import count, say
from ...viewmodel import paper_vm
from ...viewmodel.library_vm import WAYS
from ..paper_card import PaperStrip
from ..place import Place
from ..removing import delete
from ..widgets import (
    SHOW,
    Card,
    Chips,
    Flow,
    MenuButton,
    Page,
    button,
    clear,
    column,
    empty,
    label,
    more_button,
    open_folder,
    row,
)

BAR_WIDTH = 900  # pixels; in a narrower window the bar only has buttons


class LibraryPage(Place, QWidget):
    """The library in groups, and a bar to do something with many at once."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.setObjectName("page")
        self.app, self.nav, self.vm = app, nav, nav.library
        self.stale = True
        self.search = QLineEdit(placeholderText=say("library.hint"))
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(say("library.hint"))
        names = ("all", "pdf", "no_pdf", "warned")
        self.filters = Chips([(n, say(f"library.{n}")) for n in names], "all")
        self.tools = Flow(
            button(say("library.import"), self._import, "", "add"),
            button(say("library.export"), self._export, "", "file"),
            button(
                say("library.recheck"), app.checks.recheck_library, "", "done"
            ),
            button(
                say("places.open_pdfs"),
                lambda: open_folder(app.folder),
                "",
                "project",
            ),
        )
        self.ways = QComboBox()
        for way in WAYS:
            self.ways.addItem(say(f"library.by.{way}"), way)
        self.ways.setCurrentIndex(self.ways.findData(self.vm.way))
        self.ways.setAccessibleName(say("library.group_by"))
        self.old = Card(role="warn")
        self.number = label("", "soft")
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.page = Page()
        box = self.page.box
        box.addWidget(label(say("library.title"), "title"))
        box.addWidget(self.old)
        box.addWidget(self.search)
        box.addWidget(self.filters)
        box.addLayout(self.tools)
        self.sorting = QWidget()
        self.sorting.setLayout(
            Flow(
                self.number,
                label(say("library.group_by"), "soft"),
                self.ways,
                button(say("library.open_all"), self._open_all, "link"),
                button(say("library.close_all"), self._close_all, "link"),
            )
        )
        box.addWidget(self.sorting)
        box.addLayout(self.list)
        box.addStretch(1)
        whole = column(self.page, self._make_bar())
        whole.setSpacing(0)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setStretch(0, 1)
        self.setLayout(whole)
        self.search.textChanged.connect(self._again)
        self.filters.changed.connect(self._again)
        self.ways.activated.connect(
            lambda i: self.vm.set_way(self.ways.itemData(i))
        )
        self.vm.changed.connect(self.refresh)
        app.library_changed.connect(self._news)

    def _make_bar(self):
        """Return the bar at the bottom. It stays in sight and in place."""
        self.all = QCheckBox(say("library.choose_all"))
        self.all.clicked.connect(self._tick_all)
        self.chosen = label("", "soft")
        self.remove = button(
            say("library.take_out"), self._take_out, "main", "out"
        )
        self.erase = button(say("library.erase"), self._delete)
        self.bar = QFrame()
        self.bar.setProperty("role", "bar")
        self.move = MenuButton(say("library.move"))
        self.move.setMenu(QMenu(self))
        self.move.menu().aboutToShow.connect(
            lambda: self._fill_moves(self.move.menu())
        )
        self.project = MenuButton(say("project.add"))
        self.project.setMenu(QMenu(self))
        self.project.menu().aboutToShow.connect(self._fill_menu)
        self.bar.setLayout(
            row(
                self.all,
                self.chosen,
                self.move,
                self.project,
                self.erase,
                self.remove,
            )
        )
        self.bar.layout().setStretch(1, 1)
        self.bar.layout().setContentsMargins(28, 10, 28, 10)
        return self.bar

    def resizeEvent(self, event):
        """Leave the help out of the bar in a narrow window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        wide = event.size().width() >= BAR_WIDTH
        self.chosen.setVisible(wide)
        self.all.setText(say("library.choose_all") if wide else "")
        size = "wide" if wide else "narrow"
        self.move.setText(say(f"library.bar.{size}.move"))
        self.project.setText(say(f"library.bar.{size}.project"))
        self.remove.setText(say(f"library.bar.{size}.take_out"))
        self.bar.layout().setStretch(1, int(wide))

    # ---- for the bars at the top ----
    def can(self):
        """Return what can be done with the ticked papers."""
        out = {"find": self.search.setFocus}
        if self.vm.ticked:
            out["delete"] = self._delete
        return out

    def bring_in(self):
        """Bring papers from another program."""
        self._import()

    # ---- choosing many ----
    def _tick(self, key, on):
        """Note that a strip was ticked.

        Arguments:
        key -- the paper's key
        on -- True if it is ticked now
        """
        self.vm.tick([key], on)
        self._show_ticked()

    def _tick_many(self, keys, on):
        """Tick papers, also those in a group that is closed.

        Arguments:
        keys -- the papers
        on -- True to tick them
        """
        self.vm.tick(keys, on)
        for strip in self.page.findChildren(PaperStrip):
            if strip.key in keys and strip.ticked != on:
                strip.ticked = on
                strip.show_paper()
        self._show_ticked()

    def _tick_all(self, on):
        """Tick every paper that fits the search and the filter, or none.

        Arguments:
        on -- True for all of them
        """
        self._tick_many({e.key for e in self.vm.entries()}, on)

    def _show_ticked(self):
        """Say in the bar how many are ticked."""
        n = len(self.vm.ticked)
        keys = {e.key for e in self.vm.entries()}
        self.all.setChecked(bool(keys) and keys <= self.vm.ticked)
        self.chosen.setText(
            say("library.chosen", n=n) if n else say("library.choose_help")
        )
        for part in (self.remove, self.erase, self.project, self.move):
            part.setEnabled(bool(n))

    def _fill_moves(self, menu, keys=None):
        """Offer the categories to put papers in.

        Arguments:
        menu -- the menu to fill
        keys -- the papers, or None for those that are ticked
        """
        menu.clear()
        for name in self.vm.category_names():
            # "&" would underline the next letter.
            menu.addAction(
                name.replace("&", "&&"),
                lambda n=name: self.vm.move(n, keys),
            )
        menu.addSeparator()
        menu.addAction(
            say("library.new_category"), lambda: self._new_category(keys)
        )
        menu.addAction(
            say("library.no_category"), lambda: self.vm.move("", keys)
        )

    def _new_category(self, keys):
        """Ask for the name of a new category.

        Arguments:
        keys -- the papers to put in it, or None for those that are ticked
        """
        name, ok = QInputDialog.getText(
            self, say("library.new_category"), say("library.category_name")
        )
        if ok and name.strip():
            self.vm.move(name, keys)

    def _fill_menu(self):
        """Offer the projects to put the ticked papers in."""
        menu = self.project.menu()
        menu.clear()
        self.nav.project_menu(menu, self._add_to)

    def _add_to(self, number, section=""):
        """Put the ticked papers in a project.

        Arguments:
        number -- the project
        section -- one of its sections, or an empty text
        """
        papers = self.vm.chosen()
        self.nav.projects.add_papers(number, papers, section)
        self.nav.tell(count("project.papers_added", len(papers)))

    def _take_out(self):
        """Take every ticked paper out."""
        papers = self.vm.chosen()
        self.vm.ticked = set()
        self.app.take_out(papers)
        self.refresh()

    def _delete(self):
        """Delete every ticked paper, if the person agrees."""
        if delete(self, self.app.removal(self.vm.chosen())):
            self.vm.ticked = set()
            self.refresh()

    # ---- showing ----
    def _news(self):
        """Count again. The cards draw themselves and keep their place."""
        self.stale = True
        if self.isVisible():
            n = len(self.vm.entries())
            self.number.setText(count("library.count", n))

    def restored(self):
        """Show papers that were put back, if their strips are gone."""
        inside = {
            e.key
            for group in self.page.findChildren(LibraryGroup)
            if group.isVisible()  # an old one can still be on its way out
            for e in group.entries
        }
        keys = {e.key for e in self.vm.entries()}
        if self.isVisible() and not keys <= inside:
            self.refresh()

    def showEvent(self, event):
        """Draw the page if the library changed meanwhile (called by Qt).

        Arguments:
        event -- the page becoming visible
        """
        super().showEvent(event)
        if self.stale:
            self.refresh()

    def _again(self, *_):
        """Show the papers for another search or filter."""
        self.vm.words = self.search.text().strip()
        self.vm.filter = self.filters.value
        self.refresh()

    def refresh(self):
        """Draw the page."""
        self.stale = False
        self._ask_about_old()
        clear(self.list)
        entries = self.vm.entries()
        self.vm.ticked &= {e.key for e in entries}
        self.bar.setVisible(bool(entries))
        self._show_ticked()
        there = bool(self.vm.total())
        for part in (self.search, self.filters, self.sorting):
            part.setVisible(there)
        for i in range(self.tools.count()):
            self.tools.itemAt(i).widget().setVisible(there)
        if not there:
            go = button(
                say("library.empty_button"),
                lambda: self.nav.go("find"),
                "main",
                "find",
            )
            title, text = say("library.empty_title"), say("library.empty_text")
            self.list.addWidget(empty(title, text, go))
            return
        self.number.setText(count("library.count", len(entries)))
        if not entries:
            self.list.addWidget(label(say("library.nothing"), "soft"))
        for name, inside in self.vm.groups():
            self.list.addWidget(LibraryGroup(self, name, inside))

    def strip(self, entry):
        """Return the strip of one paper.

        Arguments:
        entry -- the Entry from the library
        """
        return PaperStrip(
            entry.paper,
            self.app,
            self.nav,
            self._tick,
            self._fill_moves,
            entry.key in self.vm.ticked,
        )

    def _open_all(self):
        """Open every group."""
        for group in self.page.findChildren(LibraryGroup):
            group.set_open(True)

    def _close_all(self):
        """Close every group, to see only their names."""
        for group in self.page.findChildren(LibraryGroup):
            group.set_open(False)

    def _ask_about_old(self):
        """Ask about papers that an older version added by itself."""
        n = self.vm.old_count()
        self.old.setVisible(bool(n))
        clear(self.old.box)
        if n:
            keep = button(say("library.keep_old"), lambda: self._old(True))
            drop = button(say("library.drop_old"), lambda: self._old(False))
            self.old.box.addWidget(
                label(say("library.old_one", n=n), "strong")
            )
            self.old.box.addWidget(label(say("library.old_note")))
            self.old.box.addLayout(row(drop, keep, None))

    def _old(self, keep):
        """Keep the old papers, or take them out.

        Arguments:
        keep -- True to keep them
        """
        self.vm.settle_old(keep)
        self.refresh()

    def _import(self):
        """Bring in a reference list from another program or database."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            say("library.import_title"),
            "",
            say("guided.search.import_file"),
        )
        if path:
            text, well = self.vm.bring_in(path)
            show = QMessageBox.information if well else QMessageBox.warning
            show(self, say("library.import_title"), text)

    def _export(self):
        """Write the ticked papers to a file, or all if none is ticked."""
        ris, table = say("library.export_ris"), say("library.export_csv")
        path, kind = QFileDialog.getSaveFileName(
            self,
            say("library.export_title"),
            self.app.filer.export_place(["exports"], ["Library"], ".ris"),
            f"{ris};;{table}",
        )
        if not path:
            return
        if kind == table and not path.lower().endswith(".csv"):
            path = path.removesuffix(".ris") + ".csv"
        problem = self.app.filer.export(path, self.vm.to_export())
        if problem:
            QMessageBox.warning(self, say("app.name"), problem)


class LibraryGroup(QWidget):
    """A group of papers that can be opened and closed."""

    def __init__(self, page, name, entries):
        """Make the group. Its strips are only made when it is opened.

        Arguments:
        page -- the LibraryPage
        name -- the name of the group, or an empty text for the rest
        entries -- its Entry objects
        """
        super().__init__()
        self.page, self.name, self.entries = page, name, entries
        self.shown = 0
        way = page.vm.way
        if way == "read":
            self.title = say(f"library.{name}")
        else:
            self.title = name or say(f"library.rest.{way}")
        self.head = button("", self._turn, "group")
        tick = button(
            say("library.tick_group"),
            lambda: page._tick_many({e.key for e in entries}, True),
            "link",
        )
        self.list = QVBoxLayout()
        self.list.setSpacing(6)
        head = row(self.head, tick)
        head.setStretch(0, 1)
        box = column(head)
        box.addLayout(self.list)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        self.setLayout(box)
        self.is_open = False
        self._show(page.vm.is_open(name))

    def _show(self, on):
        """Open or close it.

        Arguments:
        on -- True to open it
        """
        self.is_open = on
        clear(self.list)
        self.shown = 0
        if on:
            self._more()
        arrow = "\u25be" if on else "\u25b8"
        self.head.setText(f"{arrow}  {self.title}  ({len(self.entries)})")

    def set_open(self, on):
        """Open or close it, and remember that.

        Arguments:
        on -- True to open it
        """
        if on != self.is_open:
            self._show(on)
            self.page.vm.set_open(self.name, on)

    def _turn(self):
        """Open it if it is closed, and the other way round."""
        self.set_open(not self.is_open)

    def _more(self):
        """Show the next papers of the group."""
        if self.shown:
            last = self.list.takeAt(self.list.count() - 1)
            clear(last.layout())
        for e in self.entries[self.shown : self.shown + SHOW]:
            self.list.addWidget(self.page.strip(e))
        self.shown += SHOW
        left = len(self.entries) - self.shown
        if left > 0:
            self.list.addLayout(row(more_button(left, self._more), None))


class ListPage(Place, Page):
    """The result of checking a whole reference list."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.nav = nav
        self.name = label("", "soft")
        self.list = QVBoxLayout()
        self.box.addWidget(label(say("home.list_title"), "title"))
        self.box.addWidget(self.name)
        self.box.addWidget(label(say("home.list_text")))
        self.box.addLayout(self.list)
        self.box.addStretch(1)
        app.list_checked.connect(self._show)

    def path(self):
        """Return the name of the document."""
        return [(self.name.text() or say("home.list_title"), None)]

    def start(self, name):
        """Clear the page for a new document.

        Arguments:
        name -- the name of the document
        """
        self.name.setText(name)
        clear(self.list)

    def _show(self, done, _finished):
        """Show the papers, the ones with a problem first.

        Arguments:
        done -- (paper, report) pairs
        _finished -- True when all are checked; the page looks the same
        """
        clear(self.list)
        for paper, report in sorted(done, key=lambda d: -d[1].level):
            role = paper_vm.level_role(report)
            who = paper_vm.authors(paper, 2)
            self.list.addWidget(
                Card(
                    label(report.verdict, "strong"),
                    label(paper["title"]),
                    label(f"{who}, {paper['year']}", "soft"),
                    row(
                        button(
                            say("card.details"),
                            lambda p=paper: self.nav.open_paper(p),
                            "link",
                        ),
                        None,
                    ),
                    role=role,
                )
            )
