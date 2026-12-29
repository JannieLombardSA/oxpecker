"""VIEW: the papers the person chose to keep."""

from PyQt6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...model.checker import short_authors
from ...model.findings import Level
from ...model.words import count, say
from ..paper_card import PaperCard
from ..widgets import (
    SHOW,
    Card,
    Cards,
    Chips,
    Flow,
    Page,
    button,
    clear,
    column,
    empty,
    label,
    more_button,
    row,
)


class LibraryPage(QWidget):
    """The library as cards, and a bar to do something with many at once."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.setObjectName("page")
        self.app, self.nav, self.shown = app, nav, SHOW
        self.ticked, self.stale = set(), True
        self.search = QLineEdit(placeholderText=say("library.hint"))
        self.search.setClearButtonEnabled(True)
        names = ("all", "pdf", "no_pdf", "warned")
        self.filters = Chips([(n, say(f"library.{n}")) for n in names], "all")
        self.tools = Flow(
            button(say("library.export"), self._export, "", "file"),
            button(say("library.recheck"), app.recheck_library, "", "done"),
        )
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
        box.addWidget(self.number)
        box.addLayout(self.list)
        box.addStretch(1)
        whole = column(self.page, self._make_bar())
        whole.setSpacing(0)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setStretch(0, 1)
        self.setLayout(whole)
        self.search.textChanged.connect(self._again)
        self.filters.changed.connect(self._again)
        app.library_changed.connect(self._news)

    def _make_bar(self):
        """Return the bar at the bottom. It stays in sight and in place."""
        self.all = QCheckBox(say("library.choose_all"))
        self.all.clicked.connect(self._tick_all)
        self.chosen = label("", "soft")
        self.remove = button(
            say("library.take_out"), self._take_out, "main", "out"
        )
        self.bar = QFrame()
        self.bar.setProperty("role", "bar")
        self.project = QPushButton(say("project.add"))
        self.project.setMenu(QMenu(self))
        self.project.menu().aboutToShow.connect(self._fill_menu)
        self.bar.setLayout(
            row(self.all, self.chosen, self.project, self.remove)
        )
        self.bar.layout().setStretch(1, 1)
        self.bar.layout().setContentsMargins(28, 10, 28, 10)
        return self.bar

    # ---- choosing many ----
    def _tick(self, key, on):
        """Note that a card was ticked.

        Arguments:
        key -- the paper's key
        on -- True if it is ticked now
        """
        if on:
            self.ticked.add(key)
        else:
            self.ticked.discard(key)
        self._show_ticked()

    def _tick_all(self, on):
        """Tick every paper that fits the search and the filter, or none.

        Arguments:
        on -- True for all of them, also those further down
        """
        keys = {e.key for e in self._chosen()}
        self.ticked = keys if on else set()
        for card in self.page.findChildren(PaperCard):
            card.ticked = card.key in self.ticked
            card.show_paper()
        self._show_ticked()

    def _show_ticked(self):
        """Say in the bar how many are ticked."""
        n = len(self.ticked)
        keys = {e.key for e in self._chosen()}
        self.all.setChecked(bool(keys) and keys <= self.ticked)
        self.chosen.setText(
            say("library.chosen", n=n) if n else say("library.choose_help")
        )
        self.remove.setEnabled(bool(n))
        self.project.setEnabled(bool(n))

    def _fill_menu(self):
        """Offer the projects to put the ticked papers in."""
        menu = self.project.menu()
        menu.clear()
        self.nav.project_menu(menu, self._add_to)

    def _add_to(self, number):
        """Put the ticked papers in a project.

        Arguments:
        number -- the project
        """
        papers = [e.paper for e in self._chosen() if e.key in self.ticked]
        self.nav.projects.add_papers(number, papers)
        self.app.told.emit(count("project.papers_added", len(papers)))

    def _take_out(self):
        """Take every ticked paper out."""
        papers = [
            e.paper for e in self.app.store.library() if e.key in self.ticked
        ]
        self.ticked = set()
        self.app.take_out(papers)
        self.refresh()

    # ---- showing ----
    def _news(self):
        """Count again. The cards draw themselves and keep their place."""
        self.stale = True
        if self.isVisible():
            self.number.setText(count("library.count", len(self._chosen())))

    def restored(self):
        """Show papers that were put back, if their cards are gone."""
        cards = self.page.findChildren(PaperCard)
        shown = {c.key for c in cards if c.isVisible()}
        first = [e.key for e in self._chosen()[: self.shown]]
        if self.isVisible() and not shown.issuperset(first):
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
        self.shown = SHOW
        self.refresh()

    def _chosen(self):
        """Return the entries that fit the search and the filter."""
        want, name = self.search.text().lower(), self.filters.value
        out = []
        for e in self.app.store.library():
            p = e.paper
            text = f"{p['title']} {' '.join(p['authors'])} {p['journal']}"
            warned = e.report and e.report.level >= Level.CAUTION
            fits = {
                "all": True,
                "pdf": bool(e.pdf),
                "no_pdf": not e.pdf,
                "warned": bool(warned),
            }
            if want in text.lower() and fits[name]:
                out.append(e)
        return out

    def refresh(self):
        """Draw the page."""
        self.stale = False
        self._ask_about_old()
        clear(self.list)
        entries = self._chosen()
        self.ticked &= {e.key for e in entries}
        self.bar.setVisible(bool(entries))
        self._show_ticked()
        there = bool(self.app.store.library())
        for part in (self.search, self.filters, self.number):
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
        self.list.addWidget(Cards(map(self._card, entries[: self.shown])))
        left = len(entries) - self.shown
        if left > 0:
            self.list.addLayout(row(more_button(left, self._more), None))

    def _card(self, entry):
        """Return the card of one paper.

        Arguments:
        entry -- the Entry from the library
        """
        card = PaperCard(entry.paper, self.app, self.nav, on_tick=self._tick)
        if entry.key in self.ticked:
            card.ticked = True
            card.show_paper()
        return card

    def _more(self):
        """Show more cards."""
        self.shown += SHOW
        self.refresh()

    def _ask_about_old(self):
        """Ask about papers that an older version added by itself."""
        n = self.app.store.old_count()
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
        self.app.store.settle_old(keep)
        self.refresh()

    def _export(self):
        """Write the ticked papers to a file, or all if none is ticked."""
        ris, table = say("library.export_ris"), say("library.export_csv")
        path, kind = QFileDialog.getSaveFileName(
            self, say("library.export_title"), "library.ris", f"{ris};;{table}"
        )
        if not path:
            return
        if kind == table and not path.lower().endswith(".csv"):
            path = path.removesuffix(".ris") + ".csv"
        papers = [
            e.paper
            for e in self._chosen()
            if not self.ticked or e.key in self.ticked
        ]
        problem = self.app.export(path, papers)
        if problem:
            QMessageBox.warning(self, say("app.name"), problem)


class ListPage(Page):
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
            role = "card"
            if report.level >= Level.SERIOUS:
                role = "danger"
            elif report.level >= Level.UNKNOWN:
                role = "warn"
            who = short_authors(paper["authors"], 2)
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
