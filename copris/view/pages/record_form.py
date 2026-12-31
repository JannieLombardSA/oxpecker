"""VIEW: forms for what is in no database: a place, and a document."""

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QLineEdit,
    QMessageBox,
)

from ...model.words import raw, say
from ...viewmodel.guided_vm import DOCUMENTS
from ..widgets import Chips, Note, Page, button, column, label, row


class Form(QDialog):
    """A window with questions, and a button to save the answers."""

    def __init__(self, parent, title, text):
        """Make the window.

        Arguments:
        parent -- the page it belongs to
        title -- what it is for
        text -- how to fill it in
        """
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setObjectName("page")
        self.page = Page()
        self.page.box.addWidget(label(title, "heading"))
        self.page.box.addWidget(label(text, "soft"))
        self.wrong = label("", "warn")

    def ask(self, words, field, more=""):
        """Add a question.

        Arguments:
        words -- the question
        field -- the widget for the answer
        more -- an explanation below the question, or an empty text

        Returns:
        The same widget.
        """
        self.page.box.addWidget(label(words, "strong"))
        if more:
            self.page.box.addWidget(label(more, "soft"))
        self.page.box.addWidget(field)
        field.setAccessibleName(words)
        return field

    def finish(self, words, save):
        """Add the buttons, and show everything.

        Arguments:
        words -- the words on the button that saves
        save -- the function that it calls
        """
        self.page.box.addWidget(self.wrong)
        self.page.box.addStretch(1)
        buttons = row(
            None,
            button(say("word.cancel"), self.reject),
            button(words, save, "main", "save"),
        )
        buttons.setContentsMargins(18, 0, 18, 14)
        self.setLayout(column(self.page, buttons))
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.resize(620, 640)


class PlaceForm(Form):
    """Where else the person looked, when, and how."""

    def __init__(self, parent, vm):
        """Make the form.

        Arguments:
        parent -- the page it belongs to
        vm -- the GuidedViewModel
        """
        super().__init__(parent, say("place.title"), say("place.text"))
        self.vm = vm
        kinds = list(raw("place.kinds").items())
        self.name = self.ask(
            say("place.name"),
            QLineEdit(placeholderText=say("place.name_hint")),
        )
        self.kind = self.ask(
            say("place.kind"),
            Chips(kinds, kinds[0][0]),
            say("place.references_tip"),
        )
        today = QDate.currentDate().toString("yyyy-MM-dd")
        self.when = self.ask(say("place.when"), QLineEdit(today))
        self.how = self.ask(
            say("place.how"), Note("", say("place.how_hint"), 3)
        )
        self.finish(say("place.save"), self._save)

    def _save(self):
        """Save the place, if it is complete."""
        added = self.vm.add_place(
            self.name.text(),
            self.kind.value,
            self.when.text().strip(),
            self.how.toPlainText(),
        )
        if added:
            self.accept()
        else:
            self.wrong.setText(say("place.need"))


class RecordForm(Form):
    """A document that a person types in."""

    def __init__(self, parent, vm, app):
        """Make the form.

        Arguments:
        parent -- the page it belongs to
        vm -- the GuidedViewModel
        app -- the AppViewModel
        """
        super().__init__(parent, say("record.title"), say("record.text"))
        self.vm, self.app, self.said, self.pdf = vm, app, "", ""
        self.place = self.ask(say("record.place"), QComboBox())
        self.place.addItems([name for name, *_ in vm.places()])
        self.place.setCurrentIndex(self.place.count() - 1)
        self.name = self.ask(say("record.name"), QLineEdit())
        self.authors = self.ask(
            say("record.authors"), Note("", say("record.authors_hint"), 2)
        )
        self.year = self.ask(say("record.year"), QLineEdit())
        self.publisher = self.ask(say("record.publisher"), QLineEdit())
        self.kind = self.ask(
            say("record.kind"),
            Chips([(k, say(f"document.{k}")) for k in DOCUMENTS], ""),
        )
        self.link = self.ask(say("record.link"), QLineEdit())
        self.file = label("", "soft")
        choose = button(say("record.pdf"), self._choose, "", "file")
        self.page.box.addLayout(row(choose, self.file, None))
        self.finish(say("record.save"), self._save)

    def _choose(self):
        """Choose the PDF of the document."""
        path, _ = QFileDialog.getOpenFileName(
            self, say("record.pdf"), "", "PDF (*.pdf)"
        )
        if path:
            self.pdf = path
            self.file.setText(path)

    def _facts(self):
        """Return what was typed."""
        return {
            "title": self.name.text().strip(),
            "authors": self.authors.toPlainText().splitlines(),
            "year": self.year.text().strip(),
            "publisher": self.publisher.text().strip(),
            "type": self.kind.value,
            "link": self.link.text().strip(),
        }

    def _save(self):
        """Add the document. The person decides if it is there already."""
        facts, place = self._facts(), self.place.currentText()
        if not facts["title"] or not facts["type"]:
            self.wrong.setText(say("record.need"))
            return
        other, double = self.vm.namesake(facts), False
        if other:
            double = self._is_same(other)
            if double is None:
                return
        paper = self.vm.add_by_hand(facts, place, double)
        self.said = say("record.counted" if double else "record.added")
        if paper and self.pdf:
            wrong = self.app.fetcher.attach(paper, self.pdf)
            self.said = wrong or self.said
        self.accept()

    def _is_same(self, other):
        """Ask if the document is the one that is there already.

        Arguments:
        other -- the authors, year and title of that one

        Returns:
        True or False, or None if the person wants to look again.
        """
        box = QMessageBox(self)
        box.setWindowTitle(say("record.double_title"))
        box.setText(say("record.double", other=other))
        roles = QMessageBox.ButtonRole
        same = box.addButton(say("record.same"), roles.YesRole)
        differs = box.addButton(say("record.differs"), roles.NoRole)
        box.addButton(say("word.cancel"), roles.RejectRole)
        box.exec()
        return {same: True, differs: False}.get(box.clickedButton())
