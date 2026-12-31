"""VIEW: steps 5 to 7: the first sort, the second look, and reading."""

from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QInputDialog, QVBoxLayout

from ...model.words import say
from ...viewmodel.guided_vm import INCLUDE, KEEP, NO_COPY, OUT, UNSURE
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
    replace,
    row,
)
from .steps_common import Step, ask_why, paper_head, warn_about

CHOICES = (
    (KEEP, "K", "done"),
    (UNSURE, "N", "help"),
    (OUT, "L", "out"),
)


class SortCard(Card):
    """One paper with three large buttons."""

    def __init__(self, record, choose):
        """Make the card.

        Arguments:
        record -- the paper to decide about
        choose -- called with KEEP, OUT or UNSURE
        """
        paper = record["paper"]
        text = paper["abstract"] or say("paper.no_abstract")
        buttons = []
        for name, _, sign in CHOICES:
            words = say(f"guided.sort.{name}")
            role = "main" if name == KEEP else ""
            buttons.append(button(words, lambda n=name: choose(n), role, sign))
        # The match is not shown here: a high number would pull the person
        # towards keeping the paper.
        # The buttons stand above the text: there they are at the same place
        # for every paper, however long its summary is.
        super().__init__(Flow(*buttons), *paper_head(paper), label(text))


class SortStep(Step):
    """The first sort, one paper at a time."""

    def build(self):
        """Put the parts of the step on the page."""
        rules = say("guided.sort.rules")
        self.box.addWidget(Fold(rules, rules, label(self.vm.data["include"])))
        self.box.addWidget(label(say("guided.sort.keys"), "soft"))
        self.top = QVBoxLayout()
        self.box.addLayout(self.top)
        self.now = self.shown = None
        for name, key, _ in CHOICES:
            QShortcut(
                QKeySequence(key),
                self,
                activated=lambda n=name: self._choose(n),
            )
        QShortcut(QKeySequence("Z"), self, activated=self.vm.undo)
        self.follow(self._draw)

    def anchor(self):
        """Return the bar above the paper: every paper starts at its top."""
        return self.shown, False

    def can(self):
        """Return Undo, for the toolbar, if there is a choice to undo."""
        return {"undo": self.vm.undo} if self.vm.undo_keys else {}

    def _choose(self, choice):
        """Save the decision about the paper that is shown.

        Arguments:
        choice -- KEEP, OUT or UNSURE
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
        self.shown = Meter(done, len(records), 240)
        self.top.addLayout(row(self.shown, label(text), None, undo))
        if self.now:
            self.top.addWidget(SortCard(self.now, self._choose))
            return
        numbers = self.vm.sorted_so_far()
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
        self.shown = None
        self.top = QVBoxLayout()
        self.box.addLayout(self.top)
        self.follow(self._draw)

    def anchor(self):
        """Return the bar above the paper: every paper starts at its top."""
        return self.shown, False

    def _draw(self):
        """Show the start, the next paper, or the result."""
        clear(self.top)
        self.shown, d = None, self.vm.data
        if d["double_skip"]:
            text = say("guided.double.skipped", why=d["double_skip"])
            self.top.addWidget(Card(label(text), role="warn"))
        if not d["sample"]:
            self._ask_who()
            return
        record = self.vm.next_unchecked()
        if record:
            checked = self.vm.checked()
            of = len(d["sample"])
            text = say("guided.sort.progress", n=checked, of=of)
            self.shown = Meter(checked, of, 240)
            self.top.addLayout(row(self.shown, label(text), None))
            key = record["key"]
            self.top.addWidget(
                SortCard(record, lambda c: self.vm.second_look(key, c))
            )
        else:
            self._result()

    def _ask_who(self):
        """Ask who does the second look."""
        n = self.vm.sample_size()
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
        n, percent, kappa = self.vm.agreement()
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
        differ = self.vm.unsettled()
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
        # The order stays the same while the person works, so that the next
        # paper comes up right below the one that was decided.
        self.order = [r["key"] for r in self.vm.kept()]
        self.cards = {}  # key -> (what it shows, the card)
        self.last = ""  # the paper that was just decided
        self.meter, self.count = Meter(0, 1, 240), label("")
        self.more = row()
        self.box.addLayout(row(self.meter, self.count, None))
        self.box.addLayout(self.list)
        self.box.addLayout(self.more)
        self.app.paper_changed.connect(self._news)
        self.follow(self._draw)

    def anchor(self):
        """Return the paper that was just decided, or None.

        It goes to the top, so the next one always stands right below it.
        """
        card, self.last = self.cards.get(self.last), ""
        return (card[1], True) if card else None

    def _news(self, key):
        """Draw a paper again, for example after a download.

        Arguments:
        key -- the paper's key
        """
        if key in self.cards:
            self._draw()

    def _draw(self):
        """Show the papers. Only a card that changed is made again."""
        kept = {r["key"]: r for r in self.vm.kept()}
        done = sum(bool(r["final"]) for r in kept.values())
        self.meter.setRange(0, max(1, len(kept)))
        self.meter.setValue(done)
        self.count.setText(say("guided.sort.progress", n=done, of=len(kept)))
        for key in self.order[: self.shown]:
            r = kept[key]
            state = self.app.state(r["paper"])
            shows = (r["final"], r["final_reason"], repr(state))
            old, card = self.cards.get(key, (None, None))
            if shows == old:
                continue
            new = self._card(r)
            if card:
                replace(self.list, card, new)
            else:
                self.list.addWidget(new)
            self.cards[key] = (shows, new)
        clear(self.more)
        left = len(self.order) - self.shown
        if left > 0:
            self.more.addWidget(more_button(left, self._more))
            self.more.addStretch(1)

    def _more(self):
        """Show more papers."""
        self.shown += SHOW
        self._draw()

    def _finish(self, key, choice, why=""):
        """Decide about a paper.

        Arguments:
        key -- the paper's key
        choice -- INCLUDE, OUT, NO_COPY, or "" to decide again
        why -- the reason for leaving it out
        """
        self.last = key
        self.vm.finish(key, choice, why)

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
                lambda: self._finish(key, ""),
                "link",
            )
            card.box.addLayout(row(label(text, "strong"), None, change))
            return card
        state = self.app.state(paper)
        # The library button is not needed here: this is about the review.
        first = action_buttons(self, self.app, self.nav, paper, state)[:-1]
        card.box.addLayout(Flow(*first))
        if state.message and not state.pdf:
            card.box.addWidget(label(state.message, "warn"))
        card.box.addLayout(
            Flow(
                button(
                    say("guided.read.in"),
                    lambda: self._finish(key, INCLUDE),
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
                    lambda: self._finish(key, NO_COPY),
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
        reasons = self.vm.reasons()
        why, ok = QInputDialog.getItem(
            self,
            say("guided.read.reason"),
            say("guided.read.reason"),
            reasons,
            0,
            False,
        )
        if ok:
            self._finish(key, OUT, why)
