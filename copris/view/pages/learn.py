"""VIEW: the Academy: courses, practice, and the difficult words."""

from PyQt6.QtWidgets import QApplication, QLineEdit, QVBoxLayout

from ...model.words import count, say
from ...viewmodel.course_vm import CourseViewModel
from ..place import Place
from ..widgets import (
    Card,
    Cards,
    Flow,
    Meter,
    Page,
    badge,
    button,
    clear,
    label,
    rich_label,
    row,
)
from .lesson import Lesson, Question
from .mark import MarkView

# How wide the content may be, in pixels
FORM, LIST, LESSON = 860, 1300, 1200


class LearnPage(Place, Page):
    """The list of courses, or what was opened from it."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__(LIST)
        self.nav, self.vm = nav, CourseViewModel(app)
        self.lesson = None  # the lesson that is open
        self.open_part = None  # (kind, name) of what is shown
        self.content = QVBoxLayout()
        self.content.setSpacing(14)
        self.box.addLayout(self.content)
        self.box.addStretch(1)

    def _start(self, part=None, width=FORM):
        """Empty the page.

        Arguments:
        part -- (kind, name) of what comes on it, or None for the list
        width -- how wide the content may be, in pixels
        """
        self.open_part = part
        clear(self.content)
        self.lesson = None
        self.widen(width)
        self.top()

    # ---- for the bars at the top ----
    def spot(self):
        """Return what is open: a course, a lesson or another part."""
        return self.open_part, self.open_part

    def go_to(self, load):
        """Open a part again.

        Arguments:
        load -- (kind, name), or None for the list of courses

        Returns:
        True: nothing here can be deleted.
        """
        kind, name = load or ("all", "")
        if kind in ("course", "lesson"):
            {"course": self.show_course, "lesson": self.open}[kind](name)
        else:
            {
                "all": self.refresh,
                "words": self.show_words,
                "mine": self.show_mine,
                "mark": self.show_mark,
                "practise": self.practise,
            }[kind]()
        return True

    def path(self):
        """Return the course and the lesson, or the other part."""
        if not self.open_part:
            return []
        kind, name = self.open_part
        if kind not in ("course", "lesson"):
            return [(say(f"bar.learn.{kind}"), None)]
        key = name.split("/", maxsplit=1)[0]
        one = next(c for c in self.vm.courses if c["key"] == key)
        out = [(one["title"], ("course", key))]
        if kind == "lesson":
            out.append((dict(self.vm.lessons(one))[name]["title"], None))
        return out

    # ---- the list ----
    def refresh(self):
        """Show the courses, and what there is to practise."""
        self._start(width=LIST)
        self.content.addWidget(label(say("learn.title"), "title"))
        self.content.addWidget(label(say("learn.text")))
        self.content.addLayout(
            Flow(
                button(say("learn.words"), self.show_words, "", "find"),
                button(say("learn.mine"), self.show_mine, "", "summary"),
                button(say("learn.mark"), self.show_mark, "", "done"),
            )
        )
        ready = len(self.vm.due())
        if ready:
            go = button(say("learn.practise_go"), self.practise, "main")
            self.content.addWidget(
                Card(
                    label(say("learn.practise_title"), "heading"),
                    label(count("learn.practise_text", ready)),
                    label(say("learn.practise_why"), "soft"),
                    row(go, None),
                )
            )
        done, courses, n, of = self.vm.altogether()
        words = say("learn.altogether", done=done, courses=courses, n=n, of=of)
        far = row(Meter(n, of, 240), label(words, "soft", wide=True))
        far.setStretch(1, 1)
        self.content.addWidget(label(say("learn.courses"), "heading"))
        self.content.addLayout(far)
        cards = [self._course_card(one) for one in self.vm.courses]
        self.content.addWidget(Cards(cards))

    def _course_card(self, one):
        """Return the card of one course in the list.

        Arguments:
        one -- the course
        """
        n, of, minutes, first = self.vm.how_far(one)

        def look():
            """Open the course."""
            self.show_course(one["key"])

        if not first:
            state = badge(say("learn.finished"))
            go = [button(say("learn.look_back"), look, "", "done")]
        else:
            words = "learn.go_on" if n else "learn.start"
            state = badge(
                say("learn.busy" if n else "learn.not_begun"), "soft"
            )
            go = [
                button(say(words), lambda: self.open(first), "main"),
                button(say("learn.open"), look),
            ]
        line = say("learn.course_line", n=n, of=of, minutes=minutes)
        right, asked, _ = self.vm.standing(one)
        if asked:
            line += " " + say("learn.right_of", n=right, of=asked)
        meter = row(Meter(n, of, 160), label(line, "soft"))
        meter.setStretch(1, 1)
        head = row(label(one["title"], "heading"), state)
        head.setStretch(0, 1)
        # Green always means finished or right, here as everywhere.
        role = "card" if first else "good"
        return Card(head, label(one["text"]), meter, Flow(*go), role=role)

    def _weak(self, one):
        """Return a card with the lessons to look at again, or None.

        Arguments:
        one -- the course
        """
        weak = self.vm.standing(one)[2]
        if not weak:
            return None
        links = [
            button(title, lambda k=key: self.open(k), "", "read")
            for key, title in weak
        ]
        title = label(say("learn.weak"), "heading")
        why = label(say("learn.weak_text"))
        return Card(title, why, Flow(*links), role="warn")

    def _finished_card(self, one):
        """Return the card that says that a course is finished, and how well.

        Arguments:
        one -- the course
        """
        of = len(one["lessons"])
        right, asked, _ = self.vm.standing(one)
        score = say("learn.right_of", n=right, of=asked) if asked else ""
        after = self.vm.next_course()
        if after:
            words = say("learn.next_course", name=after["title"])
            go = button(
                words, lambda: self.show_course(after["key"]), "main", "next"
            )
        else:
            go = label(say("learn.all_finished"), "strong")
        return Card(
            label(say("learn.finished_title"), "heading"),
            label(f"{say('learn.finished_text', of=of)} {score}".strip()),
            Flow(go),
            role="good",
        )

    # ---- one course, one lesson ----
    def show_course(self, key):
        """Show the lessons of a course.

        Arguments:
        key -- the name of the course
        """
        self._start(("course", key), LIST)
        one = next(c for c in self.vm.courses if c["key"] == key)
        first = self.vm.how_far(one)[3]
        self.content.addWidget(label(one["title"], "title"))
        self.content.addWidget(label(one["text"]))
        if not first:
            self.content.addWidget(self._finished_card(one))
        weak = self._weak(one)
        if weak:
            self.content.addWidget(weak)
        cards = []
        for i, (name, lesson) in enumerate(self.vm.lessons(one), 1):
            done = self.vm.done(name)
            minutes = say("learn.minutes", n=lesson["minutes"])
            tag = badge(say("learn.done")) if done else badge(minutes, "soft")
            got = self.vm.result(name)
            if got:
                tag.setText(say("learn.done_with", n=got[0], of=got[1]))
            go = button(
                say("learn.again" if done else "learn.start"),
                lambda k=name: self.open(k),
                "main" if name == first else "",
            )
            line = row(label(f"{i}. {lesson['title']}", "heading"), tag, go)
            line.setStretch(0, 1)
            aim = rich_label(say("learn.aim") + self.vm.html(lesson["aim"]))
            role = "good" if done else "card"
            cards.append(Card(line, aim, role=role))
        self.content.addWidget(Cards(cards))

    def open(self, key):
        """Show one lesson.

        Arguments:
        key -- its name, for example "scoping/chart"
        """
        course = key.split("/", maxsplit=1)[0]

        def back():
            """Go back to the course of this lesson."""
            self.show_course(course)

        self._start(("lesson", key), LESSON)
        after = self.vm.after(key)
        go_on = (lambda: self.open(after)) if after else back
        self.lesson = Lesson(self.vm, key, go_on, lambda: self.open(key))
        self.content.addWidget(self.lesson)

    # ---- practice ----
    def practise(self):
        """Ask the next question that is ready."""
        self._start(("practise", ""))
        self.content.addWidget(label(say("learn.practise_title"), "title"))
        ready = self.vm.due()
        if not ready:
            done = label(say("learn.practise_done"))
            self.content.addWidget(Card(done, role="good"))
            return
        name, question = ready[0]
        go_on = button(
            say("learn.practise_next"), self.practise, "main", "next"
        )
        go_on.hide()

        def answered(right):
            """Save the answer, and let the person go on.

            Arguments:
            right -- True if the answer was right
            """
            self.vm.practised(name, right)
            go_on.show()

        text = count("learn.practise_text", len(ready))
        self.content.addWidget(label(text, "soft"))
        self.content.addWidget(Question(self.vm, question, answered))
        self.content.addLayout(row(go_on, None))

    # ---- words, own answers, marks ----
    def show_words(self):
        """Show every term that the app explains."""
        self._start(("words", ""), LIST)
        self.content.addWidget(label(say("learn.words"), "title"))
        self.content.addWidget(label(say("learn.words_text")))
        entry = QLineEdit(placeholderText=say("learn.words_find"))
        found = QVBoxLayout()
        found.setSpacing(10)

        def draw(text=""):
            """Show the terms with these letters in them.

            Arguments:
            text -- what was typed
            """
            clear(found)
            cards = []
            for name, meaning, wrong in self.vm.words(text):
                parts = [label(name, "heading"), label(meaning)]
                if wrong:
                    parts.append(label(say("ask.wrong") + wrong, "soft"))
                cards.append(Card(*parts))
            found.addWidget(Cards(cards))

        entry.textEdited.connect(draw)
        self.content.addWidget(entry)
        self.content.addLayout(found)
        draw()

    def show_mine(self):
        """Show everything the person wrote about an own project."""
        self._start(("mine", ""))
        self.content.addWidget(label(say("learn.mine"), "title"))
        self.content.addWidget(label(say("learn.mine_text")))
        mine = self.vm.mine()
        if not mine:
            none = label(say("learn.mine_none"))
            self.content.addWidget(Card(none, role="warn"))
            return
        for asked, answer in mine:
            self.content.addWidget(Card(label(asked, "strong"), label(answer)))
        text = "\n\n".join(f"{asked}\n{answer}" for asked, answer in mine)

        def copy():
            """Copy everything, to paste it in a document."""
            QApplication.clipboard().setText(text)
            self.nav.tell(say("learn.copied"))

        go = button(say("learn.mine_copy"), copy, "main", "save")
        self.content.addLayout(row(go, None))

    def show_mark(self):
        """Let the person mark a draft."""
        self._start(("mark", ""))
        self.content.addWidget(MarkView(self.vm))
