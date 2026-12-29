"""VIEW: research projects: papers, notes, statements and references."""

from html import escape

from PyQt6.QtCore import QMimeData, Qt
from PyQt6.QtGui import QGuiApplication, QTextDocument, QTextDocumentWriter
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...model import projects, references
from ...model.words import count, say
from ...viewmodel.projects_vm import tidy
from ..widgets import (
    Card,
    Cards,
    Chips,
    Flow,
    Note,
    Page,
    badge,
    button,
    clear,
    column,
    empty,
    label,
    rich_label,
    row,
)
from .source_form import SourceForm

PAPERS, NOTES, STATEMENTS, REFERENCES = "papers", "notes", "statements", "refs"
_TONES = {projects.MINE: "", projects.AI: "warn", projects.PAPER: "soft"}
SELECT = (
    Qt.TextInteractionFlag.TextSelectableByMouse
    | Qt.TextInteractionFlag.TextSelectableByKeyboard
)


class ProjectsPage(Page):
    """The list of projects, or one open project."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__(1100)
        self.app, self.nav, self.vm = app, nav, nav.projects
        self.offers = {}  # statement -> sentences that may fit
        self.head, self.body = QVBoxLayout(), QVBoxLayout()
        self.head.setSpacing(10)
        self.body.setSpacing(12)
        names = (PAPERS, NOTES, STATEMENTS, REFERENCES)
        self.tabs = Chips(
            [(n, say(f"project.tab.{n}")) for n in names], PAPERS
        )
        self.tabs.changed.connect(self._draw)
        self.box.addLayout(self.head)
        self.box.addWidget(self.tabs)
        self.box.addLayout(self.body)
        self.box.addStretch(1)
        self.vm.changed.connect(self._draw)
        self.vm.looked.connect(self._looked)

    def refresh(self):
        """Show the list of projects."""
        self.vm.id = None
        self.tabs.hide()
        clear(self.head)
        clear(self.body)
        self.head.addWidget(label(say("project.title"), "title"))
        self.head.addWidget(label(say("project.text"), "soft"))
        self.name = QLineEdit(placeholderText=say("project.name_hint"))
        self.name.returnPressed.connect(self._create)
        self.head.addLayout(
            row(self.name, button(say("project.start"), self._create, "main"))
        )
        cards = []
        for number, changed, data in self.vm.store.all():
            n = len(self.vm.store.papers(number))
            about = (
                count("project.n_papers", n),
                count("project.n_notes", len(data["notes"])),
                count("project.n_statements", len(data["statements"])),
            )
            card = Card(
                button(data["name"], lambda i=number: self.open(i), "title"),
                label(data["question"], "soft"),
                label(" \u00b7 ".join(about), "soft"),
                label(say("guided.changed", when=changed[:10]), "soft"),
            )
            cards.append(card)
        if cards:
            self.body.addWidget(Cards(cards))
        else:
            self.body.addWidget(
                empty(say("project.empty_title"), say("project.empty_text"))
            )
        self.top()

    def _create(self):
        """Start a project."""
        name = self.name.text().strip()
        if name:
            self.open(self.vm.create(name))
        else:
            self.name.setFocus()

    def open(self, number):
        """Open a project.

        Arguments:
        number -- its number
        """
        self.offers = {}
        self.vm.open(number)
        self.top()

    # ---- one project ----
    def _draw(self, *_):
        """Draw the open project again.

        Arguments:
        _ -- the chosen tab, which the row of tabs knows already
        """
        if not self.vm.id:
            return
        spot = self.verticalScrollBar().value()
        clear(self.head)
        clear(self.body)
        self.tabs.show()
        data, papers = self.vm.data, self.vm.papers
        numbers = {
            PAPERS: len(papers),
            NOTES: len(data["notes"]),
            STATEMENTS: len(data["statements"]),
        }
        for name, n in numbers.items():
            self.tabs.words(name, f"{say(f'project.tab.{name}')} ({n})")
        self.head.addWidget(
            button(say("project.all"), self.refresh, "link", "back"),
            0,
            Qt.AlignmentFlag.AlignLeft,
        )
        self.head.addWidget(label(data["name"], "title"))
        question = QLineEdit(data["question"])
        question.setPlaceholderText(say("project.question_hint"))
        question.editingFinished.connect(
            lambda: self.vm.save(question=question.text().strip())
        )
        self.head.addWidget(question)
        self.head.addLayout(
            Flow(
                button(say("project.export"), self._export, "", "file"),
                button(say("project.rename"), self._rename),
            )
        )
        {
            PAPERS: self._papers,
            NOTES: self._notes,
            STATEMENTS: self._statements,
            REFERENCES: self._references,
        }[self.tabs.value]()
        self.verticalScrollBar().setValue(spot)

    def _rename(self):
        """Give the project another name."""
        old = self.vm.data["name"]
        name, ok = QInputDialog.getText(
            self, say("project.rename"), say("project.name"), text=old
        )
        if ok and name.strip():
            self.vm.save(name=name.strip())
            self._draw()

    # ---- papers ----
    def _papers(self):
        """Show the papers of the project."""
        self.body.addWidget(label(say("project.papers_help"), "soft"))
        self.body.addLayout(
            Flow(
                button(
                    say("project.from_library"),
                    lambda: self.nav.go("library"),
                    "main",
                    "library",
                ),
                button(say("refs.add"), self._add_source, "", "add"),
            )
        )
        cards = []
        for key, (paper, facts) in self.vm.papers.items():
            entry = self.app.store.entry(key)
            tools = Flow()
            if entry and entry.pdf:
                tools.addWidget(
                    button(
                        say("nav.reader"),
                        lambda p=paper: self.nav.read(p),
                        "main",
                        "read",
                    )
                )
            if not key.startswith("own:"):
                tools.addWidget(
                    button(
                        say("project.details"),
                        lambda p=paper: self.nav.open_paper(p),
                    )
                )
            tools.addWidget(
                button(
                    say("project.take_out"),
                    lambda k=key: self.vm.remove_paper(k),
                )
            )
            cards.append(
                Card(
                    label(facts.get("title") or paper["title"], "strong"),
                    label(projects.cite_short(facts), "soft"),
                    tools,
                )
            )
        if cards:
            self.body.addWidget(Cards(cards))

    def _add_source(self):
        """Add a source by hand."""
        form = SourceForm(self.nav)
        if form.exec() == QDialog.DialogCode.Accepted:
            self.vm.add_source(form.facts)

    # ---- notes ----
    def _notes(self):
        """Show the notes, with who wrote each one."""
        self.body.addWidget(label(say("project.notes_help"), "soft"))
        new = Note("", say("project.note_hint"))
        self.body.addWidget(new)
        self.body.addLayout(
            row(
                button(
                    say("project.add_note"),
                    lambda: self._new_note(new),
                    "main",
                    "add",
                ),
                None,
            )
        )
        for n in self.vm.data["notes"]:
            kind = say(f"project.kind.{n['kind']}")
            tags = Flow(badge(kind, _TONES[n["kind"]]))
            tools = Flow()
            if n.get("key") in self.vm.papers:
                paper, facts = self.vm.papers[n["key"]]
                name = projects.cite_short(facts)
                if n.get("page"):
                    name += ", " + say("summary.page", n=n["page"])
                tags.addWidget(badge(name, "soft"))
                tools.addWidget(self._show_button(paper, n["text"], n["page"]))
            # What a paper says must stay as the paper says it.
            if n["kind"] == projects.MINE:
                tools.addWidget(
                    button(
                        say("project.change"),
                        lambda one=n: self._change_note(one),
                    )
                )
            tools.addWidget(
                button(
                    say("project.remove"),
                    lambda i=n["id"]: self.vm.change_note(i, ""),
                )
            )
            text = label(n["text"])
            text.setTextInteractionFlags(SELECT)
            self.body.addWidget(Card(tags, text, tools))

    def _new_note(self, field):
        """Save what the person wrote.

        Arguments:
        field -- where it was written
        """
        if field.toPlainText().strip():
            self.vm.add_note(projects.MINE, field.toPlainText())

    def _change_note(self, note):
        """Let the person change a note.

        Arguments:
        note -- the note
        """
        text, ok = QInputDialog.getMultiLineText(
            self, say("project.change"), say("project.note"), note["text"]
        )
        if ok and text.strip():
            self.vm.change_note(note["id"], text)

    def _show_button(self, paper, quote, page):
        """Return a button that shows a sentence in its paper.

        Arguments:
        paper -- the paper dictionary
        quote -- the sentence
        page -- its page, or 0
        """
        return button(
            say("project.show"),
            lambda: self.nav.read_at(paper, quote, page),
            "",
            "read",
        )

    # ---- statements ----
    def _statements(self):
        """Show the statements and what stands behind them."""
        vm = self.vm
        self.body.addWidget(label(say("project.statements_help"), "soft"))
        new = QLineEdit(placeholderText=say("project.statement_hint"))

        def add():
            """Add the statement that was typed."""
            if new.text().strip():
                vm.add_statement(new.text())

        new.returnPressed.connect(add)
        self.body.addLayout(
            row(new, button(say("project.add_statement"), add, "main"))
        )
        reports = vm.reports()
        for s in vm.data["statements"]:
            self.body.addWidget(self._statement(s, reports))
        left = projects.unused(vm.data, vm.papers)
        if vm.data["statements"] and left:
            names = [projects.cite_short(vm.papers[k][1]) for k in left]
            self.body.addWidget(
                Card(
                    label(count("project.unused", len(left)), "strong"),
                    label("; ".join(names), "soft"),
                )
            )

    def _statement(self, s, reports):
        """Return the card of one statement.

        Arguments:
        s -- the statement
        reports -- key -> Report or None
        """
        vm = self.vm
        card = Card(label(s["text"], "heading"))
        for tone, text in projects.health(s, vm.papers, reports):
            card.box.addWidget(label(text, tone))
        for side in (projects.FOR, projects.AGAINST):
            mine = [
                e
                for e in s["evidence"]
                if e["side"] == side and e["key"] in vm.papers
            ]
            if mine:
                card.box.addWidget(label(say(f"project.{side}"), "strong"))
            for e in mine:
                paper, facts = vm.papers[e["key"]]
                drop = button(
                    say("project.remove"),
                    lambda i=e["id"]: vm.drop_evidence(s["id"], i),
                )
                card.box.addWidget(label(f"\u201c{e['quote']}\u201d", "quote"))
                card.box.addLayout(
                    Flow(
                        badge(self._where(facts, e["page"]), "soft"),
                        self._show_button(paper, e["quote"], e["page"]),
                        drop,
                    )
                )
        self._offer(card, s)
        card.box.addLayout(
            Flow(
                button(
                    say("project.look"),
                    lambda: self._look(s),
                    "main",
                    "find",
                ),
                self._from_notes(s),
                button(
                    say("project.change"), lambda: self._change_statement(s)
                ),
                button(
                    say("project.remove"),
                    lambda: vm.change_statement(s["id"], ""),
                ),
            )
        )
        return card

    @staticmethod
    def _where(facts, page):
        """Return a short name for a paper and a page.

        Arguments:
        facts -- the CSL-JSON
        page -- the page, or 0
        """
        name = projects.cite_short(facts)
        return f"{name}, {say('summary.page', n=page)}" if page else name

    def _look(self, s):
        """Look for sentences that may fit a statement.

        Arguments:
        s -- the statement
        """
        self.app.told.emit(say("project.looking"))
        self.vm.look(s)

    def _looked(self, statement, found):
        """Offer the sentences that may fit.

        Arguments:
        statement -- the name of the statement
        found -- a list of (key, page, sentence)
        """
        self.offers[statement] = found
        if not found:
            self.app.told.emit(say("project.found_nothing"))
        self._draw()

    def _offer(self, card, s):
        """Ask the person what each sentence that was found means.

        Arguments:
        card -- the card of the statement
        s -- the statement
        """
        offers = self.offers.get(s["id"], [])
        if offers:
            card.box.addWidget(label(say("project.decide"), "strong"))
        for one in offers:
            key, page, text = one
            if key not in self.vm.papers:
                continue
            paper, facts = self.vm.papers[key]
            card.box.addWidget(
                Card(
                    label(f"\u201c{text}\u201d"),
                    label(self._where(facts, page), "soft"),
                    Flow(
                        button(
                            say("project.supports"),
                            lambda o=one: self._judge(s, o, projects.FOR),
                        ),
                        button(
                            say("project.contradicts"),
                            lambda o=one: self._judge(s, o, projects.AGAINST),
                        ),
                        button(
                            say("project.not_relevant"),
                            lambda o=one: self._judge(s, o, ""),
                        ),
                        self._show_button(paper, text, page),
                    ),
                )
            )

    def _judge(self, s, one, side):
        """Use a sentence, or put it aside.

        Arguments:
        s -- the statement
        one -- (key, page, sentence)
        side -- FOR, AGAINST, or an empty text for not relevant
        """
        self.offers[s["id"]] = [o for o in self.offers[s["id"]] if o != one]
        if side:
            key, page, text = one
            self.vm.add_evidence(s["id"], key, page, text, side)
        else:
            self._draw()

    def _from_notes(self, s):
        """Return a button to use a quote that was saved before.

        Arguments:
        s -- the statement
        """
        have = {e["quote"] for e in s["evidence"]}
        out = QPushButton(say("project.from_quotes"))
        menu = QMenu(out)
        for n in self.vm.data["notes"]:
            # Only a paper's own words can be evidence. A summary by the
            # model can't.
            if (
                n["kind"] != projects.PAPER
                or n["key"] not in self.vm.papers
                or n["text"] in have
            ):
                continue
            short = n["text"][:70].replace("&", "&&")
            side_menu = menu.addMenu(short)
            for side, words in (
                (projects.FOR, "supports"),
                (projects.AGAINST, "contradicts"),
            ):
                side_menu.addAction(
                    say(f"project.{words}"),
                    lambda n=n, side=side: self.vm.add_evidence(
                        s["id"], n["key"], n["page"], n["text"], side
                    ),
                )
        if menu.isEmpty():
            menu.addAction(say("project.no_quotes")).setEnabled(False)
        out.setMenu(menu)
        return out

    def _change_statement(self, s):
        """Let the person write a statement differently.

        Arguments:
        s -- the statement
        """
        text, ok = QInputDialog.getMultiLineText(
            self, say("project.change"), say("project.statement"), s["text"]
        )
        if ok and text.strip():
            self.vm.change_statement(s["id"], text)

    # ---- references ----
    def _references(self):
        """Show the reference list in the chosen style."""
        vm = self.vm
        problem = vm.ready()
        if problem:
            self.body.addWidget(label(problem, "warn"))
            return
        self.body.addWidget(label(say("refs.style"), "strong"))
        self.styles = QComboBox()
        # A long name must not make the page wider than the window.
        self.styles.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.styles.setMinimumContentsLength(20)
        search = QLineEdit(placeholderText=say("refs.search_style"))
        search.setClearButtonEnabled(True)
        self._fill_styles("")
        search.textChanged.connect(self._fill_styles)
        self.styles.activated.connect(self._set_style)
        self.body.addWidget(self.styles)
        self.body.addWidget(search)
        self.body.addLayout(
            Flow(
                button(say("refs.copy_all"), self._copy_all, "main"),
                button(say("refs.add"), self._add_source, "", "add"),
            )
        )
        if not vm.papers:
            self.body.addWidget(label(say("refs.none"), "soft"))
            return
        keys = list(vm.papers)
        try:
            written, cited = vm.references([(k, 0) for k in keys])
        except ValueError:
            self.body.addWidget(label(say("refs.bad_style"), "warn"))
            return
        cited = dict(zip(keys, cited))
        for key, html in written:
            facts = vm.papers[key][1]
            card = Card(rich_label(tidy(html)))
            for problem in references.problems(facts):
                card.box.addWidget(label(problem, "warn"))
            card.box.addLayout(
                Flow(
                    button(
                        say("refs.copy_one"),
                        lambda h=tidy(html): self._copy(h),
                    ),
                    button(
                        say("refs.copy_cite", text=_plain(cited[key])),
                        lambda h=cited[key]: self._copy(h),
                    ),
                    button(
                        say("refs.correct"),
                        lambda k=key, f=facts: self._correct(k, f),
                    ),
                )
            )
            self.body.addWidget(card)
        self.body.addWidget(label(say("refs.credit"), "soft"))

    def _fill_styles(self, words):
        """Show the styles that fit what was typed.

        Arguments:
        words -- what was typed
        """
        now = self.vm.data["style"]
        found = references.styles(words)
        if not words.strip() and now not in [s.name for s in found]:
            file = references.STYLES / f"{now}.csl"
            found.insert(0, references.Style(now, references.title_of(file)))
        self.styles.clear()
        for s in found:
            self.styles.addItem(s.title, s.name)
        if words.strip():
            # Nothing is chosen until the person picks one from the list.
            self.styles.setPlaceholderText(
                count("refs.styles_found", len(found))
            )
            self.styles.setCurrentIndex(-1)
        else:
            self.styles.setCurrentIndex(self.styles.findData(now))

    def _set_style(self, i):
        """Use another style.

        Arguments:
        i -- its place in the list
        """
        self.vm.save(style=self.styles.itemData(i))
        self._draw()

    def _correct(self, key, facts):
        """Let the person correct the details of a source.

        Arguments:
        key -- the paper's key
        facts -- its CSL-JSON
        """
        form = SourceForm(self.nav, facts)
        if form.exec() == QDialog.DialogCode.Accepted:
            self.vm.set_facts(key, form.facts)

    def _copy_all(self):
        """Copy the whole list."""
        self._copy(self.vm.references_html())

    def _copy(self, html):
        """Copy text, so that Word and Writer keep the italics.

        Arguments:
        html -- the text
        """
        both = QMimeData()
        both.setHtml(html)
        both.setText(_plain(html))
        QGuiApplication.clipboard().setMimeData(both)
        self.app.told.emit(say("summary.copied"))

    # ---- export ----
    def _export(self):
        """Save the outline of a chapter for Word or LibreOffice."""
        start = f"{self.vm.data['name']}.odt".replace("/", "-")
        path, _ = QFileDialog.getSaveFileName(
            self, say("project.export"), start, say("project.odt")
        )
        if not path:
            return
        if not path.endswith(".odt"):
            path += ".odt"
        document = QTextDocument()
        document.setHtml(self.vm.outline_html())
        kept = QTextDocumentWriter(path, b"ODF").write(document)
        self.app.told.emit(
            say("project.exported" if kept else "project.not_exported")
        )


def _plain(html):
    """Return HTML as text without marks.

    Arguments:
    html -- the HTML
    """
    document = QTextDocument()
    document.setHtml(html or escape(""))
    return document.toPlainText().strip()
