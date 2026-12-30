"""VIEW: an exercise: write an answer, and see how good it is."""

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QCheckBox, QLabel, QVBoxLayout

from ...model.words import say
from ...viewmodel.attempt_vm import BACK, GOOD, NEAR, NO, OWN, PARTLY, YES
from .. import theme
from ..widgets import (
    Card,
    Fold,
    Note,
    button,
    clear,
    label,
    rich_label,
    row,
)

_ROLES = {GOOD: "good", NEAR: "warn", BACK: "danger"}
# The sign of a point, with its colour. Its words say the same.
_SIGNS = {
    YES: ("done", "accent"),
    PARTLY: ("warn", "warn"),
    NO: ("out", "danger"),
}


class Attempt(Card):
    """A question, room for an answer, and a judgement on every point."""

    def __init__(self, vm, course_vm):
        """Make the exercise.

        Arguments:
        vm -- the AttemptViewModel
        course_vm -- the CourseViewModel, for the marks in the text
        """
        own = vm.kind == OWN
        super().__init__(
            label(say("learn.own" if own else "learn.try"), "heading")
        )
        self.vm = vm
        if own:
            self.box.addWidget(label(say("learn.own_help"), "soft"))
        ask = rich_label(f"<b>{course_vm.html(vm.about['ask'])}</b>")
        self.note = Note(vm.text, say("learn.own_hint"), 3)
        self.note.textChanged.connect(self._typed)
        self.go = button(say("feedback.check"), vm.check, "main", "done")
        self.busy = label("", "soft")
        self.result = QVBoxLayout()
        self.result.setSpacing(10)
        words = "feedback.sample" if own else "learn.try_show"
        sample = rich_label(course_vm.html(vm.sample))
        self.box.addWidget(ask)
        self.box.addWidget(self.note)
        self.box.addLayout(row(self.go, self.busy, None))
        self.box.addLayout(self.result)
        self.box.addWidget(Fold(say(words), say("learn.try_hide"), sample))
        self.clock = QTimer(self)
        self.clock.timeout.connect(lambda: self.busy.setText(vm.waited()))
        vm.changed.connect(self._draw)
        self._draw()

    def _typed(self):
        """Save what is typed."""
        self.vm.write(self.note.toPlainText())

    def _draw(self):
        """Show the result, or what must be done to get one."""
        clear(self.result)
        vm = self.vm
        self.go.setEnabled(not vm.waiting)
        self.busy.setText(vm.waited() if vm.waiting else "")
        if vm.waiting:
            self.clock.start(1000)
            return
        self.clock.stop()
        if vm.wrong:
            self.result.addWidget(label(vm.wrong, "warn"))
        if vm.by_hand:
            self._by_hand()
        elif vm.result and not vm.wrong:
            self.result.addWidget(self._judgement(vm.result))

    def _judgement(self, result):
        """Return the card that says how good the answer is.

        Arguments:
        result -- the Feedback
        """
        verdict = result.verdict
        card = Card(
            label(say(f"feedback.{verdict}"), "heading"),
            label(say(f"feedback.{verdict}_text")),
            role=_ROLES[verdict],
        )
        for point, state, why in zip(
            self.vm.points, result.states, result.whys
        ):
            sign = QLabel()
            icon = _SIGNS.get(state)
            if icon:
                picture = theme.icon(*icon).pixmap(theme.ICON_SIZE)
                sign.setPixmap(picture)
            sign.setFixedWidth(theme.ICON_SIZE.width())
            said = say(f"feedback.is_{state}")
            words = label(f"{point} {said} {why}".strip())
            line = row(sign, words)
            line.setStretch(1, 1)
            card.box.addLayout(line)
        if result.advice and verdict != GOOD:
            words = say("feedback.next", text=result.advice)
            card.box.addWidget(label(words, "strong"))
        by = "feedback.by" if result.by else "feedback.by_you"
        card.box.addWidget(label(say(by, name=result.by), "soft"))
        if self.vm.is_old:
            card.box.addWidget(label(say("feedback.old"), "soft"))
        return card

    def _by_hand(self):
        """Let the person compare the answer with the points."""
        vm = self.vm
        card = Card(
            label(say("feedback.by_hand"), "strong"),
            label(say("feedback.by_hand_text"), "soft"),
        )
        ticks = [QCheckBox() for _ in vm.points]
        for tick, point in zip(ticks, vm.points):
            tick.setAccessibleName(point)
            tick.setFixedWidth(theme.ICON_SIZE.width() + 4)
            line = row(tick, label(point))
            line.setStretch(1, 1)
            card.box.addLayout(line)

        def done():
            """Work out how it went."""
            vm.judge_by_hand([t.isChecked() for t in ticks])

        ready = button(say("feedback.by_hand_go"), done, "main")
        card.box.addLayout(row(ready, None))
        self.result.addWidget(card)
