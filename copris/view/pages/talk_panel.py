"""VIEW: a conversation about the paper that is open."""

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QFrame,
    QLineEdit,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ...model.words import raw, say
from ..prose import prose
from ..widgets import (
    Card,
    Flow,
    MenuButton,
    Meter,
    Page,
    button,
    clear,
    column,
    label,
    row,
)


class TalkPanel(QWidget):
    """Questions and answers, with the box for the next question below."""

    def __init__(self, vm, nav, go_to):
        """Make the panel.

        Arguments:
        vm -- the TalkViewModel
        nav -- the main window
        go_to -- shows a sentence in the paper
        """
        super().__init__()
        self.vm, self.nav, self.go_to = vm, nav, go_to
        self.list = QVBoxLayout()
        self.list.setSpacing(14)
        self.page = Page(760)
        self.page.box.setContentsMargins(18, 6, 12, 12)
        self.page.box.addLayout(self.list)
        self.page.box.addStretch(1)
        self.question = QLineEdit(placeholderText=say("talk.hint"))
        self.question.setAccessibleName(say("talk.hint"))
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
        vm.changed.connect(self._draw)
        vm.asked.connect(self._asked)
        vm.replied.connect(self._replied)
        vm.grew.connect(self._grow)

    # ---- showing ----
    def _draw(self):
        """Draw the whole conversation."""
        clear(self.list)
        entries, pending = self.vm.entries, self.vm.pending
        self.send.setEnabled(not pending)
        if not pending:
            self.clock.stop()
        if not entries and not pending:
            self._draw_start()
            return
        for entry in entries:
            self._draw_question(entry)
            self._draw_answer(entry)
        if pending:
            self._draw_question(pending)
            self._draw_waiting()
        elif entries:
            tidy = button(say("talk.clear"), self._clear, "link")
            self.list.addLayout(row(tidy, None))

    def _draw_start(self):
        """Say what can be asked, with some questions to start with."""
        self.list.addWidget(label(say("talk.title"), "heading"))
        self.list.addWidget(label(say("talk.text"), "soft"))
        ideas = [
            button(q, lambda q=q: self.vm.ask(q), "chip")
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
        stop = button(say("talk.stop"), self.vm.stop)
        self.list.addLayout(row(meter, self.timer, stop, None))
        self.growing = QVBoxLayout()  # the answer while it is being written
        self.list.addLayout(self.growing)
        self._grow()
        self._tick()

    def _grow(self):
        """Show as much of the answer as there is."""
        entry = self.vm.pending
        if not entry:
            return
        points = self.vm.points(entry)
        clear(self.growing)
        if points:
            self.growing.addWidget(Card(prose(points, self.go_to)))
        elif entry.get("said"):
            self.growing.addWidget(Card(label(entry["said"], "reading")))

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
        points = self.vm.points(entry)
        if points:
            card.box.addWidget(prose(points, self.go_to))
        if entry.get("said"):
            card.box.addWidget(label(entry["said"], "reading"))
        for small in entry.get("small", []):
            card.box.addWidget(label(small, "soft"))
        if points or entry.get("said") or entry.get("terms"):
            add = MenuButton(say("project.add"))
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
        if self.vm.pending:
            self.timer.setText(self.vm.waited())

    # ---- asking ----
    def _send(self):
        """Ask the question that was typed, and make the box empty."""
        if self.vm.ask(self.question.text()):
            self.question.clear()

    def _asked(self):
        """Show that a question is being answered."""
        self.send.setEnabled(False)
        self.clock.start()
        self._show_latest()

    def _replied(self):
        """Show the answer, and be ready for the next question."""
        self._show_latest()
        # An answer can come while the person is busy on another page.
        if self.question.isVisible():
            self.question.setFocus()

    # ---- keeping it ----
    def _copy(self, entry):
        """Copy an answer.

        Arguments:
        entry -- the question with its answer
        """
        QGuiApplication.clipboard().setText(self.vm.as_text(entry))
        self.nav.tell(self.vm.copied(entry))

    def _fill_menu(self, menu, entry):
        """Offer the projects to put an answer in.

        Arguments:
        menu -- the menu to fill
        entry -- the question with its answer
        """
        menu.clear()
        self.nav.project_menu(menu, lambda n, s: self.vm.add_to(n, entry, s))

    def _clear(self):
        """Start again with an empty conversation, if the person is sure."""
        sure = QMessageBox.question(
            self, say("app.name"), say("talk.clear_ask")
        )
        if sure == QMessageBox.StandardButton.Yes:
            self.vm.clear()
