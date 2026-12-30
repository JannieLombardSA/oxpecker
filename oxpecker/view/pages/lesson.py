"""VIEW: one lesson of the Academy, and one question."""

from PyQt6.QtWidgets import QVBoxLayout, QWidget

from ...model.words import say
from ..widgets import (
    Card,
    Flow,
    Fold,
    Note,
    button,
    label,
    rich_label,
    row,
    set_role,
)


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
            one = button(words, lambda w=words, r=right: self.choose(w, r))
            self.buttons[words] = one
        self.reply = rich_label("")
        self.reply.hide()
        self.box.addLayout(Flow(*self.buttons.values()))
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
        for text, one in self.buttons.items():
            set_role(one, "main" if text == words else "")
        if not self.done:
            self.done = True
            self.answered(right)


class Lesson(QWidget):
    """The text, an example, something to try, and the questions."""

    def __init__(self, vm, key, go_on):
        """Make the lesson.

        Arguments:
        vm -- the CourseViewModel
        key -- the name of the lesson
        go_on -- called when the person wants to go on
        """
        super().__init__()
        self.vm, self.key = vm, key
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
        for part in lesson["text"]:
            self.box.addWidget(rich_label(vm.html(part)))
        if lesson.get("picture"):
            self.box.addWidget(label(lesson["picture"], "picture"))
        self._example()
        self._try()
        self._own()
        self.box.addWidget(label(say("learn.check"), "heading"))
        for question in lesson["questions"]:
            self.box.addWidget(Question(vm, question, self._answered))
        words = "learn.next" if vm.after(key) else "learn.finish"
        self.next = button(say(words), go_on, "main", "next")
        self.next.hide()
        self.box.addLayout(row(self.next, None))
        words = say("learn.sources")
        self.box.addWidget(Fold(words, words, rich_label(vm.sources(lesson))))

    def _example(self):
        """Show an example that is worked out."""
        example = self.lesson.get("example")
        if example:
            text = rich_label(self.vm.html(example))
            card = Card(label(say("learn.example"), "heading"), text)
            set_role(card, "good")
            self.box.addWidget(card)

    def _try(self):
        """Let the person try it before a good answer is shown."""
        one = self.lesson.get("try")
        if not one:
            return
        more, less = say("learn.try_show"), say("learn.try_hide")
        self.box.addWidget(
            Card(
                label(say("learn.try"), "heading"),
                rich_label(self.vm.html(one["ask"])),
                Note("", say("learn.own_hint"), 2),
                Fold(more, less, rich_label(self.vm.html(one["answer"]))),
            )
        )

    def _own(self):
        """Ask the same about the person's own work."""
        own = self.lesson.get("own")
        if not own:
            return
        self.note = Note(self.vm.own(self.key), say("learn.own_hint"), 3)
        self.note.textChanged.connect(
            lambda: self.vm.write(self.key, self.note.toPlainText())
        )
        self.box.addWidget(
            Card(
                label(say("learn.own"), "heading"),
                label(own["ask"], "strong"),
                label(say("learn.own_help"), "soft"),
                self.note,
            )
        )

    def _answered(self, _right):
        """Count the questions. After the last one the lesson is done.

        Arguments:
        _right -- not needed: a wrong answer teaches as well
        """
        self.left -= 1
        if not self.left:
            self.vm.finish(self.key)
            self.next.show()
