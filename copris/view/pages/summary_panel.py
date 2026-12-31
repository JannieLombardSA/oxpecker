"""VIEW: the summary beside the paper."""

from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QMenu, QMessageBox, QVBoxLayout

from ...model.words import say
from ...viewmodel.summary_vm import PLAIN, QUICK
from ..prose import prose
from ..widgets import (
    Card,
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
        self.setup = QVBoxLayout()  # how to get plain words, if needed
        self.box.addLayout(self.setup)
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
        vm.news.connect(self._news)

    # ---- showing ----
    def draw(self):
        """Draw the summary."""
        clear(self.parts)
        clear(self.setup)
        self.kind.setVisible(self.vm.can_choose)
        self.again.setVisible(self.vm.can_repeat)
        if self.vm.needs_model:
            self.setup.addWidget(self._set_up())
        self.help.setText(self.vm.help())
        parts = self.vm.parts()
        for title, points in parts:
            self._add_part(title, points)
        # Only a finished summary can be used, and has something to add.
        ready = bool(parts) and all(p is not None for _, p in parts)
        for one in self.uses:
            one.setEnabled(ready)
        for text in self.vm.notes() if ready else ():
            self.parts.addWidget(label(text, "soft"))

    def _add_part(self, title, points):
        """Add the answer to one question.

        Arguments:
        title -- the question
        points -- a list of Point, or None while the model is busy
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

    # ---- plain words ----
    def _set_up(self):
        """Return the card with the one button that sets up plain words."""
        self.get = button(
            say("summary.need_button"), self.vm.set_up, "main", "download"
        )
        again = button(say("summary.have_one"), self.vm.look_for_model)
        self.progress = label("", "soft")
        self.bar = Meter(0, 100, 0)
        self._news(self.vm.need(), 0, 0, self.vm.setting_up)
        return Card(
            label(say("summary.need_title"), "heading"),
            label(say("summary.need_text")),
            row(self.get, again, None),
            self.bar,
            self.progress,
            role="good",
        )

    def _news(self, text, done, total, running):
        """Show how the set-up goes.

        Arguments:
        text -- in words
        done, total -- how much of how much; 0 if that is not known
        running -- True if it goes on
        """
        if not self.vm.needs_model:
            return  # the card is not there
        self.get.setEnabled(not running)
        self.bar.setVisible(running)
        # Without a total the bar shows moving stripes.
        self.bar.setRange(0, total)
        self.bar.setValue(done)
        self.progress.setText(text)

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
        self.nav.tell(say("summary.copied"))

    def _fill_menu(self):
        """Offer the projects to put this summary in."""
        menu = self.to_project.menu()
        menu.clear()
        self.nav.project_menu(menu, self.vm.add_to)
