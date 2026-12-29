"""VIEW: the short course."""

import random

from PyQt6.QtWidgets import QVBoxLayout

from ...model import course
from ...model.evidence import rich
from ...model.words import say
from ..widgets import (
    Card,
    Flow,
    Fold,
    Meter,
    Page,
    badge,
    button,
    clear,
    label,
    rich_label,
    row,
    set_role,
)


class LearnPage(Page):
    """A list of lessons, or one lesson with a question at the end."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__(780)
        self.app, self.nav = app, nav
        self.content = QVBoxLayout()
        self.content.setSpacing(14)
        self.box.addLayout(self.content)
        self.box.addStretch(1)

    def refresh(self):
        """Show the list of lessons."""
        clear(self.content)
        done = self.app.store.settings["lessons"]
        n, of = len(done), course.size()
        self.content.addWidget(label(say("learn.title"), "title"))
        self.content.addWidget(label(say("learn.text")))
        progress = label(say("learn.progress", n=n, of=of), "soft")
        self.content.addLayout(row(Meter(n, of, 200), progress, None))
        first = next((i for i in range(of) if i not in done), None)
        if first is None:
            self.content.addWidget(self._finished())
        for i, lesson in enumerate(course.lessons()):
            self.content.addWidget(self._line(i, lesson, i in done, first))
        self.top()

    def _finished(self):
        """Return the card for someone who did all lessons."""
        go = button(
            say("learn.finished_button"),
            lambda: self.nav.go("guided"),
            "main",
            "guided",
        )
        return Card(
            label(say("learn.finished_title"), "heading"),
            label(say("learn.finished_text")),
            row(go, None),
            role="good",
        )

    def _line(self, i, lesson, done, first):
        """Return the card of one lesson in the list.

        Arguments:
        i -- its number, from 0
        lesson -- its content
        done -- True if it is finished
        first -- the number of the first lesson that is not finished
        """
        tag = (
            badge(say("learn.done"))
            if done
            else badge(say("learn.minutes", n=lesson["minutes"]), "soft")
        )
        go = button(
            say("learn.again" if done else "learn.start"),
            lambda: self.open(i),
            "main" if i == first else "",
        )
        text = label(f"{i + 1}. {lesson['title']}", "heading")
        line = row(text, tag, go)
        line.setStretch(0, 1)
        return Card(line)

    def open(self, i):
        """Show one lesson.

        Arguments:
        i -- its number, from 0
        """
        clear(self.content)
        lesson, of = course.lessons()[i], course.size()
        n = say("learn.lesson", n=i + 1, of=of)
        self.content.addWidget(label(n, "soft"))
        self.content.addWidget(label(lesson["title"], "title"))
        for part in lesson["text"]:
            self.content.addWidget(rich_label(course.html(part)))
        self.content.addWidget(label(lesson["picture"], "picture"))
        self.content.addWidget(self._question(i, lesson))
        more = say("learn.more")
        source = rich_label(rich(lesson["source"]))
        self.content.addWidget(Fold(more, more, source))
        self.content.addLayout(
            row(button(say("learn.all"), self.refresh, "link", "back"), None)
        )
        self.top()

    def _question(self, i, lesson):
        """Return the question at the end of a lesson.

        Arguments:
        i -- the number of the lesson, from 0
        lesson -- its content

        Returns:
        A Card.
        """
        card = Card(
            label(say("learn.check"), "heading"),
            label(lesson["ask"], "strong"),
        )
        # In another order each time, so the place says nothing
        answers = random.sample(lesson["answers"], len(lesson["answers"]))
        reply = label("")
        last = i + 1 == course.size()
        go_on = button(
            say("learn.finish" if last else "learn.next"),
            self.refresh if last else lambda: self.open(i + 1),
            "main",
            "next",
        )
        reply.hide()
        go_on.hide()

        def choose(right):
            """React to an answer.

            Arguments:
            right -- True if it is the right one
            """
            word = say("learn.right" if right else "learn.wrong")
            reply.setText(word + lesson["because"])
            set_role(reply, "good" if right else "warn")
            reply.show()
            go_on.show()
            self._note_done(i)

        flow = Flow(
            *(button(text, lambda r=r: choose(r)) for text, r in answers)
        )
        card.box.addLayout(flow)
        card.box.addWidget(reply)
        card.box.addLayout(row(go_on, None))
        return card

    def _note_done(self, i):
        """Remember that a lesson is finished.

        Arguments:
        i -- its number, from 0
        """
        done = set(self.app.store.settings["lessons"]) | {i}
        self.app.store.save_settings(lessons=sorted(done))
