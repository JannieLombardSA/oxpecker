"""VIEW: the card that gets a language model, or a quicker one."""

from __future__ import annotations

from typing import Any

from PyQt6.QtWidgets import QDialog, QVBoxLayout, QWidget

from ..model.words import say
from ..viewmodel.setup_vm import SetupViewModel
from .privacy import told
from .widgets import Card, Flow, Meter, Page, button, clear, column, label, row


class ModelCard(QWidget):
    """Says what is missing and gets it. It hides itself if all is well."""

    def __init__(self, vm: SetupViewModel, is_small: bool = False) -> None:
        """Make the card.

        Arguments:
        vm -- the SetupViewModel
        is_small -- True for a place with little room: only the title, and a
            button that shows the rest in a window
        """
        super().__init__()
        self.vm, self.is_small = vm, is_small
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.shown = ""  # which card there is now
        self.get = button(say("helper.get"), vm.start, "main", "download")
        self.bar = Meter(0, 100, 0)
        self.progress = label("", "soft")
        self.hide()
        vm.changed.connect(self.look)
        vm.moved.connect(self._move)

    def look(self) -> None:
        """Show the right card, or none."""
        need = self.vm.need
        self.setVisible(bool(need))
        if need and need != self.shown:
            clear(self.box)
            self.get = button(
                say("helper.get"), self.vm.start, "main", "download"
            )
            self.bar = Meter(0, 100, 0)
            self.progress = label("", "soft")
            title = label(say(f"helper.{need}_title"), "heading")
            self.box.addWidget(
                Card(title, *self._small(), role="good")
                if self.is_small
                else Card(title, *self._whole(need), role="good")
            )
            self._move()
        self.shown = need

    def _small(self) -> list[Any]:
        """Return the parts for a place with little room."""
        see = button(say("helper.see"), self._see, "main")
        self.get = see
        return [Flow(see), self.bar, self.progress]

    def _whole(self, need: str) -> list[Any]:
        """Return everything that the person should know first.

        Arguments:
        need -- "missing" or "slow"
        """
        again = button(say("helper.have_one"), self.vm.look_again)
        return [
            label(say(f"helper.{need}_text", name=self.vm.name)),
            told("model", self.vm.line),
            Flow(self.get, again),
            self.bar,
            self.progress,
        ]

    def _see(self) -> None:
        """Show the whole card in a window of its own."""
        form = QDialog(self.window())
        form.setObjectName("page")
        form.setWindowTitle(say("model.title"))
        page, card = Page(560), ModelCard(self.vm)
        page.box.addWidget(card)
        page.box.addStretch(1)
        shut = button(say("word.close"), form.accept)
        form.setLayout(column(page, row(None, shut)))
        form.resize(620, 480)
        self.vm.ready.connect(form.accept)
        card.look()
        form.exec()
        form.deleteLater()

    def _move(self) -> None:
        """Show how far the download is."""
        self.get.setEnabled(self.is_small or not self.vm.is_running)
        self.bar.setVisible(self.vm.is_running)
        # Without a total the bar shows moving stripes.
        self.bar.setRange(0, self.vm.total)
        self.bar.setValue(self.vm.done)
        self.progress.setVisible(self.vm.has_news or not self.is_small)
        self.progress.setText(self.vm.words)
