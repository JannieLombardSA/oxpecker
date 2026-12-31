"""VIEW: steps 8 and 9: judge the papers, and write the report."""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from ...model.words import raw, say
from ...viewmodel.guided_vm import DIRECTIONS
from ..printing import write_pdf
from ..widgets import (
    Card,
    Chips,
    Flow,
    Meter,
    Note,
    Page,
    button,
    clear,
    label,
    row,
)
from .steps_common import Step, paper_head, warn_about

ANSWERS = ("good", "some", "bad", "unknown")
OVERALL = ("strong", "some", "weak")


class JudgeStep(Step):
    """The papers in the review, each with a form."""

    words = "guided.judge"  # where its words are in the language file

    def build(self):
        """Put the parts of the step on the page."""
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.box.addLayout(self.list)
        self.follow(self._draw)

    def _draw(self):
        """Show the papers and which ones are done."""
        clear(self.list)
        records = self.vm.included()
        if not records:
            text = label(say(f"{self.words}.none"))
            self.list.addWidget(Card(text, role="warn"))
            return
        done = sum(ready for _, ready in records)
        text = say("guided.sort.progress", n=done, of=len(records))
        self.list.addLayout(
            row(Meter(done, len(records), 240), label(text), None)
        )
        for r, ready in records:
            go = button(
                say("guided.read.change" if ready else f"{self.words}.open"),
                lambda r=r: self.open(r),
                "" if ready else "main",
            )
            buttons = [go]
            if self.app.state(r["paper"]).pdf:
                buttons.append(
                    button(
                        say("card.read"),
                        lambda p=r["paper"]: self.nav.read(p),
                        "",
                        "read",
                    )
                )
            card = Card(*paper_head(r["paper"], 3))
            warn_about(card, r["paper"], self.app.state(r["paper"]))
            if ready:
                card.box.addWidget(label(self.summary(r)))
                card.box.addWidget(label(say(f"{self.words}.done"), "good"))
            card.box.addLayout(Flow(*buttons))
            self.list.addWidget(card)

    def summary(self, record):
        """Return what was noted about a paper, in one line.

        Arguments:
        record -- one record of the review
        """
        return record["notes"]["result"]

    def open(self, record):
        """Open the form of a paper.

        Arguments:
        record -- one record of the review
        """
        form = JudgeForm(record, self, self.vm)
        if form.exec():
            self.vm.judge(record["key"], form.answers(), form.notes())


class JudgeForm(QDialog):
    """Seven questions about the strength, and notes on the content."""

    def __init__(self, record, parent, vm):
        """Make the form.

        Arguments:
        record -- one record of the review
        parent -- the window
        vm -- the GuidedViewModel
        """
        super().__init__(parent)
        self.vm = vm
        self.setWindowTitle(say("guided.form.title"))
        self.resize(720, 760)
        self.choices, self.whys, self.fields = {}, {}, {}
        page = Page(680)
        for part in paper_head(record["paper"]):
            page.box.addWidget(part)
        page.box.addWidget(label(say("guided.form.note"), "heading"))
        for f in raw("judge.notes"):
            old = record["notes"].get(f["key"], "")
            box = Note(old, "", 2) if f["long"] else QLineEdit(old)
            self.fields[f["key"]] = box
            page.box.addWidget(label(f["title"], "strong"))
            page.box.addWidget(box)
        self.direction = Chips(
            [(n, say(f"together.way.{n}")) for n in DIRECTIONS],
            record["judge"].get("direction", ""),
        )
        page.box.addWidget(label(say("guided.form.direction"), "strong"))
        page.box.addWidget(label(say("guided.form.direction_help"), "soft"))
        page.box.addWidget(self.direction)
        page.box.addWidget(label(say("guided.form.strength"), "heading"))
        for item in raw("judge.items"):
            page.box.addWidget(self._item(item, record["judge"]))
        self.overall = Chips(
            [(n, say(f"judge.overall_{n}")) for n in OVERALL],
            record["judge"].get("overall", ""),
        )
        page.box.addWidget(label(say("guided.form.overall"), "heading"))
        page.box.addWidget(self.overall)
        save = button(say("guided.form.save"), self._save, "main", "done")
        part = button(say("guided.form.part"), self.accept, "", "save")
        leave = button(say("guided.form.cancel"), self.reject)
        buttons = row(leave, None, part, save)
        buttons.setContentsMargins(18, 0, 18, 14)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(page)
        box.addLayout(buttons)  # always in sight, also in a long form

    def _item(self, item, old):
        """Return one of the seven questions.

        Arguments:
        item -- the question from the language file
        old -- the answers that were saved before
        """
        key = item["key"]
        chips = Chips(
            [(n, say(f"judge.{n}")) for n in ANSWERS], old.get(key, "")
        )
        why = QLineEdit(old.get(key + "_why", ""))
        why.setPlaceholderText(say("guided.form.why"))
        self.choices[key], self.whys[key] = chips, why
        title = label(item["title"], "strong")
        return Card(title, label(item["ask"]), chips, why)

    def answers(self):
        """Return the answers about the strength of the paper."""
        out = {k: c.value for k, c in self.choices.items()}
        for k, w in self.whys.items():
            out[k + "_why"] = w.text().strip()
        out["overall"] = self.overall.value
        out["direction"] = self.direction.value
        return out

    def notes(self):
        """Return the notes on what the paper says."""
        return {
            k: (f.toPlainText() if isinstance(f, Note) else f.text()).strip()
            for k, f in self.fields.items()
        }

    def _save(self):
        """Close the form if nothing that is needed is missing."""
        if self.vm.is_judged(self.answers(), self.notes()):
            self.accept()
        else:
            QMessageBox.information(
                self, say("app.name"), say("guided.form.need")
            )


class TogetherStep(Step):
    """The papers side by side, and what they say together."""

    def build(self):
        """Put the parts of the step on the page."""
        table = QLabel(self.vm.together_html())
        table.setWordWrap(True)
        table.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.box.addWidget(label(say("together.table"), "heading"))
        self.box.addWidget(table)
        key = "differ_yes" if self.vm.disagree() else "differ_no"
        self.box.addWidget(Card(label(say(f"together.{key}")), role="warn"))
        self.fields = {}
        for name in ("agree", "differ", "limits", "answer"):
            box = Note(self.vm.data[name], say(f"together.{name}_hint"), 4)
            box.textChanged.connect(self._typed)
            self.fields[name] = box
            title = label(say(f"together.{name}"), "strong")
            self.box.addWidget(title)
            self.box.addWidget(label(say(f"together.{name}_help"), "soft"))
            self.box.addWidget(box)

    def _typed(self):
        """Save what was typed."""
        values = {k: f.toPlainText() for k, f in self.fields.items()}
        self.vm.save(**values)
        self.vm.changed.emit()  # the next step may be open now


class ReportStep(Step):
    """The finished report, and how the papers were chosen."""

    def build(self):
        """Put the parts of the step on the page."""
        save = button(
            say("guided.report.save"), self._save, "main", "download"
        )
        self.message = label("", "good")
        flow = QLabel(self.vm.flow_html())
        flow.setWordWrap(True)
        self.box.addWidget(label(say("guided.report.answer"), "strong"))
        self.box.addWidget(label(self.vm.data["answer"]))
        self.box.addLayout(row(save, None))
        self.box.addWidget(self.message)
        self.box.addWidget(label(say("guided.report.flow"), "heading"))
        self.box.addWidget(flow)

    def can(self):
        """Return the way to save the report, to print it."""
        return {"print": self._save}

    def _save(self):
        """Write the report and the tables behind it."""
        folder = QFileDialog.getExistingDirectory(
            self, say("guided.report.choose"), self.vm.report_place()
        )
        if not folder:
            return
        try:
            target = self.vm.write_tables(folder)
        except OSError as e:
            QMessageBox.warning(self, say("app.name"), str(e))
            return
        path = Path(target) / say("report.file")
        write_pdf(path, self.vm.report_html(), self.vm.data["name"])
        self.message.setText(say("guided.report.saved", folder=target))
