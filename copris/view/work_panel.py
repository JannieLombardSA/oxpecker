"""VIEW: the bar at the top that shows what the app is busy with."""

import time

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QFrame

from ..model.words import say
from .widgets import Meter, button, column, label, row


class WorkPanel(QFrame):
    """Shows progress while something runs, and nothing at other times."""

    def __init__(self, jobs):
        """Make the bar.

        Arguments:
        jobs -- the Jobs to watch
        """
        super().__init__()
        self.setObjectName("work")
        self.text = label("", "strong", wide=True)
        self.clock = label("", "soft")
        self.meter = Meter(0, 1, 0)
        stop = button(say("word.stop"), jobs.stop, "", "out")
        self.clock.setWordWrap(False)
        line = row(self.text, self.clock, stop)
        line.setStretch(0, 1)
        box = column(line, self.meter)
        box.setContentsMargins(24, 10, 24, 10)
        self.setLayout(box)
        self.began = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        jobs.busy.connect(self._busy)
        jobs.said.connect(self.text.setText)
        jobs.counted.connect(self._count)
        self.hide()

    def _busy(self, lane, on):
        """Show or hide the bar.

        Arguments:
        lane -- which lane started or stopped
        on -- True if it started
        """
        if lane != "search":
            return
        self.setVisible(on)
        if on:
            self.began = time.monotonic()
            self.meter.setRange(0, 0)  # moving stripes until we can count
            self.timer.start(1000)  # milliseconds
            self._tick()
        else:
            self.timer.stop()

    def _count(self, done, total):
        """Move the meter.

        Arguments:
        done -- how many parts are ready
        total -- how many there are
        """
        if done:
            self.meter.setRange(0, total)
            self.meter.setValue(done)

    def _tick(self):
        """Show how long it has been running."""
        s = int(time.monotonic() - self.began)
        self.clock.setText(f"{s // 60}:{s % 60:02d}")
