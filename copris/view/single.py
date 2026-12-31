"""VIEW: lets only one Copris run at a time.

Two copies would write in the same library and could undo each other's work.
The first copy holds a lock and listens. A second one asks it to come to the
front, and stops. The lock of a copy that crashed is not valid any more, so
nobody is ever locked out.
"""

import hashlib
import os
import signal
from pathlib import Path

from PyQt6.QtCore import QLockFile, QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QMessageBox

from ..model.words import say

WAIT = 3000  # milliseconds to wait for an answer
_TOKEN = (
    "XDG_ACTIVATION_TOKEN"  # with this, Wayland lets a window come forward
)


class Single(QObject):
    """The place of the one copy that may run."""

    called = pyqtSignal()  # somebody started the app again

    def __init__(self, folder):
        """Prepare, without taking the place yet.

        Arguments:
        folder -- where the lock is kept
        """
        super().__init__()
        self.lock = QLockFile(str(Path(folder) / "running.lock"))
        # Not "old" after some time: only if its program is gone.
        self.lock.setStaleLockTime(0)
        code = hashlib.sha256(str(folder).encode()).hexdigest()[:12]
        self.name = f"copris-{code}"
        self.server = None

    def take(self):
        """Take the place.

        Returns:
        False if another copy has it.
        """
        if not self.lock.tryLock(0):
            return False
        QLocalServer.removeServer(self.name)  # left behind after a crash
        self.server = QLocalServer(self)
        only_me = QLocalServer.SocketOption.UserAccessOption
        self.server.setSocketOptions(only_me)
        self.server.newConnection.connect(self._answer)
        self.server.listen(self.name)
        return True

    def give_up(self):
        """Leave the place, because the app closes or starts again."""
        if self.server:
            self.server.close()
            self.server = None
        self.lock.unlock()

    def _answer(self):
        """Tell the window that somebody started the app again."""
        line = self.server.nextPendingConnection()
        if not line:
            return
        line.waitForReadyRead(WAIT)
        token = bytes(line.readAll()).decode("utf-8", "replace").strip()
        if token:
            os.environ[_TOKEN] = token
        line.write(b"here")
        line.waitForBytesWritten(WAIT)
        line.disconnectFromServer()
        self.called.emit()

    def call(self):
        """Ask the copy that runs to come to the front.

        Returns:
        False if it does not answer.
        """
        line = QLocalSocket()
        line.connectToServer(self.name)
        if not line.waitForConnected(WAIT):
            return False
        line.write(f"{os.environ.get(_TOKEN, '')}\n".encode())
        line.flush()
        return line.waitForReadyRead(WAIT)

    def _end_other(self):
        """Stop a copy that hangs, if the person wants that.

        Returns:
        True if it is gone and this one has its place now.
        """
        known, number, _, _ = self.lock.getLockInfo()
        sure = QMessageBox.question(None, say("app.name"), say("single.hangs"))
        if not known or sure != QMessageBox.StandardButton.Yes:
            return False
        try:
            os.kill(number, signal.SIGTERM)
        except OSError:
            pass  # it stopped by itself in the meantime
        return self.lock.tryLock(5000) and self._again()

    def _again(self):
        """Return True if the place could be taken, now that it is free."""
        self.lock.unlock()
        return self.take()

    def may_start(self):
        """Return True if this copy may open its window."""
        if self.take():
            return True
        if self.call():
            return False
        # It may just have been closing.
        return self.take() or self._end_other()
