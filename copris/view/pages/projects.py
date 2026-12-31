"""VIEW: research projects: papers, statements, references and sections."""

from html import escape

from PyQt6.QtCore import QMimeData
from PyQt6.QtGui import (
    QFont,
    QGuiApplication,
    QTextDocument,
    QTextDocumentWriter,
)
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QMenu,
    QVBoxLayout,
)

from ...model.words import count, say
from ...viewmodel.projects_vm import AGAINST, FOR
from ...viewmodel.sections_vm import ALL
from ..place import Place
from ..removing import delete
from ..style_picker import StylePicker
from ..widgets import (
    Card,
    Cards,
    Chips,
    Flow,
    MenuButton,
    Page,
    badge,
    button,
    clear,
    empty,
    label,
    rich_label,
    row,
)
from .project_notes import NotesView
from .section_form import SectionForm, section_menu
from .source_form import SourceForm

PAPERS, NOTES, STATEMENTS, REFERENCES = "papers", "notes", "statements", "refs"


class ProjectsPage(Place, Page):
    """The list of projects, or one open project."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel, which every page gets
        nav -- the main window
        """
        super().__init__(1100)
        self.nav, self.vm = nav, nav.projects
        self.head, self.body = QVBoxLayout(), QVBoxLayout()
        self.head.setSpacing(10)
        self.body.setSpacing(12)
        self.parts = QVBoxLayout()  # the sections, if there are any
        names = (PAPERS, NOTES, STATEMENTS, REFERENCES)
        self.tabs = Chips(
            [(n, say(f"project.tab.{n}")) for n in names], PAPERS
        )
        self.tabs.changed.connect(self._draw)
        self.box.addLayout(self.head)
        self.box.addWidget(self.tabs)
        self.box.addLayout(self.parts)
        self.box.addLayout(self.body)
        self.box.addStretch(1)
        self.vm.changed.connect(self._draw)

    def refresh(self):
        """Show the list of projects."""
        self.vm.close()
        self.tabs.hide()
        clear(self.head)
        clear(self.parts)
        clear(self.body)
        self.head.addWidget(label(say("project.title"), "title"))
        self.head.addWidget(label(say("project.text"), "soft"))
        self.name = QLineEdit(placeholderText=say("project.name_hint"))
        self.name.returnPressed.connect(self._create)
        start = button(say("project.start"), self._create, "main", "add")
        line = row(self.name, start)
        self.name.setAccessibleName(say("project.name"))
        self.head.addWidget(
            Card(
                label(say("project.new_title"), "heading"),
                label(say("project.name"), "strong"),
                line,
            )
        )
        cards = [
            Card(
                button(name, lambda i=number: self.open(i), "title"),
                *([label(question)] if question else []),
                label(about, "soft"),
                label(when, "soft"),
                row(
                    button(
                        say("project.delete"),
                        lambda i=number: self._delete(i),
                        "link",
                    ),
                    None,
                ),
            )
            for number, name, question, about, when in self.vm.overview()
        ]
        if cards:
            self.body.addWidget(label(say("project.yours"), "heading"))
            self.body.addWidget(Cards(cards))
        else:
            self.body.addWidget(
                empty(say("project.empty_title"), say("project.empty_text"))
            )
        self.top()

    def _delete(self, number):
        """Delete a project, if the person agrees.

        Arguments:
        number -- its number
        """
        if delete(self, self.vm.removal(number)):
            self.refresh()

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
        self.vm.open(number)
        self.top()

    # ---- for the bars at the top ----
    def spot(self):
        """Return the project and the tab that are open."""
        here = (self.vm.id, self.tabs.value) if self.vm.id else None
        return here, here

    def go_to(self, load):
        """Open a project again, or the list.

        Arguments:
        load -- (number, tab), or None for the list

        Returns:
        False if the project was deleted.
        """
        if not load:
            self.refresh()
            return True
        number, tab = load
        if number not in dict(self.vm.names()):
            return False
        self.tabs.show_chosen(tab)
        self.open(number)
        return True

    def path(self):
        """Return the name of the project."""
        return [(self.vm.data["name"], None)] if self.vm.id else []

    def can(self):
        """Return what can be done with the open project."""
        if not self.vm.id:
            return {}
        number = self.vm.id
        return {"delete": lambda: self._delete(number)}

    def saved_state(self):
        """Return that everything is saved, once something is open."""
        return say("bar.state") if self.vm.id else ""

    # ---- one project ----
    def _draw(self, *_):
        """Draw the open project again, without the page jumping.

        Arguments:
        _ -- the chosen tab, which the row of tabs knows already
        """
        if self.vm.id:
            self.keep_place(self._draw_now)

    def _draw_now(self):
        """Draw the open project."""
        clear(self.head)
        clear(self.parts)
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
        self.head.addWidget(label(data["name"], "title"))
        question = QLineEdit(data["question"])
        question.setAccessibleName(say("project.question_hint"))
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
        if self.tabs.value != REFERENCES:
            self._sections()
        {
            PAPERS: self._papers,
            NOTES: self._notes,
            STATEMENTS: self._statements,
            REFERENCES: self._references,
        }[self.tabs.value]()

    # ---- sections ----
    def _sections(self):
        """Show the sections, or only the way to make them."""
        vm = self.vm.sections
        if not vm.list:
            make = button(say("section.make"), self._arrange, "link", "add")
            self.parts.addLayout(row(make, None))
            return
        kind = self.tabs.value
        chips = Chips(
            [
                (one, f"{vm.name(one)} ({vm.how_many(kind, one)})")
                for one in (ALL, *(i for i, _ in vm.places))
            ],
            vm.chosen,
        )
        chips.changed.connect(vm.choose)
        change = button(say("section.change"), self._arrange, "link")
        line = row(chips, change)
        line.setStretch(0, 1)
        self.parts.addLayout(line)

    def _arrange(self):
        """Let the person make, rename, order and remove sections."""
        form = SectionForm(self, self.vm.sections.list)
        if form.exec():
            self.vm.sections.arrange(form.wanted())

    def _groups(self, kind):
        """Give each section with its things, under its own heading.

        Arguments:
        kind -- "papers" or "statements"

        Returns:
        A generator of lists of things. The heading is put on the page
        before each one.
        """
        vm = self.vm.sections
        if vm.chosen != ALL and not vm.shown(kind):
            self.body.addWidget(label(say("section.empty"), "soft"))
        for section, items in vm.shown(kind):
            if vm.list and vm.chosen == ALL:
                self.body.addWidget(label(vm.name(section), "heading"))
            yield items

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
        for keys in self._groups(PAPERS):
            self.body.addWidget(Cards([self._paper(key) for key in keys]))

    def _paper(self, key):
        """Return the card of one paper.

        Arguments:
        key -- its key
        """
        vm, (paper, facts) = self.vm.sections, self.vm.papers[key]
        tools = Flow()
        if self.vm.has_pdf(key):
            tools.addWidget(
                button(
                    say("nav.reader"),
                    lambda: self.nav.read(paper),
                    "main",
                    "read",
                )
            )
        if self.vm.has_page(key):
            tools.addWidget(
                button(
                    say("project.details"),
                    lambda: self.nav.open_paper(paper),
                )
            )
        tools.addWidget(
            button(
                say("project.take_out"),
                lambda: self.vm.remove_paper(key),
            )
        )
        if vm.list:
            have = vm.of_paper(key)
            names = ", ".join(vm.name(s) for s in have)
            tools.addWidget(
                section_menu(
                    self,
                    vm,
                    say("section.now", name=names),
                    lambda s: vm.switch_paper(key, s),
                    have,
                    several=True,
                )
            )
        return Card(
            label(facts.get("title") or paper["title"], "strong"),
            label(self.vm.name_of(key), "soft"),
            tools,
        )

    def _add_source(self):
        """Add a source by hand."""
        form = SourceForm(self.nav)
        if form.exec() == QDialog.DialogCode.Accepted:
            self.vm.add_source(form.vm.facts)

    # ---- notes ----
    def _notes(self):
        """Show the notes, with where each one comes from."""
        self.body.addWidget(NotesView(self))

    def show_button(self, paper, quote, page):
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
        for items in self._groups(STATEMENTS):
            for s in items:
                self.body.addWidget(self._statement(s))
        names = vm.unused()
        if names:
            self.body.addWidget(
                Card(
                    label(count("project.unused", len(names)), "strong"),
                    label("; ".join(names), "soft"),
                )
            )

    def _statement(self, s):
        """Return the card of one statement.

        Arguments:
        s -- the statement
        """
        vm = self.vm
        card = Card(label(s["text"], "heading"))
        for tone, text in vm.health(s):
            card.box.addWidget(label(text, tone))
        for side in (FOR, AGAINST):
            mine = vm.evidence(s, side)
            if mine:
                card.box.addWidget(label(say(f"project.{side}"), "strong"))
            for e in mine:
                paper, _ = vm.papers[e["key"]]
                drop = button(
                    say("project.remove"),
                    lambda i=e["id"]: vm.drop_evidence(s["id"], i),
                )
                card.box.addWidget(label(f"\u201c{e['quote']}\u201d", "quote"))
                card.box.addLayout(
                    Flow(
                        badge(vm.name_of(e["key"], e["page"]), "soft"),
                        self.show_button(paper, e["quote"], e["page"]),
                        drop,
                    )
                )
        self._offer(card, s)
        places = vm.sections
        move = (
            [
                section_menu(
                    self,
                    places,
                    say("section.now", name=places.name(places.of(s))),
                    lambda to: places.move([s["id"]], to),
                    [places.of(s)],
                )
            ]
            if places.list
            else []
        )
        card.box.addLayout(
            Flow(
                *move,
                button(
                    say("project.look"),
                    lambda: vm.look(s),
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

    def _offer(self, card, s):
        """Ask the person what each sentence that was found means.

        Arguments:
        card -- the card of the statement
        s -- the statement
        """
        offers = self.vm.offered(s)
        if offers:
            card.box.addWidget(label(say("project.decide"), "strong"))
        for one in offers:
            key, page, text = one
            paper, _ = self.vm.papers[key]
            card.box.addWidget(
                Card(
                    label(f"\u201c{text}\u201d"),
                    label(self.vm.name_of(key, page), "soft"),
                    Flow(
                        button(
                            say("project.supports"),
                            lambda o=one: self.vm.judge(s, o, FOR),
                        ),
                        button(
                            say("project.contradicts"),
                            lambda o=one: self.vm.judge(s, o, AGAINST),
                        ),
                        button(
                            say("project.not_relevant"),
                            lambda o=one: self.vm.judge(s, o, ""),
                        ),
                        self.show_button(paper, text, page),
                    ),
                )
            )

    def _from_notes(self, s):
        """Return a button to use a quote that was saved before.

        Arguments:
        s -- the statement
        """
        out = MenuButton(say("project.from_quotes"))
        menu = QMenu(out)
        for n in self.vm.quotes(s):
            short = n["text"][:70].replace("&", "&&")
            side_menu = menu.addMenu(short)
            for side, words in (
                (FOR, "supports"),
                (AGAINST, "contradicts"),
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
        self.styles = StylePicker(vm.styles, vm.data["style"])
        self.styles.chosen.connect(self._set_style)
        self.body.addWidget(self.styles)
        self.body.addLayout(
            Flow(
                button(say("refs.copy_all"), self._copy_all, "main"),
                button(say("refs.add"), self._add_source, "", "add"),
            )
        )
        if not vm.papers:
            self.body.addWidget(label(say("refs.none"), "soft"))
            return
        try:
            written = vm.written()
        except ValueError:
            self.body.addWidget(label(say("refs.bad_style"), "warn"))
            return
        for key, html, cited, missing in written:
            facts = vm.papers[key][1]
            card = Card(rich_label(html))
            for problem in missing:
                card.box.addWidget(label(problem, "warn"))
            card.box.addLayout(
                Flow(
                    button(
                        say("refs.copy_one"),
                        lambda h=html: self._copy(h),
                    ),
                    button(
                        say("refs.copy_cite", text=_plain(cited)),
                        lambda h=cited: self._copy(h),
                    ),
                    button(
                        say("refs.correct"),
                        lambda k=key, f=facts: self._correct(k, f),
                    ),
                )
            )
            self.body.addWidget(card)
        self.body.addWidget(label(say("refs.credit"), "soft"))

    def _set_style(self, name):
        """Use another style.

        Arguments:
        name -- its name
        """
        self.vm.save(style=name)
        self._draw()

    def _correct(self, key, facts):
        """Let the person correct the details of a source.

        Arguments:
        key -- the paper's key
        facts -- its CSL-JSON
        """
        form = SourceForm(self.nav, facts)
        if form.exec() == QDialog.DialogCode.Accepted:
            self.vm.set_facts(key, form.vm.facts)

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
        self.nav.tell(say("summary.copied"))

    # ---- export ----
    def _export(self):
        """Save the outline of a chapter for Word or LibreOffice."""
        section = self.vm.sections.chosen
        html = self.vm.cites.document(("statements", "notes"), section)
        self.save_document(html, self.document_place(section))

    def document_place(self, section, more="Outline"):
        """Return where a document of this project belongs, with its name.

        Arguments:
        section -- a section, or ALL
        more -- what else goes in the name, or an empty text
        """
        name = self.vm.data["name"]
        inside = "" if section == ALL else self.vm.sections.name(section)
        return self.vm.app.filer.export_place(
            ["projects", name], [name, more, inside], ".docx"
        )

    def save_document(self, html, name):
        """Save a text for Word or LibreOffice.

        Arguments:
        html -- the text
        name -- the path to begin with, which the person can change
        """
        word, office = say("project.docx"), say("project.odt")
        path, kind = QFileDialog.getSaveFileName(
            self, say("project.save_as"), name, f"{word};;{office}"
        )
        if not path:
            return
        ending = ".odt" if kind == office else ".docx"
        if path.lower().endswith((".docx", ".odt")):
            stem, _, typed = path.rpartition(".")
            # The kind that was chosen in the window goes before the name.
            path = stem + (ending if kind else f".{typed.lower()}")
        else:
            path += ending
        if path.endswith(".docx"):
            kept = self.vm.cites.save_word(path, html)
        else:
            document = QTextDocument()
            document.setDefaultFont(QFont("Arial", 11))
            document.setDefaultStyleSheet(self.vm.cites.style_sheet())
            document.setHtml(html)
            kept = QTextDocumentWriter(path, b"ODF").write(document)
        self.nav.tell(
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
