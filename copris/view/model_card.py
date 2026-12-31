"""VIEW: the card that gets a language model, or a quicker one."""

from __future__ import annotations

from PyQt6.QtWidgets import QVBoxLayout, QWidget

from ..model.words import say
from ..viewmodel.setup_vm import SetupViewModel
from .widgets import Card, Flow, Meter, button, clear, label


class ModelCard(QWidget):
    """Says what is missing and gets it. It hides itself if all is well."""

    def __init__(self, vm: SetupViewModel) -> None:
        """Make the card.

        Arguments:
        vm -- the SetupViewModel
        """
        super().__init__()
        self.vm = vm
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
            again = button(say("helper.have_one"), self.vm.look_again)
            self.bar = Meter(0, 100, 0)
            self.progress = label("", "soft")
            self.box.addWidget(
                Card(
                    label(say(f"helper.{need}_title"), "heading"),
                    label(say(f"helper.{need}_text", name=self.vm.name)),
                    Flow(self.get, again),
                    self.bar,
                    self.progress,
                    role="good",
                )
            )
            self._move()
        self.shown = need

    def _move(self) -> None:
        """Show how far the download is."""
        self.get.setEnabled(not self.vm.is_running)
        self.bar.setVisible(self.vm.is_running)
        # Without a total the bar shows moving stripes.
        self.bar.setRange(0, self.vm.total)
        self.bar.setValue(self.vm.done)
        self.progress.setText(self.vm.words)
