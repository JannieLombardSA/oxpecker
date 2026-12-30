"""VIEW: one lesson of the Academy, and one question."""

from PyQt6.QtWidgets import QVBoxLayout, QWidget

from ...model.words import say
from ...viewmodel.attempt_vm import (
    BACK,
    GOOD,
    NEAR,
    OWN,
    TRY,
    AttemptViewModel,
)
from ..widgets import (
    Answer,
    Card,
    Fold,
    Halves,
    button,
    label,
    rich_label,
    row,
    set_role,
)
from .attempt import Attempt

SCORES = {GOOD: "good", NEAR: "warn", BACK: "danger"}
WIDE = 1000  # from this width, reading and doing stand side by side


class Question(Card):
    """A question with answers to choose from, and why one is right."""

    def __init__(self, vm, question, answered):
        """Make the question.

        Arguments:
        vm -- the CourseViewModel
        question -- its content
        answered -- called with True or False after the first answer
        """
        super().__init__(rich_label(f"<b>{vm.html(question['ask'])}</b>"))
        self.vm, self.question, self.answered = vm, question, answered
        self.done = False
        self.buttons = {}
        for words, right in vm.answers(question):
            one = Answer(words, lambda w=words, r=right: self.choose(w, r))
            self.buttons[words] = one
            self.box.addWidget(one)
        self.reply = rich_label("")
        self.reply.hide()
        self.box.addWidget(self.reply)

    def choose(self, words, right):
        """React to an answer. Only the first one counts.

        Arguments:
        words -- the answer
        right -- True if it is the right one
        """
        start = say("learn.right" if right else "learn.wrong")
        because = self.vm.html(self.question["because"])
        self.reply.setText(f"<b>{start}</b>{because}")
        self.reply.show()
        good = {
            text for text, is_right in self.question["answers"] if is_right
        }
        for text, one in self.buttons.items():
            # After a wrong answer the right one is shown as well.
            if text in good:
                one.show_as("answer_right", "done")
            elif text == words:
                one.show_as("answer_wrong", "warn")
            else:
                one.show_as("answer")
        if not self.done:
            self.done = True
            self.answered(right)


class Lesson(QWidget):
    """The text, an example, something to try, and the questions."""

    def __init__(self, vm, key, go_on, again):
        """Make the lesson.

        Arguments:
        vm -- the CourseViewModel
        key -- the name of the lesson
        go_on -- called when the person wants to go on
        again -- called to do the lesson again
        """
        super().__init__()
        self.vm, self.key, self.again = vm, key, again
        self.right = 0  # questions that were answered well at once
        course, i, lesson = vm.find(key)
        self.lesson, self.left = lesson, len(lesson["questions"])
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(14)
        parts = {"course": course["title"], "of": len(course["lessons"])}
        where = say("learn.lesson", n=i + 1, **parts)
        self.box.addWidget(label(where, "soft"))
        self.box.addWidget(label(lesson["title"], "title"))
        aim = f"<b>{say('learn.aim')}</b>{vm.html(lesson['aim'])}"
        self.box.addWidget(rich_label(aim))
        read = [rich_label(vm.html(part)) for part in lesson["text"]]
        for part in read:
            set_role(part, "reading")
        if lesson.get("picture"):
            read.append(label(lesson["picture"], "picture"))
        read += self._example()
        words = say("learn.sources")
        read.append(Fold(words, words, rich_label(vm.sources(lesson))))
        do = self._attempts()
        do.append(label(say("learn.check"), "heading"))
        for question in lesson["questions"]:
            do.append(Question(vm, question, self._answered))
        words = "learn.next" if vm.after(key) else "learn.finish"
        self.next = button(say(words), go_on, "main", "next")
        self.next.hide()
        self.score = Card()
        self.score.hide()
        do += [self.score, self.next]
        self.box.addWidget(Halves(read, do, WIDE))

    def _example(self):
        """Return the example that is worked out, in a list, if any."""
        example = self.lesson.get("example")
        if not example:
            return []
        text = rich_label(self.vm.html(example))
        title = label(say("learn.example"), "heading")
        return [Card(title, text)]

    def _attempts(self):
        """Return the exercises of the lesson: to try, and for own work."""
        return [
            Attempt(AttemptViewModel(self.vm, self.key, kind), self.vm)
            for kind in (TRY, OWN)
            if self.lesson.get(kind)
        ]

    def _answered(self, right):
        """Count the questions. After the last one, say how it went.

        Arguments:
        right -- True if the first answer was right
        """
        self.left -= 1
        self.right += int(right)
        if self.left:
            return
        level = self.vm.finish(self.key, self.right)
        of = len(self.lesson["questions"])
        words = say("learn.score", n=self.right, of=of)
        self.score.box.addWidget(label(words, "heading"))
        self.score.box.addWidget(label(say(f"learn.score_{level}")))
        if level != GOOD:
            again = button(say("learn.do_again"), self.again, "", "read")
            self.score.box.addLayout(row(again, None))
        set_role(self.score, SCORES[level])
        self.score.show()
        self.next.show()
