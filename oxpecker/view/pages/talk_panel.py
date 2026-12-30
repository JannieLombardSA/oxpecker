"""VIEW: a conversation about the paper that is open."""

import time

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QFrame,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...model import explain, projects
from ...model.review import paper_key
from ...model.summary import Point, Sentence
from ...model.words import count, raw, say
from ..prose import as_text, prose
from ..widgets import (
    Card,
    Flow,
    Meter,
    Page,
    button,
    clear,
    column,
    label,
    row,
)

SHORT = 120  # letters of a highlighted text that are repeated


def _pack(points):
    """Return points in a form that can be saved.

    Arguments:
    points -- a list of Point
    """
    return [
        [p.text, p.opens, [[s.page, s.text] for s in p.sources]]
        for p in points
    ]


def _unpack(saved):
    """Return points that were saved before.

    Arguments:
    saved -- from _pack()
    """
    return [
        Point(text, [Sentence(0, page, "", t) for page, t in sources], opens)
        for text, opens, sources in saved
    ]


class TalkPanel(QWidget):
    """Questions and answers, with the box for the next question below."""

    def __init__(self, app, nav, summary, go_to):
        """Make the panel.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        summary -- the SummaryPanel, which reads the paper
        go_to -- shows a sentence in the paper
        """
        super().__init__()
        self.app, self.nav, self.go_to = app, nav, go_to
        self.summary = summary
        self.key, self.entries = "", []
        self.pending = None  # the entry that waits for its answer
        self.asked_at = 0.0
        self.list = QVBoxLayout()
        self.list.setSpacing(14)
        self.page = Page(760)
        self.page.box.setContentsMargins(18, 6, 12, 12)
        self.page.box.addLayout(self.list)
        self.page.box.addStretch(1)
        self.question = QLineEdit(placeholderText=say("talk.hint"))
        self.question.setProperty("role", "ask")
        self.send = button(say("talk.send"), self._send, "main")
        self.question.returnPressed.connect(self._send)
        bar = QFrame()
        bar.setProperty("role", "bar")
        bar.setLayout(row(self.question, self.send))
        bar.layout().setContentsMargins(18, 12, 12, 12)
        whole = column(self.page, bar)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        whole.setStretch(0, 1)
        self.setLayout(whole)
        self.clock = QTimer(self, interval=1000)
        self.clock.timeout.connect(self._tick)
        summary.ready.connect(self._go_on)
        app.answered.connect(self._answered)
        app.explained.connect(self._explained)

    def open(self, paper):
        """Show the conversation about another paper.

        Arguments:
        paper -- the paper dictionary
        """
        self.key = paper_key(paper)
        self.entries = self.app.store.talk(self.key)
        self.pending = None
        self.clock.stop()
        self._draw()

    # ---- showing ----
    def _draw(self):
        """Draw the whole conversation."""
        clear(self.list)
        if not self.entries and not self.pending:
            self._draw_start()
            return
        for entry in self.entries:
            self._draw_question(entry)
            self._draw_answer(entry)
        if self.pending:
            self._draw_question(self.pending)
            self._draw_waiting()
        elif self.entries:
            tidy = button(say("talk.clear"), self._clear, "link")
            self.list.addLayout(row(tidy, None))

    def _draw_start(self):
        """Say what can be asked, with some questions to start with."""
        self.list.addWidget(label(say("talk.title"), "heading"))
        self.list.addWidget(label(say("talk.text"), "soft"))
        ideas = [
            button(q, lambda q=q: self.ask(q), "chip")
            for q in raw("talk.ideas")
        ]
        self.list.addLayout(Flow(*ideas))

    def _draw_question(self, entry):
        """Show what was asked, on the right as in any conversation.

        Arguments:
        entry -- the question with its answer
        """
        self.latest = Card(label(entry["question"]), role="mine")
        line = row(None, self.latest)
        line.setStretch(0, 1)
        line.setStretch(1, 4)
        self.list.addLayout(line)

    def _draw_waiting(self):
        """Show that the model is busy."""
        meter = Meter(0, 1, 60)
        meter.setRange(0, 0)  # moving stripes: the time is not known
        self.timer = label("", "soft")
        stop = button(say("talk.stop"), self._stop)
        self.list.addLayout(row(meter, self.timer, stop, None))
        self._tick()

    def _draw_answer(self, entry):
        """Show an answer.

        Arguments:
        entry -- the question with its answer
        """
        card = Card()
        card.box.setSpacing(12)
        for term in entry.get("terms", []):
            card.box.addWidget(label(term["title"], "strong"))
            card.box.addWidget(label(term["text"], "reading"))
            if term["watch"]:
                watch = say("explain.watch") + term["watch"]
                card.box.addWidget(label(watch))
            card.box.addWidget(label(say("explain.glossary"), "soft"))
        if entry.get("note"):
            card.box.addWidget(label(entry["note"], "strong"))
        points = _unpack(entry.get("points", []))
        if points:
            card.box.addWidget(prose(points, self.go_to))
        if entry.get("said"):
            card.box.addWidget(label(entry["said"], "reading"))
        for small in entry.get("small", []):
            card.box.addWidget(label(small, "soft"))
        if points or entry.get("said") or entry.get("terms"):
            add = QPushButton(say("project.add"))
            add.setMenu(QMenu(add))
            add.menu().aboutToShow.connect(
                lambda: self._fill_menu(add.menu(), entry)
            )
            copy = button(say("talk.copy"), lambda: self._copy(entry))
            card.box.addLayout(Flow(copy, add))
        self.list.addWidget(card)

    def _show_latest(self):
        """Scroll so that the last question and its answer can be read."""

        def scroll():
            """Do it once the new text has its place."""
            top = self.latest.mapTo(
                self.page.widget(), self.latest.rect().topLeft()
            )
            self.page.verticalScrollBar().setValue(top.y() - 8)

        QTimer.singleShot(60, scroll)

    def _tick(self):
        """Show how long the model has been busy."""
        if self.pending:
            n = round(time.monotonic() - self.asked_at)
            self.timer.setText(say("talk.thinking", n=n))

    # ---- asking ----
    def _send(self):
        """Ask the question that was typed, and make the box empty."""
        question = self.question.text().strip()
        if question and not self.pending:
            self.question.clear()
            self.ask(question)

    def ask(self, question):
        """Ask a question.

        Arguments:
        question -- the question
        """
        self._wait_for({"question": question})

    def explain(self, text, around):
        """Explain a text that was highlighted in the paper.

        Arguments:
        text -- what was highlighted
        around -- the paragraph it stands in
        """
        short = text if len(text) <= SHORT else text[:SHORT] + "\u2026"
        self._wait_for(
            {
                "question": say("talk.explain", text=short),
                "text": text,
                "around": around,
                "terms": explain.lookup(text),
            }
        )

    def _wait_for(self, entry):
        """Show a question, and get its answer.

        Arguments:
        entry -- the question
        """
        if self.pending:
            return
        self.pending = entry
        self.asked_at = time.monotonic()
        self.send.setEnabled(False)
        self.clock.start()
        self._draw()
        self._show_latest()
        if self.summary.found is None:
            self.summary.start()  # it calls _go_on() when it is ready
        else:
            self._go_on()

    def _go_on(self):
        """Give the question to the model, now that the paper was read."""
        entry, helper = self.pending, self.summary.helper
        if not entry or entry.get("sent"):
            return
        entry["sent"] = True
        if "text" not in entry:
            before = [
                (e["question"], self._as_text(e, False))
                for e in self.entries
                if e.get("points") and not e.get("near")
            ]
            found = self.summary.found
            self.app.ask(helper, found, entry["question"], before, entry)
        elif helper:
            title = self.summary.paper["title"]
            text, around = entry["text"], entry["around"]
            self.app.explain(helper, text, around, title)
        else:
            if not entry["terms"]:
                entry["note"] = say("explain.nothing")
            self._done(entry)

    def _stop(self):
        """Do not wait any longer."""
        entry = self.pending
        entry.update(note=say("talk.stopped"), terms=[])
        self._done(entry)

    def _answered(self, entry, points, dropped, near):
        """Show the answer to a question.

        Arguments:
        entry -- the question
        points -- a list of Point
        dropped -- how many sentences did not pass the check
        near -- the paper's own sentences that come closest, as points, or
            words that say what went wrong
        """
        if entry is not self.pending:
            return  # stopped, or another paper was opened
        helper, small = self.summary.helper, []
        if isinstance(near, str):
            entry["note"], near = near, []
        elif not points:
            key = "no_answer" if not near else "no_clear" if helper else ""
            entry["note"] = say(f"summary.{key or 'closest'}")
            if key == "no_clear":
                entry["note"] += " " + say("summary.closest")
            for p in near:
                p.opens = True
        entry["near"] = not points
        entry["points"] = _pack(points or near)
        if dropped:
            small.append(count("summary.dropped", dropped))
        if any(not p.sources for p in points):
            small.append(say("summary.no_page"))
        if points:
            small.append(say("talk.by", name=helper.name))
        elif not helper:
            small.append(say("summary.no_model"))
        entry["small"] = small
        self._done(entry)

    def _explained(self, asked, text):
        """Show what the model says about the highlighted text.

        Arguments:
        asked -- the highlighted text the answer is about
        text -- the explanation, or an empty text if there is none
        """
        entry = self.pending
        if entry and entry.get("text") == asked:
            entry["said"] = text
            if text:
                entry["small"] = [say("explain.plain_help")]
            else:
                entry["note"] = say("explain.failed")
            self._done(entry)

    def _done(self, entry):
        """Keep an answer and show it.

        Arguments:
        entry -- the question with its answer
        """
        for name in ("sent", "around"):
            entry.pop(name, None)
        self.pending = None
        self.clock.stop()
        self.send.setEnabled(True)
        self.entries.append(entry)
        self.app.store.save_talk(self.key, self.entries)
        self._draw()
        self._show_latest()
        self.question.setFocus()

    # ---- keeping it ----
    @staticmethod
    def _as_text(entry, with_question=True):
        """Return an answer as plain text.

        Arguments:
        entry -- the question with its answer
        with_question -- True to put the question above it
        """
        parts = [entry["question"]] if with_question else []
        parts += [f"{t['title']}: {t['text']}" for t in entry.get("terms", [])]
        parts.append(as_text(_unpack(entry.get("points", []))))
        parts.append(entry.get("said", ""))
        return "\n\n".join(p for p in parts if p)

    def _copy(self, entry):
        """Copy an answer.

        Arguments:
        entry -- the question with its answer
        """
        QGuiApplication.clipboard().setText(self._as_text(entry))
        self.app.told.emit(say("summary.copied"))

    def _fill_menu(self, menu, entry):
        """Offer the projects to put an answer in.

        Arguments:
        menu -- the menu to fill
        entry -- the question with its answer
        """
        menu.clear()
        self.nav.project_menu(menu, lambda n: self._add_to(n, entry))

    def _add_to(self, number, entry):
        """Put an answer in a project.

        Arguments:
        number -- the project
        entry -- the question with its answer
        """
        kind = projects.PAPER if entry.get("near") else projects.AI
        text, paper = self._as_text(entry), self.summary.paper
        self.nav.projects.add_note(kind, text, paper, 0, number)
        self.app.told.emit(say("talk.added"))

    def _clear(self):
        """Start again with an empty conversation."""
        sure = QMessageBox.question(
            self, say("app.name"), say("talk.clear_ask")
        )
        if sure == QMessageBox.StandardButton.Yes:
            self.entries = []
            self.app.store.save_talk(self.key, [])
            self._draw()
