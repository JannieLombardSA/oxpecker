"""VIEW: steps 1 to 4: the question, the rules, known papers, the search."""

from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
)

from ...model.words import raw, say
from ...viewmodel import paper_vm
from ..widgets import Card, Flow, Note, button, clear, label, row
from .steps_common import Step, ask_why
from .string_form import StringForm

# The questions of step 1: name in the review, name in the language file
_QUESTIONS = (
    ("who", "who"),
    ("what", "happens"),
    ("versus", "versus"),
    ("measure", "measure"),
)


class QuestionStep(Step):
    """Four short questions that become one clear question."""

    def build(self):
        """Put the parts of the step on the page."""
        self.fields = {}
        for name, words in _QUESTIONS:
            box = QLineEdit(self.vm.data["question"][name])
            box.setPlaceholderText(say(f"guided.question.{words}_hint"))
            box.setEnabled(not self.vm.fixed)
            box.textEdited.connect(self._typed)
            self.fields[name] = box
            title = label(say(f"guided.question.{words}"), "strong")
            self.box.addWidget(title)
            self.box.addWidget(box)
        self.result = label("", "heading")
        self.card = Card(
            label(say("guided.question.yours"), "soft"),
            self.result,
            role="good",
        )
        self.box.addWidget(self.card)
        self._show()

    def _typed(self, *_):
        """Save what was typed and show the question."""
        answers = {k: v.text() for k, v in self.fields.items()}
        self.vm.save(question=answers)
        self._show()
        self.vm.changed.emit()

    def _show(self):
        """Show the question as it is now."""
        text = self.vm.question
        self.card.setVisible(bool(text))
        self.result.setText(text)


class RulesStep(Step):
    """Which papers to use, fixed before any paper is seen."""

    def build(self):
        """Put the parts of the step on the page."""
        d = self.vm.data
        self.include = Note(d["include"], say("guided.rules.include_hint"), 4)
        self.reasons = Note(d["reasons"], "", 5)
        self.year = QSpinBox()
        self.year.setRange(1800, 2100)
        self.year.setValue(d["year"])
        self.box.addWidget(label(say("guided.rules.include"), "strong"))
        self.box.addWidget(self.include)
        self.box.addWidget(label(say("guided.rules.reasons"), "strong"))
        self.box.addWidget(label(say("guided.rules.reasons_help"), "soft"))
        self.box.addWidget(self.reasons)
        self.box.addLayout(
            row(label(say("guided.rules.year"), "strong"), self.year, None)
        )
        self.databases = QLineEdit(d["databases"])
        self.databases.setPlaceholderText(say("guided.rules.databases_hint"))
        self.combine = Note(d["combine"], say("guided.rules.combine_hint"), 2)
        self.box.addWidget(label(say("guided.rules.databases"), "strong"))
        self.box.addWidget(self.databases)
        self.box.addWidget(label(say("guided.rules.combine"), "strong"))
        self.box.addWidget(self.combine)
        self.foot = QVBoxLayout()
        self.box.addLayout(self.foot)
        self.include.textChanged.connect(self._typed)
        self.reasons.textChanged.connect(self._typed)
        self.year.valueChanged.connect(self._typed)
        self.databases.textChanged.connect(self._typed)
        self.combine.textChanged.connect(self._typed)
        self.follow(self._draw)

    def _typed(self, *_):
        """Save what was typed."""
        self.vm.save(
            include=self.include.toPlainText(),
            reasons=self.reasons.toPlainText(),
            year=self.year.value(),
            databases=self.databases.text().strip(),
            combine=self.combine.toPlainText().strip(),
        )

    def _draw(self):
        """Show whether the plan is fixed."""
        clear(self.foot)
        fixed, plan = self.vm.fixed, self.vm.data["plan"]
        for field in (
            self.include,
            self.reasons,
            self.year,
            self.databases,
            self.combine,
        ):
            field.setEnabled(not fixed)
        if fixed:
            text = say("guided.rules.locked", **plan)
            change = button(say("guided.rules.change"), self._change)
            self.foot.addWidget(
                Card(label(text, "strong"), row(change, None), role="good")
            )
        else:
            lock = button(say("guided.rules.lock"), self._fix, "main", "lock")
            self.foot.addLayout(row(lock, None))

    def _fix(self):
        """Fix the plan."""
        if not self.vm.fix_plan():
            QMessageBox.information(
                self, say("app.name"), say("guided.rules.need")
            )

    def _change(self):
        """Open the plan again, with a reason."""
        why = ask_why(self, say("guided.rules.change_ask"))
        if why:
            self.vm.open_plan(why)


class KnownStep(Step):
    """Papers that the search should find."""

    def build(self):
        """Put the parts of the step on the page."""
        self.entry = QLineEdit(placeholderText=say("guided.known.hint"))
        self.how = QComboBox()
        self.how.addItems(raw("guided.known.how_choices"))
        add = button(say("guided.known.add"), self._look_up, "main", "add")
        self.entry.returnPressed.connect(self._look_up)
        self.box.addWidget(self.entry)
        self.box.addWidget(label(say("guided.known.how"), "strong"))
        self.box.addLayout(row(self.how, add, None))
        self.list = QVBoxLayout()
        self.box.addLayout(self.list)
        self.box.addLayout(
            row(button(say("guided.known.skip"), self._skip, "link"), None)
        )
        self.vm.known_found.connect(self._choose)
        self.follow(self._draw)

    def _draw(self):
        """Show the papers that were added."""
        clear(self.list)
        d = self.vm.data
        if d["known_skip"]:
            text = say("guided.known.skipped", why=d["known_skip"])
            self.list.addWidget(Card(label(text), role="warn"))
        elif not d["known"]:
            self.list.addWidget(label(say("guided.known.none"), "soft"))
        for i, k in enumerate(d["known"]):
            drop = button(
                say("guided.known.remove"),
                lambda i=i: self.vm.drop_known(i),
                "link",
            )
            self.list.addWidget(
                Card(
                    label(k["title"], "strong"),
                    row(label(k["how"], "soft"), None, drop),
                )
            )

    def _look_up(self):
        """Look for the paper that was typed."""
        text = self.entry.text().strip()
        if text:
            self.vm.look_up(text)

    def _choose(self, papers):
        """Add the paper that is meant.

        Arguments:
        papers -- the papers with a title like the one that was typed
        """
        how, typed = self.how.currentText(), self.entry.text().strip()
        lines = paper_vm.choices(papers)
        # Its own words can be used if no database knows the paper.
        lines.append(typed)
        line, ok = QInputDialog.getItem(
            self, say("home.which"), say("home.which"), lines, 0, False
        )
        if not ok:
            return
        i = lines.index(line)
        if i < len(papers):
            self.vm.add_known(papers[i]["title"], papers[i]["doi"], how)
        else:
            self.vm.add_known(typed, "", how)
        self.entry.clear()

    def _skip(self):
        """Go on without known papers, with a reason."""
        why = ask_why(self, say("guided.known.skip_ask"))
        if why:
            self.vm.skip("known_skip", why)


class SearchStep(Step):
    """Try words until the search finds what it should, then use it."""

    def build(self):
        """Put the parts of the step on the page."""
        must, side = self.vm.words()
        self.must, self.side = QLineEdit(must), QLineEdit(side)
        for name, box in (("must", self.must), ("side", self.side)):
            self.box.addWidget(label(say(f"find.{name}"), "strong"))
            self.box.addWidget(box)
            self.box.addWidget(label(say(f"find.{name}_help"), "soft"))
            box.returnPressed.connect(self._try)
            box.textChanged.connect(self._typed)
        self.go = button(
            say("guided.search.button"), self._try, "main", "find"
        )
        string = button(say("string.button"), self._string, "", "file")
        self.box.addLayout(Flow(self.go, string))
        self.result = QVBoxLayout()
        self.box.addLayout(self.result)
        self.box.addWidget(label(say("guided.search.import_help"), "soft"))
        bring = button(say("guided.search.import"), self._import, "", "file")
        self.box.addLayout(row(bring, None))
        self.message = label("", "good")
        self.box.addWidget(self.message)
        self.app.jobs.busy.connect(self._busy)
        self.follow(self._draw)

    def _busy(self, lane, on):
        """Block the button while a search runs.

        Arguments:
        lane -- which lane started or stopped
        on -- True if it started
        """
        if lane == "search":
            self.go.setEnabled(not on)

    def _typed(self, *_):
        """Keep the words, also if they are never tried."""
        self.vm.save(draft=[self.must.text(), self.side.text()])

    def _string(self):
        """Bring in a search string, or take this search elsewhere."""
        form = StringForm(self, self.must.text(), self.side.text())
        if form.exec() == form.DialogCode.Accepted:
            self.must.setText(form.words[0])
            self.side.setText(form.words[1])
            if form.vm.notes:
                QMessageBox.information(
                    self, say("string.title"), "\n\n".join(form.vm.notes)
                )

    def _try(self):
        """Try the words."""
        self.message.clear()
        if not self.vm.try_search(self.must.text(), self.side.text()):
            QMessageBox.information(
                self, say("app.name"), say("find.need_words")
            )

    def _draw(self):
        """Show the searches that were tried, and the one that is used."""
        clear(self.result)
        d = self.vm.data
        if d["search"]:
            text = say(
                "guided.search.used",
                **{k: d["search"][k] for k in ("when", "n")},
            )
            self.result.addWidget(Card(label(text, "strong"), role="good"))
        if not d["tries"]:
            return
        if self.vm.tried or not d["search"]:
            self.result.addWidget(self._latest(d["tries"][-1]))
        lines = [label(self.vm.in_words(t), "soft") for t in d["tries"][-6:]]
        self.result.addWidget(label(say("guided.search.tries"), "strong"))
        for line in reversed(lines):
            self.result.addWidget(line)

    def _latest(self, one):
        """Return the card about the last search.

        Arguments:
        one -- the search

        Returns:
        A Card with what was found and what to do next.
        """
        advice, good, usable = self.vm.latest()
        card = Card(
            label(self.vm.in_words(one), "heading"),
            role="good" if good else "warn",
        )
        if advice:
            card.box.addWidget(label(advice))
        if usable:
            use = button(
                say("guided.search.use"), self.vm.use_search, "main", "done"
            )
            card.box.addLayout(Flow(use))
        return card

    def _import(self):
        """Add papers exported from another database."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            say("guided.search.import"),
            "",
            say("guided.search.import_file"),
        )
        if not path:
            return
        name, ok = QInputDialog.getText(
            self, say("app.name"), say("guided.search.import_name")
        )
        if ok and name.strip():
            text, well = self.vm.bring_in(path, name.strip())
            if well:
                self.message.setText(text)
            else:
                QMessageBox.warning(self, say("app.name"), text)
