"""VIEW: a form to correct the details of a source, or to add one."""

from PyQt6.QtWidgets import QComboBox, QDialog, QLineEdit, QWidget

from ...model.words import say
from ...viewmodel.source_vm import KINDS, SourceViewModel
from ..widgets import Note, Page, button, clear, column, label, row


class SourceForm(QDialog):
    """Asks for the details that a reference needs."""

    def __init__(self, parent, facts=None):
        """Make the form.

        Arguments:
        parent -- the window it belongs to
        facts -- the CSL-JSON to correct, or None for a new source
        """
        super().__init__(parent)
        self.vm = SourceViewModel(facts)
        title = say("refs.add" if self.vm.is_new else "refs.correct")
        self.setWindowTitle(title)
        self.setObjectName("page")
        self.kind = QComboBox()
        for name in KINDS:
            self.kind.addItem(say(f"refs.kind.{name}"), name)
        # A kind that the form does not know is shown as an article.
        self.kind.setCurrentIndex(
            max(0, self.kind.findData(self.vm.facts["type"]))
        )
        self.authors = Note(self.vm.authors, say("refs.authors_hint"))
        self.year = QLineEdit(self.vm.year)
        self.fields = {}
        self.place = column()
        self.wrong = label("", "warn")
        self.wrong.hide()
        page = Page()
        page.box.addWidget(label(title, "heading"))
        page.box.addWidget(label(say("refs.kind_title"), "strong"))
        page.box.addWidget(self.kind)
        page.box.addWidget(label(say("refs.authors"), "strong"))
        page.box.addWidget(label(say("refs.authors_help"), "soft"))
        page.box.addWidget(self.authors)
        page.box.addWidget(label(say("refs.year"), "strong"))
        page.box.addWidget(self.year)
        page.box.addLayout(self.place)
        page.box.addWidget(self.wrong)
        page.box.addStretch(1)
        buttons = row(
            None,
            button(say("word.cancel"), self.reject),
            button(say("word.save"), self._save, "main", "save"),
        )
        self.setLayout(column(page, buttons))
        self.kind.currentIndexChanged.connect(self._draw)
        self._draw()
        self.resize(620, 680)

    def _keep(self):
        """Keep what was typed in the fields that are shown."""
        self.vm.keep({k: f.text() for k, f in self.fields.items()})

    def _draw(self):
        """Show the fields for the chosen kind of source."""
        self._keep()
        clear(self.place)
        self.fields = {}
        for name, value in self.vm.fields(self.kind.currentData()):
            field = QLineEdit(value)
            self.fields[name] = field
            words = say(f"refs.field.{name}")
            field.setAccessibleName(words)
            block = QWidget()
            block.setLayout(column(label(words, "strong"), field))
            block.layout().setContentsMargins(0, 0, 0, 0)
            self.place.addWidget(block)

    def _save(self):
        """Check the form, and close it if it is complete enough."""
        self._keep()
        complete = self.vm.finish(
            self.kind.currentData(),
            self.authors.toPlainText(),
            self.year.text(),
        )
        if complete:
            self.accept()
        else:
            self.wrong.setText(say("refs.need_title"))
            self.wrong.show()
