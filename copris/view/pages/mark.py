"""VIEW: a person marks a draft the way an examiner would."""

from PyQt6.QtWidgets import (
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...model.words import say
from ..widgets import Card, Flow, Note, button, clear, label, row


def number(value, action, name):
    """Make a box for a number from 0 to 100.

    Arguments:
    value -- the number in it
    action -- called with the new number
    name -- what it is, for a screen reader

    Returns:
    A QSpinBox.
    """
    out = QSpinBox()
    out.setRange(0, 100)
    out.setValue(value)
    out.setAccessibleName(name)
    out.valueChanged.connect(action)
    return out


class MarkView(QWidget):
    """The parts of a draft, each with a weight, a mark and a note."""

    def __init__(self, vm):
        """Show the parts.

        Arguments:
        vm -- the CourseViewModel
        """
        super().__init__()
        self.vm, self.parts = vm, vm.marks()
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(12)
        self.box.addWidget(label(say("mark.title"), "title"))
        self.box.addWidget(label(say("mark.text")))
        self.box.addWidget(label(say("mark.help"), "soft"))
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.box.addLayout(self.list)
        self.total, self.wrong = label("", "heading"), label("", "warn")
        self.box.addWidget(self.wrong)
        self.box.addWidget(self.total)
        self.box.addWidget(label(say("mark.honest"), "soft"))
        self.box.addLayout(
            Flow(
                button(say("mark.add"), self._add, "", "add"),
                button(say("mark.reset"), self._reset, "link"),
            )
        )
        self._draw()

    def _draw(self):
        """Show every part."""
        clear(self.list)
        for part in self.parts:
            self.list.addWidget(self._card(part))
        self._count()

    def _card(self, part):
        """Return the card of one part.

        Arguments:
        part -- one of the parts
        """
        name = QLineEdit(part["name"])
        name.setAccessibleName(say("mark.title"))
        name.textEdited.connect(lambda t: self._set(part, "name", t))
        line = row(name)
        for key in ("weight", "score"):
            words = say(f"mark.{key}")
            line.addWidget(label(words, "soft"))
            line.addWidget(
                number(
                    part[key], lambda n, k=key: self._set(part, k, n), words
                )
            )
        line.setStretch(0, 1)
        note = Note(part["note"], say("mark.note"), 2)
        note.textChanged.connect(
            lambda: self._set(part, "note", note.toPlainText())
        )
        away = button(say("mark.remove"), lambda: self._remove(part), "link")
        card = Card(line)
        if part["ask"]:
            card.box.addWidget(label(part["ask"], "soft"))
        card.box.addWidget(note)
        card.box.addLayout(row(None, away))
        return card

    def _set(self, part, key, value):
        """Change something in a part.

        Arguments:
        part -- the part
        key -- "name", "weight", "score" or "note"
        value -- the new value
        """
        part[key] = value
        self._count()

    def _count(self):
        """Save everything, and show the total."""
        self.vm.mark(self.parts)
        total, wrong = self.vm.total(self.parts)
        self.total.setText(total)
        self.wrong.setText(wrong)

    def _add(self):
        """Add an empty part."""
        self.parts.append(
            {"name": "", "weight": 0, "ask": "", "score": 0, "note": ""}
        )
        self._draw()

    def _remove(self, part):
        """Take a part away.

        Arguments:
        part -- the part
        """
        self.parts.remove(part)
        self._draw()

    def _reset(self):
        """Bring the example back, if the person agrees."""
        yes = QMessageBox.StandardButton.Yes
        text = say("mark.reset_ask")
        if QMessageBox.question(self, say("app.name"), text) == yes:
            self.vm.mark([])
            self.parts = self.vm.marks()
            self._draw()
