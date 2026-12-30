"""VIEW: the guided review: the list of reviews, and the steps of one."""

from PyQt6.QtWidgets import (
    QFrame,
    QLineEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...model.words import say
from ...viewmodel.guided_vm import PHASES, STEPS
from .. import theme
from ..widgets import (
    Card,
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
from .steps_choose import DoubleStep, ReadStep, SortStep
from .steps_plan import KnownStep, QuestionStep, RulesStep, SearchStep
from .steps_use import JudgeStep, ReportStep, TogetherStep

STEP_VIEWS = {
    "question": QuestionStep,
    "rules": RulesStep,
    "known": KnownStep,
    "search": SearchStep,
    "sort": SortStep,
    "double": DoubleStep,
    "read": ReadStep,
    "judge": JudgeStep,
    "together": TogetherStep,
    "report": ReportStep,
}


class GuidedPage(QStackedWidget):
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
        self.review = ReviewPage(self.vm, app, nav, self.show_list)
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


class StartPage(Page):
    """The reviews, and a box to start a new one."""

    def __init__(self, vm, nav, open_one):
        """Make the page.

        Arguments:
        vm -- the GuidedViewModel
        nav -- the main window
        open_one -- opens a review by its number
        """
        super().__init__(780)
        self.vm, self.nav, self.open_one = vm, nav, open_one
        self.name = QLineEdit(placeholderText=say("guided.name_hint"))
        self.name.returnPressed.connect(self._create)
        create = button(say("guided.create"), self._create, "main", "add")
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.box.addWidget(label(say("guided.title"), "title"))
        self.box.addWidget(label(say("guided.text")))
        self.box.addWidget(
            Card(
                label(say("guided.new"), "heading"),
                label(say("guided.name")),
                row(self.name, create),
            )
        )
        self.box.addLayout(self.list)
        self.box.addStretch(1)

    def _create(self):
        """Start a review with the name that was typed."""
        name = self.name.text().strip() or say("guided.title")
        self.name.clear()
        self.vm.create(name)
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
        for number, changed, title, at in reviews:
            i, of = STEPS.index(at) + 1, len(STEPS)
            step = say("guided.step_of", n=i, of=of)
            name = say(f"guided.{at}.name")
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
                    label(when, "soft"),
                    row(go, None),
                )
            )


class ReviewPage(QWidget):
    """The steps at the left, the step itself at the right."""

    def __init__(self, vm, app, nav, leave):
        """Make the page.

        Arguments:
        vm -- the GuidedViewModel
        app -- the AppViewModel
        nav -- the main window
        leave -- goes back to the list of reviews
        """
        super().__init__()
        self.setObjectName("page")
        self.vm, self.app, self.nav = vm, app, nav
        self.step, self.view = "", None
        self.name = label("", "heading")
        self.buttons = {}
        self.side = QWidget()
        self.side.setFixedWidth(230)
        self.side.setLayout(self._make_side(leave))
        self.short = label("", "soft")
        self.page = Page(860)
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
        self.later = button(
            say("guided.later"), lambda: self._later(leave), "", "save"
        )
        self.later.setToolTip(say("guided.keeps"))
        foot = QFrame()
        foot.setProperty("role", "bar")
        foot.setLayout(row(self.back, self.later, self.todo, self.next))
        foot.layout().setStretch(2, 1)
        foot.layout().setContentsMargins(24, 10, 24, 10)
        right = column(self.page, foot)
        right.setSpacing(0)
        whole = row(self.side, right)
        whole.setSpacing(0)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setStretch(1, 1)
        self.setLayout(whole)
        vm.changed.connect(self.update_steps)

    def _make_side(self, leave):
        """Return the list of steps, in four groups.

        Arguments:
        leave -- goes back to the list of reviews
        """
        out = column(
            button(say("guided.all"), leave, "link", "back"), self.name
        )
        for phase, steps in PHASES.items():
            out.addWidget(label(say(f"guided.phase.{phase}"), "soft"))
            for step in steps:
                i = STEPS.index(step) + 1
                text = f"{i}. {say(f'guided.{step}.name')}"
                one = button(text, lambda s=step: self.go(s), "step")
                one.setCheckable(True)
                self.buttons[step] = one
                out.addWidget(one)
        out.addStretch(1)
        out.setSpacing(4)
        out.setContentsMargins(16, 18, 8, 16)
        return out

    def resizeEvent(self, event):
        """Hide the list of steps in a narrow window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        wide = self.width() > 820
        self.side.setVisible(wide)
        self.short.setVisible(not wide)

    def go(self, step):
        """Show a step, if it may be opened already.

        Arguments:
        step -- one of STEPS
        """
        step = self.vm.nearest(step)
        self.step = step
        self.vm.save(where=step)
        self.name.setText(self.vm.data["name"])
        clear(self.head)
        clear(self.body)
        key = f"guided.{step}"
        n, of = STEPS.index(step) + 1, len(STEPS)
        self.short.setText(say("guided.step_of", n=n, of=of))
        why = Fold(
            say("guided.why"), say("guided.why"), label(say(f"{key}.why"))
        )
        example = Fold(
            say("guided.example"),
            say("guided.no_example"),
            Card(label(say(f"{key}.example")), role="good"),
        )
        lesson = button(
            say("guided.lesson"),
            lambda: self.nav.lesson(self.vm.lesson_of(step)),
            "link",
            "learn",
        )
        self.head.addWidget(label(say(f"{key}.title"), "title"))
        self.head.addWidget(label(say(f"{key}.what")))
        # The three buttons share a line. What they open comes below it.
        self.folds = (why, example)
        self.head.addLayout(Flow(why.switch, example.switch, lesson))
        self.head.addWidget(why.inside)
        self.head.addWidget(example.inside)
        self.view = STEP_VIEWS[step](self.vm, self.app, self.nav)
        self.body.addWidget(self.view)
        self.page.top()
        self.update_steps()

    def _later(self, leave):
        """Stop for now. All of it was saved already while working.

        Arguments:
        leave -- goes back to the list of reviews
        """
        leave()
        self.nav.tell(say("guided.saved"))

    def _move(self, by):
        """Go to the step before or after this one.

        Arguments:
        by -- -1 or 1
        """
        i = STEPS.index(self.step) + by
        if 0 <= i < len(STEPS):
            self.go(STEPS[i])

    def update_steps(self):
        """Show which steps are done, and what is still to do."""
        if not self.step or self.vm.data is None:
            return
        for step, one in self.buttons.items():
            may = self.vm.reachable(step)
            done = may and not self.vm.missing(step) and step != "report"
            one.setEnabled(may)
            one.setChecked(step == self.step)
            one.setToolTip("" if may else say("guided.locked"))
            sign = "done" if done else "next" if may else "lock"
            one.setIcon(theme.icon(sign, "accent" if may else "soft"))
        left = self.vm.missing(self.step)
        first, last = STEPS[0], STEPS[-1]
        self.back.setVisible(self.step != first)
        self.next.setVisible(self.step != last)
        self.next.setEnabled(not left)
        text = say("guided.todo") + left if left else say("guided.ready")
        self.todo.setText("" if self.step == last else text)
