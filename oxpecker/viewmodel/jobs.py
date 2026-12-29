"""VIEW-MODEL: slow work in the background, so the window never freezes.

Work runs in lanes. The "search" lane takes one job and refuses others until
it is done. In the other lanes ("papers", "helper" and "explain") jobs wait
for each other, so someone can press Download on five papers and go on
reading.
"""

from collections import defaultdict, deque

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from ..model.net import NetError


class Job(QThread):
    """One piece of work in the background."""

    step = pyqtSignal(object)
    said = pyqtSignal(str)
    counted = pyqtSignal(int, int)  # done, total
    failed = pyqtSignal(str)

    def __init__(self, work):
        """Prepare the job.

        Arguments:
        work -- a function that takes the job and yields its results
        """
        super().__init__()
        self.work, self.stop = work, False

    def run(self):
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

    def __init__(self):
        """Start with nothing to do."""
        super().__init__()
        self.running = {}
        self.waiting = defaultdict(deque)  # lane -> jobs not started

    def start(self, lane, work, on_step, on_end=None):
        """Start a job, or let it wait its turn.

        Arguments:
        lane -- "search", "papers", "helper" or "explain"
        work -- a function that takes the job and yields its results
        on_step -- called in the window's thread with each result
        on_end -- called when it is over, with True if it went well

        Returns:
        False if the lane is busy and the job was not taken on.
        """
        if lane in self.running:
            if lane == "search":
                return False
            self.waiting[lane].append((work, on_step, on_end))
            return True
        job = Job(work)
        self.running[lane] = job
        problems = []
        job.step.connect(on_step)
        job.failed.connect(problems.append)
        if lane == "search":
            job.said.connect(self.said)
            job.counted.connect(self.counted)
        job.finished.connect(lambda: self._ended(lane, problems, on_end))
        self.busy.emit(lane, True)
        job.start()
        return True

    def _ended(self, lane, problems, on_end):
        """Clear up after a job, and start the next one.

        Arguments:
        lane -- where it ran
        problems -- what went wrong, if anything
        on_end -- as in start()
        """
        del self.running[lane]
        self.busy.emit(lane, False)
        if problems:
            self.failed.emit(problems[0])
        if on_end:
            on_end(not problems)
        if self.waiting[lane] and lane not in self.running:
            self.start(lane, *self.waiting[lane].popleft())

    def stop(self, lane="search"):
        """Stop a lane: what runs ends soon, what waits is forgotten.

        Arguments:
        lane -- where it runs
        """
        self.waiting[lane].clear()
        if lane in self.running:
            self.running[lane].stop = True

    def end_all(self):
        """Stop everything, because the window is closing."""
        self.waiting.clear()
        for job in list(self.running.values()):
            job.stop = True
            job.wait(20000)  # milliseconds
