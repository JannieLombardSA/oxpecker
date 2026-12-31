"""VIEW: the summary beside the paper."""

from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QMenu, QMessageBox, QVBoxLayout

from ...model.words import say
from ...viewmodel.summary_vm import PLAIN, QUICK
from ..prose import prose
from ..widgets import (
    Chips,
    Flow,
    MenuButton,
    Meter,
    Page,
    button,
    clear,
    label,
    row,
)


class SummaryPanel(Page):
    """What is it about, what did they do, find and say."""

    def __init__(self, vm, nav, go_to):
        """Make the panel.

        Arguments:
        vm -- the SummaryViewModel
        nav -- the main window
        go_to -- shows a sentence in the paper
        """
        super().__init__(760)
        self.vm, self.nav, self.go_to = vm, nav, go_to
        self.kind = Chips(
            [(QUICK, say("summary.quick")), (PLAIN, say("summary.plain"))],
            vm.kind,
        )
        self.help = label("", "soft")
        self.parts = QVBoxLayout()
        self.parts.setSpacing(12)
        self.to_project = MenuButton(say("project.add"))
        self.to_project.setMenu(QMenu(self))
        self.to_project.menu().aboutToShow.connect(self._fill_menu)
        self.box.setContentsMargins(18, 6, 12, 18)
        self.box.addWidget(self.kind)
        self.box.addWidget(self.help)
        self.box.addLayout(self.parts)
        self.again = button(say("summary.again"), self._again)
        self.uses = (
            button(say("summary.copy"), self._copy),
            button(say("summary.save"), vm.add_to_notes, "", "save"),
            self.to_project,
        )
        self.box.addLayout(Flow(*self.uses, self.again))
        self.box.addStretch(1)
        self.kind.changed.connect(vm.set_kind)
        vm.changed.connect(self.draw)

    # ---- showing ----
    def draw(self):
        """Draw the summary."""
        clear(self.parts)
        self.kind.setVisible(self.vm.can_choose)
        self.again.setVisible(self.vm.can_repeat)
        self.help.setText(self.vm.help())
        parts = self.vm.parts()
        for title, points, busy in parts:
            self._add_part(title, points, busy)
        # Only a finished summary can be used, and has something to add.
        ready = bool(parts) and not any(busy for *_, busy in parts)
        for one in self.uses:
            one.setEnabled(ready)
        for text in self.vm.notes() if ready else ():
            self.parts.addWidget(label(text, "soft"))

    def _add_part(self, title, points, busy):
        """Add the answer to one question.

        Arguments:
        title -- the question
        points -- a list of Point, or None if there are none yet
        busy -- True while the model is still writing them
        """
        self.parts.addWidget(label(title, "heading"))
        if points is None:
            meter = Meter(0, 1, 60)
            meter.setRange(0, 0)  # moving stripes: the time is not known
            text = label(say("summary.working"), "soft")
            self.parts.addLayout(row(meter, text, None))
        elif not points:
            self.parts.addWidget(label(say("summary.nothing"), "soft"))
        else:
            self.parts.addWidget(prose(points, self.go_to))
            if busy:
                self.parts.addWidget(label(say("talk.more"), "soft"))

    # ---- keeping it ----
    def _again(self):
        """Make another summary, if the person has the time for it."""
        sure = QMessageBox.question(
            self, say("summary.again"), say("summary.again_ask")
        )
        if sure == QMessageBox.StandardButton.Yes:
            self.vm.again()

    def _copy(self):
        """Copy the summary, to paste it elsewhere."""
        QGuiApplication.clipboard().setText(self.vm.as_text())
        self.nav.tell(self.vm.copied())

    def _fill_menu(self):
        """Offer the projects to put this summary in."""
        menu = self.to_project.menu()
        menu.clear()
        self.nav.project_menu(menu, self.vm.add_to)
