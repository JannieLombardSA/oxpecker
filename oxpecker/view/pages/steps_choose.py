"""VIEW: steps 5 to 7: the first sort, the second look, and reading."""

from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QInputDialog, QVBoxLayout

from ...model import guided
from ...model.words import say
from ..paper_card import action_buttons
from ..widgets import (
    SHOW,
    Card,
    Flow,
    Fold,
    Meter,
    button,
    clear,
    label,
    more_button,
    row,
)
from .steps_common import Step, ask_why, paper_head, warn_about

CHOICES = (
    (guided.KEEP, "K", "done"),
    (guided.UNSURE, "N", "help"),
    (guided.OUT, "L", "out"),
)


class SortCard(Card):
    """One paper with three large buttons."""

    def __init__(self, record, choose):
        """Make the card.

        Arguments:
        record -- the paper to decide about
        choose -- called with guided.KEEP, OUT or UNSURE
        """
        paper = record["paper"]
        text = paper["abstract"] or say("paper.no_abstract")
        buttons = []
        for name, _, sign in CHOICES:
            words = say(f"guided.sort.{name}")
            role = "main" if name == guided.KEEP else ""
            buttons.append(button(words, lambda n=name: choose(n), role, sign))
        # The match is not shown here: a high number would pull the person
        # towards keeping the paper.
        super().__init__(*paper_head(paper), label(text), Flow(*buttons))


class SortStep(Step):
    """The first sort, one paper at a time."""

    def build(self):
        """Put the parts of the step on the page."""
        rules = say("guided.sort.rules")
        self.box.addWidget(Fold(rules, rules, label(self.vm.data["include"])))
        self.top = QVBoxLayout()
        self.box.addLayout(self.top)
        self.box.addWidget(label(say("guided.sort.keys"), "soft"))
        self.now = None
        for name, key, _ in CHOICES:
            QShortcut(
                QKeySequence(key),
                self,
                activated=lambda n=name: self._choose(n),
            )
        QShortcut(QKeySequence("Z"), self, activated=self.vm.undo)
        self.follow(self._draw)

    def _choose(self, choice):
        """Save the decision about the paper that is shown.

        Arguments:
        choice -- guided.KEEP, OUT or UNSURE
        """
        if self.now:
            self.vm.sort(self.now["key"], choice)

    def _draw(self):
        """Show the next paper, or the result."""
        clear(self.top)
        records = self.vm.records
        done = sum(bool(r["first"]) for r in records)
        self.now = self.vm.next_unsorted()
        undo = button(say("guided.sort.undo"), self.vm.undo, "link", "back")
        undo.setEnabled(bool(self.vm.undo_keys))
        text = say("guided.sort.progress", n=done, of=len(records))
        self.top.addLayout(
            row(Meter(done, len(records), 240), label(text), None, undo)
        )
        if self.now:
            self.top.addWidget(SortCard(self.now, self._choose))
            return
        numbers = {
            k: sum(r["first"] == v for r in records)
            for k, v in (
                ("keep", guided.KEEP),
                ("unsure", guided.UNSURE),
                ("out", guided.OUT),
            )
        }
        self.top.addWidget(
            Card(
                label(say("guided.sort.done_title"), "heading"),
                label(say("guided.sort.done_text", **numbers)),
                role="good",
            )
        )


class DoubleStep(Step):
    """Sort a part again without seeing the first decision."""

    def build(self):
        """Put the parts of the step on the page."""
        self.top = QVBoxLayout()
        self.box.addLayout(self.top)
        self.follow(self._draw)

    def _draw(self):
        """Show the start, the next paper, or the result."""
        clear(self.top)
        d = self.vm.data
        if d["double_skip"]:
            text = say("guided.double.skipped", why=d["double_skip"])
            self.top.addWidget(Card(label(text), role="warn"))
        if not d["sample"]:
            self._ask_who()
            return
        record = self.vm.next_unchecked()
        if record:
            checked = sum(bool(r["check"]) for r in self.vm.records)
            of = len(d["sample"])
            text = say("guided.sort.progress", n=checked, of=of)
            self.top.addLayout(row(Meter(checked, of, 240), label(text), None))
            key = record["key"]
            self.top.addWidget(
                SortCard(record, lambda c: self.vm.second_look(key, c))
            )
        else:
            self._result()

    def _ask_who(self):
        """Ask who does the second look."""
        n = len(guided.sample_keys(self.vm.records, 0))
        self.top.addWidget(label(say("guided.double.who"), "strong"))
        buttons = [
            button(
                say(f"guided.double.{who}"),
                lambda w=who: self.vm.start_second_look(w),
                "main" if who == "other" else "",
            )
            for who in ("other", "self")
        ]
        self.top.addLayout(Flow(*buttons))
        self.top.addWidget(label(say("guided.double.start", n=n), "soft"))
        skip = button(say("guided.double.skip"), self._skip, "link")
        self.top.addLayout(row(skip, None))

    def _skip(self):
        """Go on without a second look, with a reason."""
        why = ask_why(self, say("guided.double.skip_ask"))
        if why:
            self.vm.skip("double_skip", why)

    def _result(self):
        """Show how well the two looks agree, and settle the rest."""
        records = self.vm.records
        n, percent, kappa = guided.second_result(self.vm.data, records)
        card = Card(
            label(
                say("guided.double.result", percent=percent, n=n), "heading"
            ),
            role="good",
        )
        if kappa is None:
            card.box.addWidget(label(say("guided.double.no_kappa")))
        else:
            text = say("guided.double.kappa", kappa=f"{kappa:.2f}")
            card.box.addWidget(label(text))
        self.top.addWidget(card)
        differ = guided.unsettled(self.vm.data, records)
        key = "guided.double.differ" if differ else "guided.double.agree"
        if differ or not self.vm.data.get("settled"):
            self.top.addWidget(label(say(key), "strong"))
        for r in differ:
            self.top.addWidget(
                SortCard(r, lambda c, k=r["key"]: self.vm.settle(k, c))
            )


class ReadStep(Step):
    """Get, read and decide about every paper that was kept."""

    def build(self):
        """Put the parts of the step on the page."""
        rules = say("guided.sort.rules")
        self.box.addWidget(Fold(rules, rules, label(self.vm.data["include"])))
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.shown = SHOW
        self.box.addLayout(self.list)
        self.app.paper_changed.connect(lambda _key: self._draw())
        self.follow(self._draw)

    def _draw(self):
        """Show the papers, the undecided ones first."""
        clear(self.list)
        kept = guided.kept(self.vm.records)
        done = sum(bool(r["final"]) for r in kept)
        text = say("guided.sort.progress", n=done, of=len(kept))
        self.list.addLayout(
            row(Meter(done, len(kept), 240), label(text), None)
        )
        kept.sort(key=lambda r: bool(r["final"]))
        for r in kept[: self.shown]:
            self.list.addWidget(self._card(r))
        left = len(kept) - self.shown
        if left > 0:
            self.list.addLayout(row(more_button(left, self._more), None))

    def _more(self):
        """Show more papers."""
        self.shown += SHOW
        self._draw()

    def _card(self, record):
        """Return the card of one paper.

        Arguments:
        record -- one record of the review
        """
        paper, key = record["paper"], record["key"]
        card = Card(*paper_head(paper, 3))
        warn_about(card, paper, self.app.state(paper))
        if record["final"]:
            text = say(
                f"guided.read.decided_{record['final']}",
                why=record["final_reason"],
            )
            change = button(
                say("guided.read.change"),
                lambda: self.vm.finish(key, ""),
                "link",
            )
            card.box.addLayout(row(label(text, "strong"), None, change))
            return card
        state = self.app.state(paper)
        topic = self.vm.data["name"]
        # The library button is not needed here: this is about the review.
        first = action_buttons(self, self.app, self.nav, paper, state, topic)[
            :-1
        ]
        card.box.addLayout(Flow(*first))
        if state.message and not state.pdf:
            card.box.addWidget(label(state.message, "warn"))
        card.box.addLayout(
            Flow(
                button(
                    say("guided.read.in"),
                    lambda: self.vm.finish(key, guided.INCLUDE),
                    "",
                    "done",
                ),
                button(
                    say("guided.read.out"),
                    lambda: self._leave_out(key),
                    "",
                    "out",
                ),
                button(
                    say("guided.read.no_copy"),
                    lambda: self.vm.finish(key, guided.NO_COPY),
                    "link",
                ),
            )
        )
        return card

    def _leave_out(self, key):
        """Leave a paper out, with one of the reasons of the plan.

        Arguments:
        key -- the paper's key
        """
        reasons = guided.reasons(self.vm.data)
        why, ok = QInputDialog.getItem(
            self,
            say("guided.read.reason"),
            say("guided.read.reason"),
            reasons,
            0,
            False,
        )
        if ok:
            self.vm.finish(key, guided.OUT, why)
