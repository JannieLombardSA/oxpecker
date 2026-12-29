"""VIEW: the few things a person can set."""

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QCheckBox, QFileDialog, QLineEdit

from ... import __version__
from ...model import websites
from ...model.system import WINDOWS
from ...model.words import say
from ..widgets import Card, Chips, Flow, Note, Page, button, label, row

KEY_PAGE = "https://openalex.org/settings/api"

# On Windows the update goes on after the app has closed.
ON = "_windows" if WINDOWS else ""


class SettingsPage(Page):
    """Every setting with one line that says what it is for."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__(780)
        self.app, self.nav = app, nav
        s = app.store.settings
        looks = [(n, say(f"settings.looks.{n}")) for n in ("light", "dark")]
        self.look = Chips(looks, s["look"])
        self.look.changed.connect(nav.set_look)
        self.folder = QLineEdit(s["folder"], placeholderText=str(app.folder))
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
        self._part("email", self.email, help_text=True)
        self._part("key", row(self.key, get_key), help_text=True)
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
                label(say("settings.version", n=__version__), "soft"),
            )
        )
        self.box.addStretch(1)

    def _updates(self):
        """Return the card for updating the app."""
        self.release = None
        self.news = label(say("update.version", n=__version__), "heading")
        self.notes = label(say("update.help"), "soft")
        self.look_now = button(say("update.look"), self._look, "main")
        self.get = button(say("update.get"), self._get, "main", "download")
        self.again = button(
            say(f"update.restart{ON}"), self.nav.restart, "main"
        )
        self.get.hide()
        self.again.hide()
        self.auto = QCheckBox(say("update.auto"))
        self.auto.setChecked(self.app.store.settings["look_for_updates"])
        self.auto.toggled.connect(
            lambda on: self.app.store.save_settings(look_for_updates=on)
        )
        self.app.update_found.connect(self._found)
        self.app.update_ready.connect(self._ready)
        self.app.jobs.busy.connect(self._busy)
        return Card(
            self.news,
            self.notes,
            Flow(self.look_now, self.get, self.again),
            self.auto,
        )

    def _look(self):
        """Look for a newer version."""
        self.notes.setText(say("update.looking"))
        self.app.look_for_update()

    def _found(self, release, asked):
        """Say whether there is a newer version.

        Arguments:
        release -- the Release, or None
        asked -- True if the person pressed the button
        """
        self.release = release
        self.get.setVisible(bool(release))
        self.look_now.setVisible(not release)
        if release:
            self.news.setText(say("update.new", n=release.version))
            self.notes.setText(release.notes or say("update.no_notes"))
        elif asked:
            self.notes.setText(say("update.newest"))

    def _get(self):
        """Download and install it."""
        self.notes.setText(say(f"update.getting{ON}"))
        self.app.update(self.release)

    def _ready(self):
        """Say that it is installed."""
        self.get.hide()
        self.again.show()
        self.news.setText(say(f"update.ready{ON}", n=self.release.version))
        self.notes.setText(say(f"update.ready_help{ON}"))

    def _busy(self, lane, on):
        """Block the buttons while an update runs.

        Arguments:
        lane -- which lane started or stopped
        on -- True if it started
        """
        if lane == "update":
            self.look_now.setEnabled(not on)
            self.get.setEnabled(not on)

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
        """Nothing on this page changes by itself."""

    def _choose(self):
        """Choose the folder for PDFs."""
        path = QFileDialog.getExistingDirectory(
            self, say("settings.folder"), str(self.app.folder.parent)
        )
        if path:
            self.folder.setText(path)

    def _save(self):
        """Save the settings."""
        self.app.store.save_settings(
            folder=self.folder.text().strip(),
            email=self.email.text().strip(),
            openalex_key=self.key.text().strip(),
            watch=self.watch.toPlainText(),
            trusted=self.trusted.toPlainText(),
        )
        websites.trust(self.trusted.toPlainText())
        self.app.try_again()
        self.app.told.emit(say("settings.saved"))
