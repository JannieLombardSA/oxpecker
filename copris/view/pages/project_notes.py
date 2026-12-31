"""VIEW: the notes of a project, each with where it comes from."""

from html import escape

from PyQt6.QtCore import QMimeData
from PyQt6.QtGui import QGuiApplication, QTextDocument
from PyQt6.QtWidgets import (
    QCheckBox,
    QInputDialog,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from ...model.words import count, say
from ...viewmodel.projects_vm import AI, MINE, PAPER
from ...viewmodel.sections_vm import ALL
from ..widgets import (
    Card,
    Flow,
    MenuButton,
    Note,
    badge,
    button,
    label,
    rich_label,
)
from .section_form import section_menu

_TONES = {MINE: "", AI: "warn", PAPER: "soft"}


class NotesView(QWidget):
    """Notes in their sections, to cite, move and save as a document."""

    draft = ""  # a note that was typed but not added yet

    def __init__(self, page):
        """Show the notes.

        Arguments:
        page -- the ProjectsPage
        """
        super().__init__()
        self.page, self.vm = page, page.vm
        self.places, self.cites = page.vm.sections, page.vm.cites
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(12)
        self.box.addWidget(label(say("project.notes_help"), "soft"))
        self.new = Note(NotesView.draft, say("project.note_hint"))
        self.new.textChanged.connect(self._typed)
        self.box.addWidget(self.new)
        tools = Flow(
            button(say("project.add_note"), self._add, "main", "add"),
        )
        if self.vm.data["notes"]:
            tools.addWidget(self._export_button())
        self.box.addLayout(tools)
        shown = self.places.shown("notes")
        if self.places.list and shown:
            self.box.addLayout(self._together())
        if self.places.chosen != ALL and not shown:
            self.box.addWidget(label(say("section.empty"), "soft"))
        every = [n for _, notes in shown for n in notes]
        self.cited = self.cites.for_notes(every)
        for section, notes in shown:
            if self.places.list and self.places.chosen == ALL:
                name = f"{self.places.name(section)} ({len(notes)})"
                self.box.addWidget(label(name, "heading"))
            for n in notes:
                self.box.addWidget(self._card(n))

    # ---- a new note ----
    def _typed(self):
        """Keep what is typed, also when the page is drawn again."""
        NotesView.draft = self.new.toPlainText()

    def _add(self):
        """Save what the person wrote, in the section that is shown."""
        text = self.new.toPlainText()
        if text.strip():
            NotesView.draft = ""
            self.vm.add_note(MINE, text, section=self.places.for_new)

    # ---- all notes together ----
    def _export_button(self):
        """Return the button that saves notes as a document."""
        out = MenuButton(say("cite.export"))
        menu = QMenu(out)
        menu.addAction(say("cite.export_all"), lambda: self._export(ALL))
        if self.places.list:
            menu.addSeparator()
            for one, name in self.places.places:
                n = self.places.how_many("notes", one)
                line = menu.addAction(
                    f"{name} ({n})".replace("&", "&&"),
                    lambda s=one: self._export(s),
                )
                line.setEnabled(n > 0)
        out.setMenu(menu)
        return out

    def _export(self, section):
        """Save the notes for Word or LibreOffice.

        Arguments:
        section -- the section, or ALL
        """
        html = self.cites.document(("notes",), section)
        name = self.page.document_place(section, say("project.notes"))
        self.page.save_document(html, name)

    def _together(self):
        """Return the line to move several notes at once."""
        ticked = self.places.ticked
        self.move = section_menu(
            self,
            self.places,
            say("section.move"),
            lambda s: self.places.move(list(ticked), s),
        )
        self.number = label("", "soft")
        self._count()
        tick = button(say("section.tick_all"), self.places.tick_all)
        return Flow(tick, self.move, self.number)

    def _count(self):
        """Show how many notes are ticked."""
        n = len(self.places.ticked)
        self.move.setEnabled(n > 0)
        self.number.setText(count("section.ticked", n) if n else "")

    def _tick(self, note, on):
        """Tick a note.

        Arguments:
        note -- the note
        on -- True to tick it
        """
        self.places.tick(note["id"], on)
        self._count()

    # ---- one note ----
    def _card(self, n):
        """Return the card of one note.

        Arguments:
        n -- the note
        """
        kind = badge(say(f"project.kind.{n['kind']}"), _TONES[n["kind"]])
        cited, reference = self.cited.get(n["id"], ("", ""))
        text = escape(n["text"]).replace("\n", "<br>")
        if n["kind"] == PAPER:
            text = f"\u201c{text}\u201d"
        head = Flow(kind)
        if self.places.list:
            tick = QCheckBox(say("section.tick"))
            tick.setChecked(n["id"] in self.places.ticked)
            tick.toggled.connect(lambda on: self._tick(n, on))
            head = Flow(tick, kind)
        card = Card(head, rich_label(f"{text} {cited}"))
        if reference:
            card.box.addWidget(rich_label(f"<small>{reference}</small>"))
        elif n["kind"] != MINE:
            card.box.addWidget(label(say("cite.lost"), "warn"))
        if self.cites.is_unsure(n):
            card.box.addWidget(label(say("cite.unsure", n=n["page"]), "warn"))
        others = self.cites.second_hand(n)
        if others:
            words = say("cite.second_hand", names="; ".join(others))
            card.box.addWidget(label(words, "soft"))
        card.box.addLayout(self._tools(n, text, cited))
        return card

    def _tools(self, n, text, cited):
        """Return the buttons below a note.

        Arguments:
        n -- the note
        text -- its text as HTML
        cited -- its citation as HTML, or an empty text
        """
        out = Flow()
        paper = self.vm.papers.get(n.get("key"), (None, None))[0]
        if cited:
            copy = button(
                say("cite.copy"), lambda: self._copy(f"{text} {cited}")
            )
            out.addWidget(copy)
        if paper:
            show = self.page.show_button(paper, n["text"], n["page"])
            out.addWidget(show)
        if n.get("page") and cited:
            out.addWidget(button(say("cite.page"), lambda: self._page(n)))
        # What a paper says must stay as the paper says it.
        if n["kind"] == MINE:
            change = button(say("project.change"), lambda: self._change(n))
            out.addWidget(change)
        if self.places.list:
            now = self.places.of(n)
            out.addWidget(
                section_menu(
                    self,
                    self.places,
                    say("section.now", name=self.places.name(now)),
                    lambda s: self.places.move([n["id"]], s),
                    [now],
                )
            )
        away = button(
            say("project.remove"), lambda: self.vm.change_note(n["id"], "")
        )
        out.addWidget(away)
        return out

    def _copy(self, html):
        """Copy a note with its citation. Word and Writer keep the italics.

        Arguments:
        html -- the note
        """
        document = QTextDocument()
        document.setHtml(html)
        both = QMimeData()
        both.setHtml(html)
        both.setText(document.toPlainText().strip())
        QGuiApplication.clipboard().setMimeData(both)
        self.page.nav.tell(say("summary.copied"))

    def _page(self, n):
        """Let the person type the page number that is printed.

        Arguments:
        n -- the note
        """
        number, ok = QInputDialog.getText(
            self,
            say("cite.page"),
            say("cite.page_ask", n=n["page"]),
            text=self.cites.page_of(n),
        )
        if ok:
            self.cites.set_page(n["id"], number)

    def _change(self, n):
        """Let the person change a note of their own.

        Arguments:
        n -- the note
        """
        text, ok = QInputDialog.getMultiLineText(
            self, say("project.change"), say("project.note"), n["text"]
        )
        if ok and text.strip():
            self.vm.change_note(n["id"], text)
