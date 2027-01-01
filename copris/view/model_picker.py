"""VIEW: choosing the language model, and seeing where it runs."""

from __future__ import annotations

from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QMenu,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ..model.words import say
from ..viewmodel.pick_vm import PickViewModel
from .widgets import MenuButton, Page, button, column, label, row

AUTOMATIC = ""  # the key that lets the app choose


class ModelPicker(QWidget):
    """A small menu with the models, and a line that says where it runs."""

    def __init__(self, vm: PickViewModel) -> None:
        """Make the menu.

        Arguments:
        vm -- the PickViewModel
        """
        super().__init__()
        self.vm = vm
        self.button, self.menu = MenuButton(), QMenu(self)
        self.button.setMenu(self.menu)
        self.menu.aboutToShow.connect(self._fill)
        self.button.setToolTip(say("model.text"))
        self.where = label("", "soft")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        box.addLayout(row(self.button, None))
        box.addWidget(self.where)
        self.is_shown = False  # nothing is looked for before it is needed
        vm.changed.connect(self._draw)

    def look(self) -> None:
        """Show the model that is used now."""
        self.is_shown = True
        self._draw()

    def _draw(self) -> None:
        """Show the name of the model, and where it runs."""
        if not self.is_shown:
            return
        name = self.vm.name
        self.setVisible(bool(name))
        self.button.setText(say("model.button", name=name))
        self.button.setEnabled(self.vm.can_change)
        words, is_warning = self.vm.where()
        self.where.setText(words)
        self.where.setVisible(bool(words))
        role = "warn" if is_warning else "soft"
        if self.where.property("role") != role:
            self.where.setProperty("role", role)
            self.where.style().polish(self.where)

    def _fill(self) -> None:
        """Put the models in the menu."""
        menu, now = self.menu, self.vm.key
        menu.clear()
        menu.setToolTipsVisible(True)
        is_automatic = self.vm.is_automatic
        words = say("model.automatic")
        if is_automatic:
            words = say("model.automatic_now", name=self.vm.name)
        self._line(words, AUTOMATIC, is_automatic)
        menu.addSeparator()
        for one in self.vm.choices():
            is_on = not is_automatic and one.key == now
            self._line(one.name, one.key, is_on, self.vm.about(one))
        menu.addSeparator()
        menu.addAction(say("model.explain"), self._explain)

    def _line(self, name: str, key: str, is_on: bool, tip: str = "") -> None:
        """Put one model in the menu.

        Arguments:
        name -- what the menu shows
        key -- what is chosen with it
        is_on -- True for the one that is used now
        tip -- what the person should know about it
        """
        line = QAction(name, self.menu)
        line.setToolTip(tip)
        line.setCheckable(True)
        line.setChecked(is_on)
        line.triggered.connect(lambda: self.vm.choose(key))
        self.menu.addAction(line)

    def _explain(self) -> None:
        """Show what the models are like."""
        ModelForm(self.window(), self.vm, "model.use").exec()


class ModelForm(QDialog):
    """The models, each with a few plain words about it."""

    def __init__(
        self, parent: QWidget | None, vm: PickViewModel, words: str
    ) -> None:
        """Make the window.

        Arguments:
        parent -- the window it belongs to
        vm -- the PickViewModel
        words -- the key of what is on the main button: "model.go" before
            something is explained, "model.use" otherwise
        """
        super().__init__(parent)
        self.setObjectName("page")
        self.vm = vm
        is_asked = words == "model.go"
        title = "model.choose_title" if is_asked else "model.differences"
        self.setWindowTitle(say(title))
        page = Page(560)
        page.box.addWidget(label(say(title), "heading"))
        page.box.addWidget(label(say("model.choose_text"), "soft"))
        self.choices: dict[str, QRadioButton] = {}
        now = vm.key
        for one in vm.choices():
            pick = QRadioButton(one.name)
            pick.setChecked(one.key == now)
            pick.setAccessibleDescription(vm.about(one))
            about = label(vm.about(one), "soft")
            about.setContentsMargins(26, 0, 0, 8)
            page.box.addWidget(pick)
            page.box.addWidget(about)
            self.choices[one.key] = pick
        page.box.addStretch(1)
        self.ask = QCheckBox(say("model.every_time"))
        self.ask.setChecked(vm.asks)
        keep = button(say("word.cancel"), self.reject)
        self.go = button(say(words), self._use, "main")
        self.go.setDefault(True)
        self.setLayout(column(page, self.ask, row(None, keep, self.go)))
        self.resize(620, 460)

    def _use(self) -> None:
        """Use the model that was chosen."""
        self.vm.set_ask(self.ask.isChecked())
        for key, pick in self.choices.items():
            if pick.isChecked() and key != self.vm.key:
                self.vm.choose(key)
        self.accept()

    @staticmethod
    def agrees(parent: QWidget, vm: PickViewModel) -> bool:
        """Ask which model to use, if the person wants to be asked.

        Arguments:
        parent -- the part of the window that asks
        vm -- the PickViewModel

        Returns:
        False if the person changed his or her mind.
        """
        if not vm.must_ask:
            return True
        form = ModelForm(parent.window(), vm, "model.go")
        return form.exec() == QDialog.DialogCode.Accepted
