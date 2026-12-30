"""VIEW: the two steps that only a scoping review has.

The same fields are filled in for every paper, and then counted.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
)

from ...model.words import say
from ..widgets import Card, Note, Page, button, column, label, row
from .steps_common import Step, paper_head
from .steps_use import JudgeStep


class ChartStep(JudgeStep):
    """The papers in the review, each with the fields of the plan."""

    words = "guided.chart"

    def summary(self, record):
        """Return what was filled in, in one line.

        Arguments:
        record -- one record of the review
        """
        filled = self.vm.filled_in(record)
        parts = [filled.get(f, {}).get("value", "") for f in self.vm.fields]
        return "; ".join(p for p in parts if p)

    def open(self, record):
        """Open the form of a paper.

        Arguments:
        record -- one record of the review
        """
        form = ChartForm(record, self.vm, self)
        if form.exec():
            self.vm.fill_in(record["key"], form.answers())


class Field(Card):
    """One field: the answer, the page, or "not reported"."""

    def __init__(self, name, old, choices=()):
        """Make the field.

        Arguments:
        name -- the name of the field
        old -- what was filled in before
        choices -- answers to choose from, or nothing for free text
        """
        super().__init__()
        self.name = name
        if choices:
            self.value = QComboBox()
            self.value.addItems(["", *choices])
            self.value.setCurrentText(old.get("value", ""))
            self.value.currentTextChanged.connect(self._typed)
        else:
            self.value = QLineEdit(old.get("value", ""))
            self.value.setPlaceholderText(say("chart.value_hint"))
            self.value.textEdited.connect(self._typed)
        self.value.setAccessibleName(name)
        self.page = QLineEdit(old.get("page", ""))
        self.page.setPlaceholderText(say("chart.page_hint"))
        self.page.setFixedWidth(90)
        self.none = QCheckBox(say("chart.none"))
        self.none.setChecked(bool(old.get("none")))
        self.none.toggled.connect(self._show)
        line = row(self.value, self.page, self.none)
        line.setStretch(0, 1)
        self.box.addWidget(label(name, "strong"))
        self.box.addLayout(line)
        self._show()

    def _typed(self, *_):
        """Take "not reported" away once there is an answer."""
        if self.text():
            self.none.setChecked(False)

    def _show(self, *_):
        """Block the page if the paper does not report this."""
        self.page.setEnabled(not self.none.isChecked())

    def text(self):
        """Return the answer that was typed or chosen."""
        combo = isinstance(self.value, QComboBox)
        return (
            self.value.currentText() if combo else self.value.text()
        ).strip()

    def answer(self):
        """Return the answer as it is saved."""
        none = self.none.isChecked()
        return {
            "value": "" if none else self.text(),
            "page": "" if none else self.page.text().strip(),
            "none": none,
        }

    @property
    def is_open(self):
        """Return True if there is no answer yet."""
        return not self.none.isChecked() and not self.text()


class ChartForm(QDialog):
    """All fields for one paper."""

    def __init__(self, record, vm, parent):
        """Make the form.

        Arguments:
        record -- one record of the review
        vm -- the GuidedViewModel
        parent -- the window
        """
        super().__init__(parent)
        self.setWindowTitle(say("chart.form"))
        self.setObjectName("page")
        self.resize(760, 760)
        page = Page(720)
        for part in paper_head(record["paper"]):
            page.box.addWidget(part)
        filled = vm.filled_in(record)
        self.fields = []
        for i, name in enumerate(vm.fields):
            # The study design always comes first, and has fixed answers.
            choices = vm.designs() if i == 0 else ()
            self.fields.append(Field(name, filled.get(name, {}), choices))
            page.box.addWidget(self.fields[-1])
        self.wrong = label("", "warn")
        page.box.addWidget(self.wrong)
        page.box.addStretch(1)
        buttons = row(
            button(say("guided.form.save"), self._save, "main", "done"),
            button(say("guided.form.part"), self.accept, "", "save"),
            button(say("guided.form.cancel"), self.reject),
            None,
        )
        buttons.setContentsMargins(18, 0, 18, 14)
        self.setLayout(column(page, buttons))
        self.layout().setContentsMargins(0, 0, 0, 0)

    def answers(self):
        """Return the answers, by field."""
        return {f.name: f.answer() for f in self.fields}

    def _save(self):
        """Close the form if every field has an answer."""
        left = [f.name for f in self.fields if f.is_open]
        if left:
            self.wrong.setText(say("chart.need", names=", ".join(left)))
        else:
            self.accept()


class MapStep(Step):
    """The numbers for every field, and what is missing."""

    def build(self):
        """Put the parts of the step on the page."""
        table = QLabel(self.vm.together_html())
        table.setWordWrap(True)
        table.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.box.addWidget(table)
        self.fields = {}
        for name in ("gaps", "limits", "answer"):
            box = Note(self.vm.data[name], say(f"chart.{name}_hint"), 4)
            box.textChanged.connect(self._typed)
            self.fields[name] = box
            self.box.addWidget(label(say(f"chart.{name}"), "strong"))
            self.box.addWidget(label(say(f"chart.{name}_help"), "soft"))
            self.box.addWidget(box)

    def _typed(self):
        """Save what was typed."""
        values = {k: f.toPlainText() for k, f in self.fields.items()}
        self.vm.save(**values)
        self.vm.changed.emit()  # the next step may be open now
