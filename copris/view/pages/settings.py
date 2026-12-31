"""VIEW: the few things a person can set."""

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QCheckBox, QFileDialog, QLineEdit

from ...model.words import raw, say
from ...viewmodel.settings_vm import SettingsViewModel
from ..widgets import (
    Card,
    Chips,
    Flow,
    Note,
    Page,
    button,
    label,
    open_folder,
    row,
)
from .filing_form import FilingForm
from .link_card import LinkCard

KEY_PAGE = "https://openalex.org/settings/api"


class SettingsPage(Page):
    """Every setting with one line that says what it is for."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__(780)
        self.nav, self.vm = nav, SettingsViewModel(app)
        s = self.vm.values
        looks = [(n, say(f"settings.looks.{n}")) for n in ("light", "dark")]
        self.look = Chips(looks, s["look"])
        self.look.changed.connect(nav.set_look)
        self.cited = QCheckBox(say("settings.cited"))
        self.cited.setChecked(s["look_up_cited"])
        self.cited.toggled.connect(self.vm.set_cited)
        self.folder = QLineEdit(
            s["folder"], placeholderText=str(self.vm.folder)
        )
        self.email, self.key = QLineEdit(s["email"]), QLineEdit()
        self.key.setText(s["openalex_key"])
        self.key.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.watch = Note(s["watch"])
        self.trusted = Note(s["trusted"])
        choose = button(say("settings.choose"), self._choose)
        get_key = button(
            say("settings.key_link"),
            lambda: QDesktopServices.openUrl(QUrl(KEY_PAGE)),
            "link",
            "web",
        )
        self.box.addWidget(label(say("settings.title"), "title"))
        self.box.addWidget(self._updates())
        self._part("look", self.look)
        self._part("folder", row(self.folder, choose))
        self.box.addWidget(self._filing())
        self.box.addWidget(self._places())
        self.link = LinkCard(nav.link, nav)
        self.box.addWidget(self.link)
        self._part("email", self.email, help_text=True)
        self._part("key", row(self.key, get_key), help_text=True)
        self.box.addWidget(self.cited)
        self._part("watch", self.watch, help_text=True)
        self._part("trusted", self.trusted, help_text=True)
        save = button(say("word.save"), self._save, "main", "save")
        self.box.addLayout(row(save, None))
        self.box.addWidget(
            Card(
                label(say("settings.privacy_title"), "heading"),
                label(say("settings.privacy")),
                label(say("settings.sources_title"), "heading"),
                label(say("settings.sources")),
                label(say("settings.version", n=self.vm.version), "soft"),
            )
        )
        self.box.addWidget(self._credits())
        self.box.addStretch(1)

    def _credits(self):
        """Return the card that names whose work is in the app."""
        card = Card(
            label(say("credits.title"), "heading"),
            label(say("credits.text")),
        )
        for line in raw("credits.list"):
            card.box.addWidget(label(f"\u2022  {line}"))
        card.box.addWidget(label(say("credits.ours")))
        folder = self.vm.licences
        card.box.addLayout(
            Flow(button(say("credits.licences"), lambda: open_folder(folder)))
        )
        return card

    def _filing(self):
        """Return the card about how files are named and where they stand."""
        self.filed = label("", "good")
        self.undo = button(say("filing.undo"), self._undo_order)
        self.undo.setVisible(self.vm.can_undo)
        return Card(
            label(say("filing.title"), "heading"),
            label(say("filing.text")),
            label(say("filing.example"), "quote"),
            Flow(
                button(say("filing.go"), self._order, "main", "library"),
                self.undo,
            ),
            self.filed,
        )

    def _order(self):
        """Show what would be moved, and move it if the person agrees."""
        moves = self.vm.out_of_place()
        if not moves:
            self.filed.setText(say("filing.fine"))
            return
        if FilingForm(self, self.vm.as_lines(moves)).exec():
            self.filed.setText(self.vm.put_in_order(moves))
            self.undo.setVisible(self.vm.can_undo)

    def _undo_order(self):
        """Bring the files back that were moved last."""
        self.filed.setText(self.vm.undo_order())
        self.undo.setVisible(self.vm.can_undo)

    def _places(self):
        """Return the card that says where everything is kept."""
        card = Card(
            label(say("places.title"), "heading"),
            label(say("places.text"), "soft"),
        )
        for title, text, folder in self.vm.places():
            go = button(
                say("places.open"),
                lambda f=folder: open_folder(f),
                "",
                "library",
            )
            line = row(label(title, "strong"), go)
            line.setStretch(0, 1)
            card.box.addLayout(line)
            card.box.addWidget(label(text, "soft"))
            card.box.addWidget(label(folder))
        return card

    def _updates(self):
        """Return the card for updating the app."""
        vm = self.vm
        self.news = label("", "heading")
        self.notes = label("", "soft", wide=True)
        self.notes.setTextFormat(Qt.TextFormat.MarkdownText)
        self.look_now = button(say("update.look"), vm.look, "main")
        self.get = button(say("update.get"), vm.get, "main", "download")
        self.again = button(vm.restart_words, self.nav.restart, "main")
        self.auto = QCheckBox(say("update.auto"))
        self.auto.setChecked(vm.values["look_for_updates"])
        self.auto.toggled.connect(vm.set_auto)
        vm.changed.connect(self._news)
        self._news()
        return Card(
            self.news,
            self.notes,
            Flow(self.look_now, self.get, self.again),
            self.auto,
        )

    def _news(self):
        """Show the news about updates, and the button that fits."""
        vm = self.vm
        self.news.setText(vm.title)
        self.notes.setText(vm.text)
        self.look_now.setVisible(not vm.release)
        self.get.setVisible(bool(vm.release) and not vm.installed)
        self.again.setVisible(vm.installed)
        self.look_now.setEnabled(not vm.busy)
        self.get.setEnabled(not vm.busy)

    def _part(self, name, field, help_text=False):
        """Add one setting to the page.

        Arguments:
        name -- its entry in the language file
        field -- the widget or layout to fill in
        help_text -- True if the entry has a line of help
        """
        self.box.addWidget(label(say(f"settings.{name}"), "strong"))
        if hasattr(field, "addLayout"):
            self.box.addLayout(field)
        else:
            self.box.addWidget(field)
        if help_text:
            text = say(f"settings.{name}_help")
            self.box.addWidget(label(text, "soft"))

    def refresh(self):
        """Show what can change on other pages."""
        self.cited.setChecked(self.vm.values["look_up_cited"])
        self.link.refresh()

    def _choose(self):
        """Choose the folder for PDFs."""
        path = QFileDialog.getExistingDirectory(
            self, say("settings.folder"), str(self.vm.folder.parent)
        )
        if path:
            self.folder.setText(path)

    def _save(self):
        """Save the settings."""
        self.vm.save(
            folder=self.folder.text().strip(),
            email=self.email.text().strip(),
            openalex_key=self.key.text().strip(),
            watch=self.watch.toPlainText(),
            trusted=self.trusted.toPlainText(),
        )
