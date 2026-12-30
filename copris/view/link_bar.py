"""VIEW: the bar that shows that an assistant can use the app."""

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QFrame

from ..model.words import say
from .hands import person_only
from .widgets import button, label, row

AT_WORK = 6000  # milliseconds that "is at work" is shown


class LinkBar(QFrame):
    """Always visible while an assistant may connect, with a Stop button."""

    def __init__(self, vm):
        """Make the bar.

        Arguments:
        vm -- the LinkViewModel
        """
        super().__init__()
        self.vm = vm
        self.setObjectName("work")
        person_only(self)
        self.text = label("", "", wide=True)
        self.stop = button(
            say("link.stop"), lambda: vm.switch(False), "", "out"
        )
        line = row(self.text, self.stop)
        line.setStretch(0, 1)
        line.setContentsMargins(24, 6, 24, 6)
        self.setLayout(line)
        self.quiet = QTimer(self, singleShot=True, interval=AT_WORK)
        self.quiet.timeout.connect(self.refresh)
        vm.changed.connect(self.refresh)
        vm.used.connect(self._at_work)
        self.refresh()

    def refresh(self):
        """Show what an assistant may do, or hide the bar."""
        test = f"{say('link.in_test')} " if self.vm.is_test else ""
        self.text.setText(test + self.vm.summary())
        self.setVisible(self.vm.is_on)

    def _at_work(self, who):
        """Show which assistant is at work.

        Arguments:
        who -- its name
        """
        test = f"{say('link.in_test')} " if self.vm.is_test else ""
        self.text.setText(test + say("link.at_work", who=who))
        self.quiet.start()
