"""VIEW-MODEL: slow work in the background, so the window never freezes.

Work runs in lanes. The "search" lane takes one job and refuses others until
it is done. In every other lane jobs wait for each other, so someone can
press Download on five papers and go on reading.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable, Iterable
from threading import Event
from typing import Any

from PyQt6.QtCore import QDeadlineTimer, QObject, QThread, pyqtSignal

from ..model.net import NetError

Work = Callable[["Job"], Iterable[Any]]
Step = Callable[[Any], object]
End = Callable[[bool], object]

# Milliseconds that the app waits for a lane when it closes. What the model
# writes is lost anyway; a file that is being saved is not.
SHORT_WAIT, LONG_WAIT = 1500, 20000
WRITERS = ("helper", "talk", "explain")  # the lanes of the language model


class Job(QThread):
    """One piece of work in the background."""

    step = pyqtSignal(object)
    part = pyqtSignal(object)  # what there is of a step that is still busy
    said = pyqtSignal(str)
    counted = pyqtSignal(int, int)  # done, total
    failed = pyqtSignal(str)

    def __init__(self, work: Work) -> None:
        """Prepare the job.

        Arguments:
        work -- a function that takes the job and yields its results
        """
        super().__init__()
        self.work, self._ending = work, Event()

    @property
    def stop(self) -> bool:
        """Return True once the job must end. The work itself looks at it."""
        return self._ending.is_set()

    def end(self) -> None:
        """Ask the job to end soon."""
        self._ending.set()

    def run(self) -> None:
        """Do the work (called by Qt in the background)."""
        try:
            for item in self.work(self):
                self.step.emit(item)
        except (NetError, ValueError, OSError) as e:
            self.failed.emit(str(e))
        except Exception as e:  # a fault must be seen, not vanish
            self.failed.emit(f"{type(e).__name__}: {e}")


class Jobs(QObject):
    """Starts the jobs and tells the window about them."""

    busy = pyqtSignal(str, bool)  # lane, whether something is running
    said = pyqtSignal(str)
    counted = pyqtSignal(int, int)
    failed = pyqtSignal(str)

    def __init__(self) -> None:
        """Start with nothing to do."""
        super().__init__()
        self.running: dict[str, Job] = {}
        # lane -> jobs that were not started yet
        self.waiting: defaultdict[str, deque[tuple[Any, ...]]] = defaultdict(
            deque
        )
        self.is_closing = False

    def start(
        self,
        lane: str,
        work: Work,
        on_step: Step,
        on_end: End | None = None,
        on_part: Step | None = None,
    ) -> bool:
        """Start a job, or let it wait its turn.

        Arguments:
        lane -- "search", "papers", "helper", or another name
        work -- a function that takes the job and yields its results
        on_step -- called in the window's thread with each result
        on_end -- called when it is over, with True if it went well
        on_part -- called with what there is of a result so far

        Returns:
        False if the lane is busy and the job was not taken on.
        """
        if self.is_closing:
            return False
        if lane in self.running:
            if lane == "search":
                return False
            self.waiting[lane].append((work, on_step, on_end, on_part))
            return True
        self.busy.emit(lane, True)
        self._run(lane, work, on_step, on_end, on_part)
        return True

    def _run(
        self,
        lane: str,
        work: Work,
        on_step: Step,
        on_end: End | None,
        on_part: Step | None,
    ) -> None:
        """Let a job run in a lane that is free.

        Arguments:
        lane, work, on_step, on_end, on_part -- as in start()
        """
        job = Job(work)
        self.running[lane] = job
        problems: list[str] = []
        job.step.connect(on_step)
        job.failed.connect(problems.append)
        if on_part:
            job.part.connect(on_part)
        if lane == "search":
            job.said.connect(self.said)
            job.counted.connect(self.counted)
        job.finished.connect(lambda: self._ended(lane, problems, on_end))
        job.start()

    def _ended(
        self, lane: str, problems: list[str], on_end: End | None
    ) -> None:
        """Clear up after a job, and start the next one.

        Arguments:
        lane -- where it ran
        problems -- what went wrong, if anything
        on_end -- as in start()
        """
        if self.is_closing:
            return
        del self.running[lane]
        # The lane stays busy if another job waits, so nothing flickers.
        following = self.waiting[lane].popleft() if self.waiting[lane] else ()
        if following:
            self._run(lane, *following)
        else:
            self.busy.emit(lane, False)
        if problems:
            self.failed.emit("\n".join(dict.fromkeys(problems)))
        if on_end:
            on_end(not problems)

    def stop(self, lane: str = "search") -> None:
        """Stop a lane: what runs ends soon, what waits is forgotten.

        Arguments:
        lane -- where it runs
        """
        dropped = list(self.waiting[lane])
        self.waiting[lane].clear()
        if lane in self.running:
            self.running[lane].end()
        for _work, _on_step, on_end, _on_part in dropped:
            if on_end:
                on_end(False)

    def end_all(self) -> list[str]:
        """Stop everything, because the window is closing.

        Returns:
        The lanes that did not end in time. The app must then leave without
        clearing up, because Qt can't take away a thread that still runs.
        """
        self.is_closing = True
        self.waiting.clear()
        for job in self.running.values():
            job.end()
        late = []
        soon, later = QDeadlineTimer(SHORT_WAIT), QDeadlineTimer(LONG_WAIT)
        for lane, job in self.running.items():
            if not job.wait(soon if lane in WRITERS else later):
                late.append(lane)
        return late
