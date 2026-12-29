"""VIEW: a form to correct the details of a source, or to add one."""

from PyQt6.QtWidgets import QComboBox, QDialog, QLineEdit, QWidget

from ...model import references
from ...model.words import say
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
        title = say("refs.correct" if facts else "refs.add")
        self.setWindowTitle(title)
        self.setObjectName("page")
        self.facts = dict(facts or {"type": "book"})
        self.kind = QComboBox()
        for name in references.FIELDS:
            self.kind.addItem(say(f"refs.kind.{name}"), name)
        # A kind that the form does not know is shown as an article.
        self.kind.setCurrentIndex(
            max(0, self.kind.findData(self.facts["type"]))
        )
        self.authors = Note(self._names(), say("refs.authors_hint"))
        self.year = QLineEdit(references.year_of(self.facts))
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

    def _names(self):
        """Return the authors as text, one on each line."""
        return "\n".join(
            ", ".join(x for x in (a["family"], a.get("given", "")) if x)
            for a in self.facts.get("author", [])
        )

    def _draw(self):
        """Show the fields for the chosen kind of source."""
        for name, field in self.fields.items():
            self.facts[name] = field.text().strip()
        clear(self.place)
        self.fields = {}
        for name in references.FIELDS[self.kind.currentData()]:
            field = QLineEdit(str(self.facts.get(name, "")))
            self.fields[name] = field
            words = say(f"refs.field.{name}")
            field.setAccessibleName(words)
            block = QWidget()
            block.setLayout(column(label(words, "strong"), field))
            block.layout().setContentsMargins(0, 0, 0, 0)
            self.place.addWidget(block)

    def _save(self):
        """Check the form, and close it if it is complete enough."""
        self.facts["type"] = self.kind.currentData()
        for name, field in self.fields.items():
            self.facts[name] = field.text().strip()
        self.facts["author"] = [
            references.split_name(line)
            for line in self.authors.toPlainText().splitlines()
            if line.strip()
        ]
        year = self.year.text().strip()
        self.facts.pop("issued", None)
        if year.isdigit():
            self.facts["issued"] = {"date-parts": [[int(year)]]}
        if not self.facts.get("title"):
            self.wrong.setText(say("refs.need_title"))
            self.wrong.show()
            return
        self.facts = {k: v for k, v in self.facts.items() if v}
        self.accept()
