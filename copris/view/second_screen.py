"""VIEW: shows a part of the app on a second screen.

The choice is remembered for each screen. The part goes back to its place in
the window when the screen is taken away, and returns to the screen when it is
connected again. Nothing in it is loaded again on the way.
"""

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from ..model.words import say


def name_of(screen):
    """Return a name by which a screen is known the next time.

    Arguments:
    screen -- the QScreen
    """
    parts = (screen.manufacturer(), screen.model(), screen.serialNumber())
    return " ".join(p for p in parts if p) or screen.name()


class _Window(QWidget):
    """The window on the other screen."""

    closed = pyqtSignal()

    def __init__(self):
        """Make an empty window."""
        super().__init__()
        self.setObjectName("page")
        self.setWindowTitle(say("app.name"))
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(10, 10, 10, 10)

    def closeEvent(self, event):
        """Bring the part back instead (called by Qt).

        Arguments:
        event -- the wish to close
        """
        event.ignore()
        self.closed.emit()


class SecondScreen(QObject):
    """Moves one widget between the window and another screen."""

    changed = pyqtSignal()  # it moved, or a screen came or went

    def __init__(self, part, home, choice):
        """Prepare.

        Arguments:
        part -- the widget to move
        home -- the layout in the window where it belongs
        choice -- an object whose "screens" are the names of the screens to
            use; a new list is remembered
        """
        super().__init__(part)
        self.part, self.home = part, home
        self.choice = choice
        self.window, self.screen = None, None
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._added)
        app.screenRemoved.connect(self._removed)

    def other(self):
        """Return a screen on which the main window is not, or None."""
        here = self.home.parentWidget().window().screen()
        return next(
            (s for s in QGuiApplication.screens() if s is not here), None
        )

    @property
    def is_out(self):
        """Return True if the part is on the other screen."""
        return self.window is not None

    def start(self):
        """Go to the other screen if the person chose that before."""
        screen = self.other()
        if (
            screen
            and not self.is_out
            and name_of(screen) in self.choice.screens
        ):
            self._go(screen)

    def switch(self):
        """Go to the other screen, or come back, and remember the choice."""
        if self.is_out:
            now = name_of(self.screen)
            self.choice.screens = [n for n in self.choice.screens if n != now]
            self.come_back()
            return
        screen = self.other()
        if screen:
            self.choice.screens = [*self.choice.screens, name_of(screen)]
            self._go(screen)

    def _go(self, screen):
        """Show the part on another screen.

        Arguments:
        screen -- the QScreen
        """
        self.window, self.screen = _Window(), screen
        self.window.closed.connect(self.switch)
        self.window.box.addWidget(self.part)
        self.window.setScreen(screen)
        self.window.setGeometry(screen.availableGeometry())
        if QGuiApplication.platformName().startswith("wayland"):
            # There an app can't choose the place of an ordinary window. Only
            # a window that fills the screen can ask for a certain screen.
            self.window.showFullScreen()
        else:
            self.window.setWindowState(Qt.WindowState.WindowMaximized)
            self.window.show()
        self.part.show()
        self.changed.emit()

    def come_back(self):
        """Put the part back in the window."""
        if not self.is_out:
            return
        self.home.addWidget(self.part, 1)
        self.part.show()
        self.window.hide()
        self.window.deleteLater()
        self.window = self.screen = None
        self.changed.emit()

    def _added(self, _screen):
        """Use a screen that was just connected (called by Qt).

        Arguments:
        _screen -- the QScreen
        """
        if self.part.isVisibleTo(self.home.parentWidget()):
            self.start()
        self.changed.emit()

    def _removed(self, screen):
        """Come back from a screen that is gone (called by Qt).

        Arguments:
        screen -- the QScreen
        """
        if screen is self.screen:
            self.come_back()
        self.changed.emit()
