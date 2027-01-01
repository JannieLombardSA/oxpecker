"""VIEW: the few things a person can set."""

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QWidget,
)

from ...model.words import raw, say
from ...viewmodel.settings_vm import SettingsViewModel
from .. import privacy
from ..help_form import keys_table
from ..model_card import ModelCard
from ..model_picker import ModelPicker
from ..place import Place
from ..removing import delete
from ..widgets import (
    FORM,
    Card,
    Chips,
    Flow,
    Fold,
    Meter,
    Note,
    Page,
    button,
    column,
    label,
    named,
    notes_label,
    open_folder,
    points,
    row,
)
from .filing_form import FilingForm
from .link_card import LinkCard

KEY_PAGE = "https://openalex.org/settings/api"


class SettingsPage(Place, Page):
    """The settings in six parts, one of which is shown at a time."""

    keeps_itself = True

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__(FORM)
        self.nav, self.vm = nav, SettingsViewModel(app)
        self.link = LinkCard(nav.link, nav)
        makers = {
            "general": self._general,
            "files": self._files,
            "search": self._searching,
            "assistant": self._assistant,
            "privacy": self._privacy,
            "about": self._about,
        }
        self.parts = {}
        self.tabs = Chips(
            [(n, say(f"settings.part.{n}")) for n in makers], "general"
        )
        self.tabs.changed.connect(self.open)
        self.box.addWidget(label(say("settings.title"), "title"))
        self.box.addWidget(self.tabs)
        for name, make in makers.items():
            part = QWidget()
            part.setLayout(column(*make()))
            part.layout().setContentsMargins(0, 0, 0, 0)
            part.layout().setSpacing(14)
            self.parts[name] = part
            self.box.addWidget(part)
        self.box.addStretch(1)
        self.open("general")

    def open(self, name):
        """Show one part of the settings.

        Arguments:
        name -- such as "general" or "privacy"
        """
        self.tabs.show_chosen(name)
        for one, part in self.parts.items():
            part.setVisible(one == name)
        if name == "assistant":
            self._look_for_models()
        self.top()

    def _look_for_models(self):
        """Show the language model. Looking for one can take a moment."""
        self.picker.look()
        self.no_model.look()

    # ---- for the bars at the top ----
    def spot(self):
        """Return the part that is shown."""
        return self.tabs.value, self.tabs.value

    def go_to(self, load):
        """Show a part again.

        Arguments:
        load -- its name, or None for the first one

        Returns:
        True.
        """
        self.open(load or "general")
        return True

    def path(self):
        """Return the name of the part."""
        return [(say(f"settings.part.{self.tabs.value}"), None)]

    def _typed(self):
        """Return what is in the fields now, by the name of the setting."""
        return {
            "email": self.email.text().strip(),
            "openalex_key": self.key.text().strip(),
            "watch": self.watch.toPlainText(),
            "trusted": self.trusted.toPlainText(),
        }

    def _is_kept(self):
        """Return True if nothing was typed that is not saved."""
        known = self.vm.values
        return all(known[n] == v for n, v in self._typed().items())

    def unsaved(self):
        """Return what is typed, to see whether someone is still typing."""
        return self._typed()

    def saved_state(self):
        """Return whether everything is saved."""
        return say("bar.state" if self._is_kept() else "bar.not_yet")

    def keep(self):
        """Save what was typed."""
        if not self._is_kept():
            self._save()

    def put_in_order(self):
        """Put every file in its fixed place, after showing a list."""
        self._order()

    # ---- general ----
    def _general(self):
        """Return the cards about the version, the look and the keyboard."""
        looks = [(n, say(f"settings.looks.{n}")) for n in ("light", "dark")]
        self.look = Chips(looks, self.vm.values["look"])
        self.look.changed.connect(self.nav.set_look)
        keys = Card(label(say("settings.keys"), "heading"))
        keys.box.addLayout(keys_table())
        return [
            self._updates(),
            Card(
                label(say("settings.look"), "heading"),
                label(say("settings.look_help"), "soft"),
                self.look,
            ),
            keys,
        ]

    # ---- files ----
    def _files(self):
        """Return the cards about where files are."""
        self.folder = QLineEdit(
            self.vm.values["folder"], placeholderText=str(self.vm.folder)
        )
        self.folder.setAccessibleName(say("settings.folder"))
        self.folder.editingFinished.connect(self._save_folder)
        choose = button(say("settings.choose"), self._choose, "", "library")
        return [
            Card(
                label(say("settings.folder"), "heading"),
                label(say("settings.folder_help"), "soft"),
                row(self.folder, choose),
            ),
            self._filing(),
            self._places(),
        ]

    # ---- searching ----
    def _searching(self):
        """Return the cards about the services and the websites."""
        s = self.vm.values
        self.email, self.key = QLineEdit(s["email"]), QLineEdit()
        self.key.setText(s["openalex_key"])
        self.key.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.watch, self.trusted = Note(s["watch"]), Note(s["trusted"])
        self.cited = QCheckBox(say("settings.cited"))
        self.cited.setChecked(s["look_up_cited"])
        self.cited.toggled.connect(self.vm.set_cited)
        get_key = button(
            say("settings.key_link"),
            lambda: QDesktopServices.openUrl(QUrl(KEY_PAGE)),
            "link",
            "web",
        )
        return [
            Card(
                label(say("settings.services"), "heading"),
                self._field("email", self.email),
                self._field("key", self.key),
                Flow(get_key),
            ),
            Card(
                label(say("settings.lists"), "heading"),
                self._field("trusted", self.trusted),
                self._field("watch", self.watch),
            ),
            Card(
                label(say("settings.cited_title"), "heading"),
                self.cited,
                label(say("settings.cited_help"), "soft"),
            ),
        ]

    @staticmethod
    def _field(name, field):
        """Return a field with its name and one line of help.

        Arguments:
        name -- its entry in the language file
        field -- the widget to fill in
        """
        words, text = say(f"settings.{name}"), say(f"settings.{name}_help")
        return named(words, field, text)

    # ---- about ----
    def _about(self):
        """Return the cards about the sources and the makers."""
        return [
            Card(
                label(say("settings.sources_title"), "heading"),
                label(say("settings.sources")),
            ),
            self._credits(),
            self._faults(),
        ]

    def _faults(self):
        """Return the card about what went wrong in the app."""
        self.record = button(
            say("fault.open"), lambda: open_folder(self.vm.faults), "", "file"
        )
        self.none = label(say("fault.none"), "soft")
        return Card(
            label(say("fault.title"), "heading"),
            label(say("fault.text"), "soft"),
            self.none,
            Flow(self.record),
        )

    def _credits(self):
        """Return the card that names whose work is in the app."""
        card = Card(
            label(say("credits.title"), "heading"),
            label(say("credits.text")),
        )
        card.box.addLayout(points(raw("credits.list")))
        card.box.addWidget(label(say("credits.ours")))
        folder = self.vm.licences
        card.box.addLayout(
            Flow(button(say("credits.licences"), lambda: open_folder(folder)))
        )
        return card

    # ---- privacy ----
    def _privacy(self):
        """Return the cards about what is kept, and what is sent."""
        self.cleared = label("", "good")
        clear_it = button(say("privacy.cookies_go"), self._clear_cookies)
        cookies = Card(
            label(say("privacy.cookies_title"), "heading"),
            label(say("privacy.cookies")),
            Flow(clear_it),
            self.cleared,
        )
        return [*privacy.cards(), cookies]

    def _clear_cookies(self):
        """Forget what websites left behind."""
        self.nav.pages["browser"].clear_cookies()
        self.cleared.setText(say("privacy.cookies_done"))

    # ---- AI ----
    def _assistant(self):
        """Return the cards about the model, the record and assistants."""
        self.picker = ModelPicker(self.vm.app.picker)
        self.ask_model = QCheckBox(say("model.every_time_explain"))
        self.ask_model.setChecked(self.vm.app.picker.asks)
        self.ask_model.toggled.connect(self.vm.app.picker.set_ask)
        self.no_model = ModelCard(self.vm.app.setup)
        model = Card(
            label(say("model.title"), "heading"),
            label(say("model.text")),
            self.picker,
            self.ask_model,
        )
        return [model, self.no_model, self._ai_record(), self.link]

    def _ai_record(self):
        """Return the card about the record of the use of AI."""
        self.ai_count = label(self.vm.ai_summary(), "strong")
        self.ai_saved = label("", "good")
        self.ai_save = button(say("ai.save"), self._save_ai, "", "download")
        self.ai_delete = button(say("ai.delete"), self._delete_ai)
        return Card(
            label(say("ai.title"), "heading"),
            label(say("ai.text")),
            self.ai_count,
            Flow(self.ai_save, self.ai_delete),
            self.ai_saved,
        )

    def _delete_ai(self):
        """Delete the record of the use of AI, if the person agrees."""
        removal = self.vm.ai_removal()
        if delete(self, removal):
            self.ai_saved.setText("")
            self.refresh()
        else:
            self.vm.keep_ai(removal)

    def _save_ai(self):
        """Save the record of the use of AI as a table."""
        path, _ = QFileDialog.getSaveFileName(
            self, say("ai.title"), self.vm.ai_place(), say("ai.table")
        )
        if not path:
            return
        try:
            self.ai_saved.setText(self.vm.save_ai(path))
        except OSError as e:
            QMessageBox.warning(self, say("app.name"), str(e))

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
                "project",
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
        self.notes, self.all = notes_label(), notes_label()
        self.more = Fold(say("update.more"), say("update.less"), self.all)
        self.far = Meter(0, 1, 0)
        self.look_now = button(say("update.look"), vm.look, "", "find")
        self.get = button(say("update.get"), vm.get, "main", "download")
        self.again = button(vm.restart_words, self.nav.restart, "main")
        self.auto = QCheckBox(say("update.auto"))
        self.auto.setChecked(bool(vm.values["may_look"]))
        self.auto.toggled.connect(vm.set_auto)
        vm.changed.connect(self._news)
        self._news()
        return Card(
            self.news,
            self.notes,
            self.far,
            self.more,
            Flow(self.look_now, self.get, self.again),
            self.auto,
            privacy.told("update"),
        )

    def _news(self):
        """Show the news about updates, and the button that fits."""
        vm = self.vm
        self.news.setText(vm.title)
        self.notes.setText(vm.text)
        self.all.setText(vm.all_notes)
        self.more.setVisible(bool(vm.all_notes) and not vm.busy)
        self.far.setVisible(vm.far is not None)
        if vm.far:
            done, of = vm.far
            self.far.setRange(0, of)
            self.far.setValue(done)
        self.get.setText(vm.get_words)
        self.look_now.setVisible(not vm.release)
        ready = bool(vm.release) and not vm.installed and not vm.busy
        self.get.setVisible(ready)
        self.again.setVisible(vm.installed)
        self.look_now.setEnabled(not vm.busy)
        self.get.setEnabled(not vm.busy)

    def refresh(self):
        """Show what can change on other pages."""
        self.cited.setChecked(self.vm.values["look_up_cited"])
        self.link.refresh()
        self.ai_count.setText(self.vm.ai_summary())
        for one in (self.ai_save, self.ai_delete):
            one.setEnabled(self.vm.has_ai_record)
        self.auto.setChecked(bool(self.vm.values["may_look"]))
        self.ask_model.setChecked(self.vm.app.picker.asks)
        if self.tabs.value == "assistant":
            self._look_for_models()
        self.record.setVisible(bool(self.vm.faults))
        self.none.setVisible(not self.vm.faults)

    def _choose(self):
        """Choose the folder for PDFs."""
        path = QFileDialog.getExistingDirectory(
            self, say("settings.folder"), str(self.vm.folder.parent)
        )
        if path:
            self.folder.setText(path)
            self._save_folder()

    def _save_folder(self):
        """Use another folder for PDFs, if it was changed."""
        folder = self.folder.text().strip()
        if folder != self.vm.values["folder"]:
            self.vm.save(folder=folder)

    def _save(self):
        """Save what was typed about the services and the websites."""
        self.vm.save(**self._typed())
