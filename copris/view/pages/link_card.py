"""VIEW: the card in Settings that connects an AI assistant."""

from PyQt6.QtWidgets import QCheckBox, QWidget

from ...model.words import say
from ..hands import person_only
from ..widgets import (
    Card,
    Flow,
    button,
    column,
    fill,
    label,
    open_folder,
)

PERMISSIONS = ("see", "read", "write", "use", "delete")


class LinkCard(Card):
    """Three steps: switch it on, choose an assistant, choose what it may."""

    def __init__(self, vm, nav):
        """Make the card.

        Arguments:
        vm -- the LinkViewModel
        nav -- the main window
        """
        super().__init__()
        self.vm, self.nav = vm, nav
        person_only(self)
        self.on = QCheckBox(say("link.on"))
        self.on.setChecked(vm.is_on)
        self.on.toggled.connect(vm.switch)
        self.problem = label("", "danger")
        self.standing, self.buttons = {}, {}
        self.ticks = {}
        self.full = self._tick("full", vm.full_chosen, vm.allow_all)
        self.rest = QWidget()
        self.rest.setLayout(column(*self._assistants(), *self._permissions()))
        self.rest.layout().setContentsMargins(0, 0, 0, 0)
        library = "link.leave_test" if vm.is_test else "link.go_test"
        fill(
            self.box,
            label(say("link.title"), "heading"),
            label(say("link.text")),
            label(say("link.warning"), "warn"),
            self.on,
            self.rest,
            label(say("link.test_title"), "strong"),
            label(say("link.test_text"), "soft"),
            Flow(
                button(
                    say(library), lambda: nav.change_library(not vm.is_test)
                ),
                button(say("link.open_log"), self._open_log),
            ),
        )
        vm.changed.connect(self.refresh)
        self.refresh()

    def _tick(self, name, on, action):
        """Return a tick box for something an assistant may do.

        Arguments:
        name -- its entry in the language file
        on -- True if it is ticked
        action -- called with True or False
        """
        box = QCheckBox(say(f"link.permission.{name}"))
        box.setChecked(on)
        box.toggled.connect(action)
        return box

    def _assistants(self):
        """Return the parts of the second step."""
        parts = [label(say("link.step_assistant"), "strong")]
        for name, _ in self.vm.assistants():
            self.standing[name] = label("", "soft")
            self.buttons[name] = button("", lambda n=name: self._set_up(n))
            parts += [Flow(self.buttons[name]), self.standing[name]]
        return [*parts, self.problem]

    def _permissions(self):
        """Return the parts of the third step."""
        parts = [label(say("link.step_may"), "strong")]
        for name in PERMISSIONS:
            box = self._tick(
                name,
                self.vm.is_chosen(name),
                lambda on, n=name: self.vm.allow(n, on),
            )
            self.ticks[name] = box
            parts += [box, label(say(f"link.about.{name}"), "soft")]
        return [*parts, self.full, label(say("link.about.full"), "soft")]

    def refresh(self):
        """Show how things stand."""
        shown = [(self.on, self.vm.is_on), (self.full, self.vm.full_chosen)]
        # Full control includes the others, so they are shown as ticked too.
        shown += [
            (b, self.vm.full_chosen or self.vm.is_chosen(n))
            for n, b in self.ticks.items()
        ]
        for box, on in shown:
            box.blockSignals(True)  # only show it, do not change it
            box.setChecked(on)
            box.blockSignals(False)
        self.rest.setVisible(self.vm.is_on)
        for box in self.ticks.values():
            box.setEnabled(not self.vm.full_chosen)
        for name, how in self.vm.assistants():
            who = say(f"link.assistant.{name}")
            verb = "disconnect" if how == "on" else "connect"
            self.buttons[name].setText(say(f"link.{verb}", who=who))
            self.buttons[name].setEnabled(how != "missing")
            self.standing[name].setText(say(f"link.is_{how}.{name}"))

    def _set_up(self, name):
        """Add the app to an assistant, or take it out.

        Arguments:
        name -- the assistant
        """
        how = dict(self.vm.assistants())[name]
        self.problem.setText(self.vm.set_up(name, how != "on"))
        self.refresh()

    def _open_log(self):
        """Open the record of what was done."""
        file = self.vm.log_file
        open_folder(file if file.exists() else file.parent)
