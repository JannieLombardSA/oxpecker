"""VIEW: a window to bring in, save and copy a search string."""

from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QDialog, QFileDialog

from ...model.words import say
from ...viewmodel.string_vm import DATABASES, StringViewModel
from ..widgets import Flow, Note, Page, button, column, label, row


class StringForm(QDialog):
    """Paste a search string, or take this one to another database."""

    def __init__(self, parent, app, must, side):
        """Make the window.

        Arguments:
        parent -- the window it belongs to
        app -- the AppViewModel
        must, side -- the search words that are there now
        """
        super().__init__(parent)
        self.app = app
        self.setWindowTitle(say("string.title"))
        self.setObjectName("page")
        self.vm, self.words = StringViewModel(must, side), None
        self.box = Note(self.vm.text, say("string.hint"), 6)
        self.news = label("", "warn")
        self.news.hide()
        self.box.textChanged.connect(self.news.hide)
        page = Page()
        page.box.addWidget(label(say("string.title"), "heading"))
        page.box.addWidget(label(say("string.help"), "soft"))
        page.box.addWidget(self.box)
        page.box.addLayout(
            Flow(
                button(say("string.open"), self._open, "", "file"),
                button(say("string.save"), self._save, "", "save"),
            )
        )
        page.box.addWidget(self.news)
        page.box.addWidget(label(say("string.copy_title"), "strong"))
        page.box.addLayout(
            Flow(
                *(
                    button(
                        say(f"string.copy.{name or 'other'}"),
                        lambda n=name: self._copy(n),
                    )
                    for name in DATABASES
                )
            )
        )
        page.box.addStretch(1)
        buttons = row(
            None,
            button(say("word.cancel"), self.reject),
            button(say("string.use"), self._use, "main", "done"),
        )
        self.setLayout(column(page, buttons))
        self.resize(640, 560)

    def _tell(self, text, role="warn"):
        """Show a message below the box.

        Arguments:
        text -- the message
        role -- "warn" or "good"
        """
        self.news.setProperty("role", role)
        self.news.style().polish(self.news)
        self.news.setText(text)
        self.news.setVisible(bool(text))

    def _open(self):
        """Read a search string from a file."""
        path, _ = QFileDialog.getOpenFileName(
            self, say("string.open"), "", say("string.files")
        )
        if path:
            text, problem = self.vm.open(path)
            self.box.setPlainText(text or self.box.toPlainText())
            self._tell(problem)

    def _save(self):
        """Write the search string to a file."""
        place = self.app.filer.export_place(
            ["exports"], [say("string.title")], ".txt"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, say("string.save"), place, say("string.files")
        )
        if path:
            problem = self.vm.save(path, self.box.toPlainText())
            done = say("string.saved", path=path)
            self._tell(problem or done, "warn" if problem else "good")

    def _copy(self, database):
        """Copy the search string for a database.

        Arguments:
        database -- one of DATABASES
        """
        text = self.vm.for_database(self.box.toPlainText(), database)
        if text:
            QGuiApplication.clipboard().setText(text)
            self._tell(say("string.copied", text=text), "good")
        else:
            self._tell("\n".join(self.vm.notes))

    def _use(self):
        """Search with this string. First say what is different here."""
        self.words = self.vm.read(self.box.toPlainText())
        if self.words is None:
            self._tell("\n".join(self.vm.notes))
        else:
            self.accept()
