"""VIEW: the guided review: the list of reviews, and the steps of one."""

from PyQt6.QtWidgets import (
    QFrame,
    QLineEdit,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...model.words import say
from ...viewmodel.guided_vm import KINDS, LAST, MAP
from .. import theme
from ..place import Place
from ..removing import delete
from ..widgets import (
    EDGES,
    FORM,
    Card,
    Chips,
    Flow,
    Fold,
    Meter,
    Page,
    button,
    clear,
    column,
    empty,
    label,
    row,
)
from .steps_chart import ChartStep, MapStep
from .steps_choose import DoubleStep, ReadStep, SortStep
from .steps_plan import KnownStep, QuestionStep, RulesStep, SearchStep
from .steps_use import JudgeStep, ReportStep, TogetherStep

ROOMY = 1150  # pixels; from here on the text fits beside the buttons
STEP_VIEWS = {
    "question": QuestionStep,
    "rules": RulesStep,
    "known": KnownStep,
    "search": SearchStep,
    "sort": SortStep,
    "double": DoubleStep,
    "read": ReadStep,
    "judge": JudgeStep,
    "chart": ChartStep,
    "together": TogetherStep,
    "report": ReportStep,
}


class GuidedPage(Place, QStackedWidget):
    """Shows the list of reviews, or the review that is open."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.vm = nav.guided
        self.start = StartPage(self.vm, nav, self.open)
        self.review = ReviewPage(self.vm, app, nav)
        self.addWidget(self.start)
        self.addWidget(self.review)

    def refresh(self):
        """Bring the page up to date before it is shown."""
        if self.currentWidget() is self.start:
            self.start.refresh()

    def show_list(self):
        """Go back to the list of reviews."""
        self.start.refresh()
        self.setCurrentWidget(self.start)

    def open(self, number):
        """Open a review at the step where the person stopped.

        Arguments:
        number -- its number
        """
        self.vm.open(number)
        self.review.go(self.vm.data["where"])
        self.setCurrentWidget(self.review)

    # ---- for the bars at the top ----
    @property
    def _is_open(self):
        """Return True if a review is shown, and not the list."""
        return self.currentWidget() is self.review and self.vm.id is not None

    def spot(self):
        """Return the review and the step that are open."""
        here = (self.vm.id, self.review.step) if self._is_open else None
        return here, here

    def go_to(self, load):
        """Open a review at a step, or the list.

        Arguments:
        load -- (number, step), or None for the list

        Returns:
        False if the review was deleted.
        """
        if not load:
            self.show_list()
            return True
        number, step = load
        if number not in {n for n, *_ in self.vm.reviews()}:
            return False
        if number != self.vm.id or not self._is_open:
            self.open(number)
        if step and step != self.review.step:
            self.review.go(step)
        return True

    def path(self):
        """Return the name of the review. The steps are at the left."""
        return [(self.vm.data["name"], None)] if self._is_open else []

    def can(self):
        """Return what can be done in the open review."""
        if not self._is_open:
            return {}
        out = {"delete": self._delete}
        out.update(getattr(self.review.view, "can", dict)())
        return out

    def _delete(self):
        """Delete the open review, if the person agrees."""
        if delete(self, self.vm.removal(self.vm.id)):
            self.show_list()

    def saved_state(self):
        """Return that everything is saved, once something is open."""
        return say("bar.state") if self._is_open else ""


class StartPage(Page):
    """The reviews, and a box to start a new one."""

    def __init__(self, vm, nav, open_one):
        """Make the page.

        Arguments:
        vm -- the GuidedViewModel
        nav -- the main window
        open_one -- opens a review by its number
        """
        super().__init__(FORM)
        self.vm, self.nav, self.open_one = vm, nav, open_one
        self.name = QLineEdit(placeholderText=say("guided.name_hint"))
        self.name.returnPressed.connect(self._create)
        create = button(say("guided.create"), self._create, "main", "add")
        self.kinds = Chips(
            [(k, say(f"guided.kind.{k}")) for k in KINDS], KINDS[0]
        )
        self.about = label("", "soft")
        self.kinds.changed.connect(self._explain)
        self._explain(KINDS[0])
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.box.addWidget(label(say("guided.title"), "title"))
        self.box.addWidget(label(say("guided.text")))
        self.box.addWidget(
            Card(
                label(say("guided.new"), "heading"),
                label(say("guided.kind.title"), "strong"),
                self.kinds,
                self.about,
                label(say("guided.name"), "strong"),
                row(self.name, create),
            )
        )
        self.box.addLayout(self.list)
        self.box.addStretch(1)

    def _explain(self, kind):
        """Say what a kind of review is for.

        Arguments:
        kind -- one of KINDS
        """
        self.about.setText(say(f"guided.kind.{kind}_text"))

    def _create(self):
        """Start a review with the name that was typed."""
        name = self.name.text().strip() or say("guided.title")
        self.name.clear()
        self.vm.create(name, self.kinds.value)
        self.open_one(self.vm.id)

    def refresh(self):
        """Draw the list."""
        clear(self.list)
        reviews = self.vm.reviews()
        if not reviews:
            go = button(
                say("guided.to_course"),
                lambda: self.nav.go("learn"),
                "",
                "learn",
            )
            title, text = say("guided.empty_title"), say("guided.empty_text")
            self.list.addWidget(empty(title, text, go))
            return
        self.list.addWidget(label(say("guided.yours"), "heading"))
        for number, changed, title, _ in reviews:
            i, of, name, kind = self.vm.place_of(number)
            step = say("guided.step_of", n=i, of=of)
            go = button(
                say("guided.go_on"),
                lambda n=number: self.open_one(n),
                "main",
                "next",
            )
            when = say("guided.changed", when=changed)
            self.list.addWidget(
                Card(
                    label(title, "heading"),
                    row(Meter(i, of, 160), label(f"{step}: {name}"), None),
                    label(f"{kind}. {when}", "soft"),
                    row(
                        go,
                        button(
                            say("guided.delete"),
                            lambda n=number: self._delete(n),
                            "link",
                        ),
                        None,
                    ),
                )
            )

    def _delete(self, number):
        """Delete a review, if the person agrees.

        Arguments:
        number -- its number
        """
        if delete(self, self.vm.removal(number)):
            self.refresh()


class ReviewPage(QWidget):
    """The steps at the left, the step itself at the right."""

    def __init__(self, vm, app, nav):
        """Make the page.

        Arguments:
        vm -- the GuidedViewModel
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.setObjectName("page")
        self.vm, self.app, self.nav = vm, app, nav
        self.step, self.view = "", None
        self.name = label("", "heading")
        self.buttons = {}
        self.kind = label("", "soft")
        self.change = button(say("guided.kind.change"), self._change, "link")
        self.side = QWidget()
        self.side.setFixedWidth(230)
        self.list = QVBoxLayout()
        self.list.setSpacing(4)
        self.side.setLayout(self._make_side())
        self.short = label("", "soft")
        self.page = Page(FORM - EDGES)
        self.head, self.body = QVBoxLayout(), QVBoxLayout()
        self.page.box.addWidget(self.short)
        self.page.box.addLayout(self.head)
        self.page.box.addLayout(self.body)
        self.page.box.addStretch(1)
        self.todo = label("", "soft", wide=True)
        self.back = button(
            say("guided.back"), lambda: self._move(-1), "", "back"
        )
        self.next = button(
            say("guided.next"), lambda: self._move(1), "main", "next"
        )
        foot = QFrame()
        foot.setProperty("role", "bar")
        # In a narrow window the text stands above the buttons.
        self.todo_low = label("", "soft", wide=True)
        buttons = row(self.back, self.todo, None, self.next)
        buttons.setStretch(1, 100)
        foot.setLayout(column(self.todo_low, buttons))
        foot.layout().setContentsMargins(24, 10, 24, 10)
        right = column(self.page, foot)
        right.setSpacing(0)
        whole = row(self.side, right)
        whole.setSpacing(0)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setStretch(1, 1)
        self.setLayout(whole)
        vm.changed.connect(self.update_steps)

    def _make_side(self):
        """Return the side with the name and the list of steps."""
        out = column(self.name, self.kind)
        out.addLayout(self.list)
        out.addStretch(1)
        out.addWidget(self.change)
        out.setSpacing(4)
        out.setContentsMargins(16, 18, 8, 16)
        return out

    def _list_steps(self):
        """Make the list of steps, in four groups, for this review."""
        self.kind.setText(say(f"guided.kind.{self.vm.data['kind']}"))
        if tuple(self.buttons) == self.vm.steps:
            return
        clear(self.list)
        self.buttons = {}
        for phase, steps in self.vm.phases.items():
            self.list.addWidget(label(say(f"guided.phase.{phase}"), "soft"))
            for step in steps:
                i = self.vm.steps.index(step) + 1
                text = f"{i}. {self.vm.words(step, 'name')}"
                one = button(text, lambda s=step: self.go(s), "step")
                one.setCheckable(True)
                self.buttons[step] = one
                self.list.addWidget(one)

    def _change(self):
        """Make this the other kind of review, if the person agrees."""
        kind = next(k for k in KINDS if k != self.vm.data["kind"])
        words = say(f"guided.kind.{kind}")
        text = say("guided.kind.change_ask", kind=words)
        yes = QMessageBox.StandardButton.Yes
        if QMessageBox.question(self, say("app.name"), text) == yes:
            self.step = ""  # it may not exist in the other kind
            self.vm.change_kind(kind)
            self.go("question")

    def resizeEvent(self, event):
        """Hide the list of steps in a narrow window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        wide = self.width() > 820
        self.side.setVisible(wide)
        self.short.setVisible(not wide)
        roomy = self.width() > ROOMY
        self.todo.setVisible(roomy)
        self.todo_low.setVisible(not roomy and bool(self.todo_low.text()))

    def go(self, step):
        """Show a step, if it may be opened already.

        Arguments:
        step -- one of STEPS
        """
        step = self.vm.nearest(step)
        self._list_steps()
        self.step = step
        self.vm.save(where=step)
        self.name.setText(self.vm.data["name"])
        clear(self.head)
        clear(self.body)
        words, steps = self.vm.words, self.vm.steps
        n, of = steps.index(step) + 1, len(steps)
        self.short.setText(say("guided.step_of", n=n, of=of))
        why = Fold(
            say("guided.why"), say("guided.why"), label(words(step, "why"))
        )
        example = Fold(
            say("guided.example"),
            say("guided.no_example"),
            Card(label(words(step, "example")), role="good"),
        )
        lesson = button(
            say("guided.lesson"),
            lambda: self.nav.lesson(self.vm.lesson_of(step)),
            "link",
            "learn",
        )
        self.head.addWidget(label(words(step, "title"), "title"))
        self.head.addWidget(label(words(step, "what")))
        # The three buttons share a line. What they open comes below it.
        self.folds = (why, example)
        self.head.addLayout(Flow(why.switch, example.switch, lesson))
        self.head.addWidget(why.inside)
        self.head.addWidget(example.inside)
        view = STEP_VIEWS[step]
        if step == "together" and self.vm.data["kind"] == MAP:
            view = MapStep
        self.view = view(self.vm, self.app, self.nav)
        self.body.addWidget(self.view)
        self.page.top()
        self.update_steps()

    def _move(self, by):
        """Go to the step before or after this one.

        Arguments:
        by -- -1 or 1
        """
        steps = self.vm.steps
        i = steps.index(self.step) + by
        if 0 <= i < len(steps):
            self.go(steps[i])

    def update_steps(self):
        """Show which steps are done, and what is still to do."""
        if self.step not in self.buttons or self.vm.data is None:
            return
        for step, one in self.buttons.items():
            may = self.vm.reachable(step)
            done = may and not self.vm.missing(step) and step != LAST
            one.setEnabled(may)
            one.setChecked(step == self.step)
            one.setToolTip("" if may else say("guided.locked"))
            sign = "done" if done else "next" if may else "lock"
            one.setIcon(theme.icon(sign, "accent" if may else "soft"))
        left = self.vm.missing(self.step)
        first, last = self.vm.steps[0], LAST
        self.back.setVisible(self.step != first)
        self.next.setVisible(self.step != last)
        self.next.setEnabled(not left)
        text = say("guided.todo") + left if left else say("guided.ready")
        for one in (self.todo, self.todo_low):
            one.setText("" if self.step == last else text)
        roomy = self.width() > ROOMY
        self.todo_low.setVisible(not roomy and bool(self.todo_low.text()))
