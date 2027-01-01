"""VIEW-MODEL: one exercise in a lesson, and how well it was done."""

from __future__ import annotations

import time
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import feedback
from ..model.words import say

if TYPE_CHECKING:
    from .course_vm import CourseViewModel

GOOD, NEAR, BACK = feedback.GOOD, feedback.NEAR, feedback.BACK
YES, PARTLY, NO = feedback.YES, feedback.PARTLY, feedback.NO
UNSURE = feedback.UNSURE
TRY, OWN = "try", "own"


class AttemptViewModel(QObject):
    """What the person wrote, and what is good about it."""

    changed = pyqtSignal()  # draw the result again
    grew = pyqtSignal()  # another point was judged

    def __init__(
        self, course_vm: CourseViewModel, key: str, kind: str
    ) -> None:
        """Take an exercise.

        Arguments:
        course_vm -- the CourseViewModel
        key -- the name of the lesson
        kind -- TRY or OWN
        """
        super().__init__()
        self.course, self.app = course_vm, course_vm.app
        self.key, self.kind = key, kind
        lesson = course_vm.find(key)[2]
        self.about = lesson[kind]
        self.sample = self.about["answer" if kind == TRY else "sample"]
        self.points = self.about["points"]
        self.wrong = ""  # why there is no result
        self.waiting = self.by_hand = False
        self.since = 0.0
        self.so_far = None  # the Feedback while it is being written
        self.app.judged.connect(self._judged)
        self.app.writing.connect(self._writing)

    # ---- the answer ----
    @property
    def text(self) -> str:
        """Return what the person wrote."""
        if self.kind == OWN:
            return self.course.own(self.key)
        return self.course.tried(self.key)

    def write(self, text: str) -> None:
        """Save what the person wrote.

        Arguments:
        text -- the text
        """
        if self.kind == OWN:
            self.course.write(self.key, text)
        else:
            self.course.write_try(self.key, text)

    @property
    def result(self) -> feedback.Feedback | None:
        """Return the last Feedback, or None."""
        kept = self.course.attempt(self.key, self.kind)
        if not kept or len(kept["states"]) != len(self.points):
            return None
        return feedback.Feedback(
            kept["states"], kept["whys"], kept["advice"], kept["by"]
        )

    @property
    def is_old(self) -> bool:
        """Return True if the answer was changed after it was judged."""
        kept = self.course.attempt(self.key, self.kind)
        return bool(kept) and kept["text"] != self.text.strip()

    def _keep(self, result: Any) -> None:
        """Keep a result, together with the answer it is about.

        Arguments:
        result -- the Feedback
        """
        self.course.keep_attempt(
            self.key,
            self.kind,
            {**asdict(result), "text": self.sent, "verdict": result.verdict},
        )

    # ---- judging ----
    def check(self) -> None:
        """Judge the answer: with the model, or else by the person."""
        if self.waiting:
            return
        self.sent = self.text.strip()
        ask, self.by_hand = self.about["ask"], False
        why = feedback.cannot_judge(self.sent, ask, self.sample)
        self.wrong = say(f"feedback.{why}") if why else ""
        if not why:
            helper = self.app.model.helper()
            if helper:
                self.waiting, self.since = True, time.monotonic()
                self.so_far = None
                about = (ask, self.sample, self.points, self.sent)
                self.app.model.judge(helper, about, self)
            else:
                self.by_hand = True
        self.changed.emit()

    def waited(self) -> str:
        """Return how long the model has been busy, in words."""
        n = round(time.monotonic() - self.since)
        return say("feedback.waiting", n=n)

    def stop(self) -> None:
        """Do not wait any longer."""
        self.app.model.give_up()

    def _writing(self, ticket: Any, so_far: Any) -> None:
        """Show the points that were judged so far.

        Arguments:
        ticket -- the exercise it is about
        so_far -- the Feedback
        """
        if ticket is self and self.waiting:
            self.so_far = so_far
            self.grew.emit()

    def _judged(self, ticket: Any, result: Any, problem: str) -> None:
        """Take the result of the model.

        Arguments:
        ticket -- the exercise it is about
        result -- the Feedback, or None
        problem -- why there is none, or an empty text
        """
        if ticket is not self:
            return
        self.waiting = False
        if result and result.verdict:
            self._keep(result)
        else:
            # Never leave the person without a way to find out.
            self.wrong = problem or say("feedback.unclear")
            self.by_hand = True
        self.changed.emit()

    def judge_by_hand(self, ticked: list[bool]) -> None:
        """Take the judgement of the person.

        Arguments:
        ticked -- True or False for every point
        """
        states = [YES if on else NO for on in ticked]
        self._keep(feedback.Feedback(states, [""] * len(states)))
        self.by_hand, self.wrong = False, ""
        self.changed.emit()
