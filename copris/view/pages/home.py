"""VIEW: the first page, with the things a person may want to do."""

from pathlib import Path

from PyQt6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QInputDialog,
    QLayout,
    QLineEdit,
    QMessageBox,
)

from ...model.words import say
from ...viewmodel import paper_vm
from ...viewmodel.course_vm import CourseViewModel
from .. import privacy
from ..hands import person_only
from ..place import Place
from ..widgets import Card, Flow, Page, button, clear, label, row

_QUESTION = ("title", "text", "yes", "no")
DOCUMENTS = "*.docx *.odt *.pdf *.bib *.ris *.txt"


class HomePage(Place, Page):
    """Four cards. Each one says what it is for in one sentence."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.app, self.nav = app, nav
        self.course = CourseViewModel(app)
        self.box.addWidget(label(say("home.hello"), "title"))
        self.asked = Card()  # a question that waits for an answer
        person_only(self.asked)  # no assistant can give a person's consent
        self.box.addWidget(self.asked)
        self.reading = Card(role="good")
        self.box.addWidget(self.reading)
        self.review = Card(role="good")
        self.box.addWidget(self.review)
        self.entry = QLineEdit(placeholderText=say("home.check_hint"))
        self.entry.returnPressed.connect(self._check)
        self.entry.setAccessibleName(say("home.check_hint"))
        self.learn_button = button(
            "", lambda: nav.go("learn"), "main", "learn"
        )
        self.cards = [
            self._card("find", self._to_find()),
            self._card("check", *self._to_check()),
            self._card("guided", self._to_guided()),
            self._card("learn", self.learn_button),
        ]
        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        self.box.addLayout(self.grid)
        self.box.addStretch(1)
        app.choices.connect(self._choose)
        app.pdf_in_doubt.connect(self._which)
        self._lay_out()

    @staticmethod
    def _card(name, *items):
        """Make one of the cards.

        Arguments:
        name -- its entry in the language file
        items -- what is below the text

        Returns:
        A Card.
        """
        out = Card(
            label(say(f"home.{name}_title"), "heading"),
            label(say(f"home.{name}_text"), "soft"),
        )
        out.box.addStretch(1)
        for i in items:
            is_layout = isinstance(i, QLayout)
            out.box.addLayout(i if is_layout else row(i, None))
        return out

    def _to_find(self):
        """Return the button to the search page."""
        text = say("home.find_button")
        return button(text, lambda: self.nav.go("find"), "main", "find")

    def _to_guided(self):
        """Return the button to the guided review."""
        text = say("home.guided_button")
        return button(text, lambda: self.nav.go("guided"), "main", "guided")

    def _to_check(self):
        """Return the parts of the card that checks a paper."""
        go = button(say("home.check_button"), self._check, "main", "done")
        pdf = button(say("home.check_pdf"), self._pdf, "", "file")
        many = button(say("home.check_list"), self._list, "link")
        return row(self.entry, go), Flow(pdf, many), privacy.told("check")

    def _lay_out(self):
        """Put the cards in two columns, or one in a narrow window."""
        columns = 2 if self.width() > 760 else 1
        if getattr(self, "columns", 0) == columns:
            return
        self.columns = columns
        for i, card in enumerate(self.cards):
            self.grid.addWidget(card, i // columns, i % columns)
        self.grid.setColumnStretch(1, columns - 1)
        self.grid.setColumnStretch(0, 1)

    def resizeEvent(self, event):
        """Fit the cards to the window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        self._lay_out()

    def refresh(self):
        """Bring the page up to date before it is shown."""
        self._ask()
        begun = self.course.is_begun
        key = "home.learn_go_on" if begun else "home.learn_button"
        self.learn_button.setText(say(key))
        clear(self.reading.box)
        p = self.app.last_read()
        self.reading.setVisible(bool(p))
        if p:
            text = label(p["title"], "strong")
            go = button(
                say("card.read"), lambda: self.nav.read(p), "main", "read"
            )
            self.reading.box.addWidget(label(say("home.reading"), "soft"))
            self.reading.box.addWidget(text)
            self.reading.box.addWidget(label(paper_vm.authors(p), "names"))
            self.reading.box.addLayout(row(go, None))

        self._show_review()

    def _ask(self):
        """Ask what the app may not decide itself, one thing at a time."""
        clear(self.asked.box)
        updates, icon = self.app.updates, self.app.old_icon
        self.asked.setVisible(updates.must_ask or bool(icon))
        if updates.must_ask:
            self._question("privacy.ask", updates.may_look)
        elif icon:
            self._question("icon", self.app.answer_icon)

    def _question(self, name, answer):
        """Put a question on the page. Nothing happens without an answer.

        Arguments:
        name -- how its entries in the language file start
        answer -- called with True or False
        """
        between = "_" if name == "privacy.ask" else "."

        def take(is_yes):
            """Take the answer, and ask the next thing if there is one.

            Arguments:
            is_yes -- what the person said
            """
            answer(is_yes)
            self._ask()

        words = {n: say(f"{name}{between}{n}") for n in _QUESTION}
        box = self.asked.box
        box.addWidget(label(words["title"], "heading"))
        box.addWidget(label(words["text"]))
        box.addLayout(
            Flow(
                button(words["yes"], lambda: take(True)),
                button(words["no"], lambda: take(False)),
            )
        )

    def _show_review(self):
        """Offer to go on with the guided review that was open last."""
        clear(self.review.box)
        found = self.nav.guided.busy_with()
        self.review.setVisible(bool(found))
        if not found:
            return
        number, name, step = found
        go = button(
            say("home.review_go"),
            lambda: self.nav.open_review(number),
            "main",
            "guided",
        )
        at = say(f"guided.{step}.name")
        self.review.box.addWidget(label(say("home.review"), "soft"))
        self.review.box.addWidget(label(name, "strong"))
        self.review.box.addWidget(label(at))
        self.review.box.addLayout(row(go, None))

    # ---- checking a paper ----
    def _check(self):
        """Look up what was typed."""
        self.app.checks.check_text(self.entry.text())

    def _pdf(self):
        """Check a paper from its PDF."""
        path, _ = QFileDialog.getOpenFileName(
            self, say("card.attach_title"), "", say("card.pdf_files")
        )
        if path:
            self.app.checks.check_pdf(path)

    def _list(self):
        """Check every reference in a document."""
        path, _ = QFileDialog.getOpenFileName(
            self, say("home.list_title"), "", f"({DOCUMENTS})"
        )
        problem = self.app.checks.check_list(path) if path else ""
        if problem:
            QMessageBox.information(self, say("app.name"), problem)
        elif path:
            self.nav.show_list(Path(path).name)

    def _which(self, path, papers):
        """Ask which paper a PDF is, because its record is not certain.

        Arguments:
        path -- the PDF
        papers -- the papers that it could be
        """
        lines = paper_vm.choices(papers)
        none = say("home.none_of_these")
        line, ok = QInputDialog.getItem(
            self,
            say("home.which_pdf"),
            say("home.which_pdf_text"),
            [*lines, none],
            0,
            False,
        )
        if ok:
            paper = None if line == none else papers[lines.index(line)]
            self.app.checks.pdf_is(path, paper)

    def _choose(self, papers):
        """Ask which paper is meant.

        Arguments:
        papers -- the papers with a title like the one that was typed
        """
        if not papers:
            QMessageBox.information(self, say("app.name"), say("home.nothing"))
            return
        lines = paper_vm.choices(papers)
        line, ok = QInputDialog.getItem(
            self, say("home.which"), say("home.which"), lines, 0, False
        )
        if ok:
            self.nav.open_paper(papers[lines.index(line)])
