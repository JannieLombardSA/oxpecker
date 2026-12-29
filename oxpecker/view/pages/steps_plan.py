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

from ...model import guided
from ...model.checker import short_authors
from ...model.words import raw, say
from ..widgets import Card, Flow, Note, button, clear, label, row
from .steps_common import Step, ask_why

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
        text = guided.question_text(self.vm.data["question"])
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
        self.foot = QVBoxLayout()
        self.box.addLayout(self.foot)
        self.include.textChanged.connect(self._typed)
        self.reasons.textChanged.connect(self._typed)
        self.year.valueChanged.connect(self._typed)
        self.follow(self._draw)

    def _typed(self, *_):
        """Save what was typed."""
        self.vm.save(
            include=self.include.toPlainText(),
            reasons=self.reasons.toPlainText(),
            year=self.year.value(),
        )

    def _draw(self):
        """Show whether the plan is fixed."""
        clear(self.foot)
        fixed, plan = self.vm.fixed, self.vm.data["plan"]
        for field in (self.include, self.reasons, self.year):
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
        lines = [
            f"{i}. {p['title']} \u2013 {short_authors(p['authors'], 2)}, "
            f"{p['year']}"
            for i, p in enumerate(papers, 1)
        ]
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
        self.go = button(
            say("guided.search.button"), self._try, "main", "find"
        )
        self.box.addLayout(row(self.go, None))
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
        lines = [label(self._line(t), "soft") for t in d["tries"][-6:]]
        self.result.addWidget(label(say("guided.search.tries"), "strong"))
        for line in reversed(lines):
            self.result.addWidget(line)

    def _line(self, one):
        """Return one search in words.

        Arguments:
        one -- a search from the review
        """
        parts = {"when": one["when"], "n": one["n"], "got": one["known"]}
        of = one["known"] + len(one["lost"])
        key = "try_line" if of else "try_line_none"
        return say(f"guided.search.{key}", of=of, **parts)

    def _latest(self, one):
        """Return the card about the last search.

        Arguments:
        one -- the search

        Returns:
        A Card with what was found and what to do next.
        """
        good = False
        if one["too_many"]:
            limit = f"{guided.SEARCH_LIMIT:,}".replace(",", " ")
            advice = say("guided.search.too_many", n=limit)
        elif one["partly"]:
            advice = say("guided.search.partly")
        elif not one["n"]:
            advice = say("guided.search.nothing")
        elif one["lost"]:
            titles = "; ".join(one["lost"])
            advice = say("guided.search.lost", titles=titles)
        else:
            known = bool(one["known"])
            advice = say("guided.search.all_found") if known else ""
            good = True
        card = Card(
            label(self._line(one), "heading"),
            role="good" if good else "warn",
        )
        if advice:
            card.box.addWidget(label(advice))
        usable = one["n"] and not one["too_many"] and not one["partly"]
        if usable and self.vm.tried:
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
