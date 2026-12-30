"""Starts Oxpecker."""

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from .model.words import say
from .view import theme
from .view.main_window import MainWindow
from .viewmodel.app_vm import AppViewModel


def main():
    """Open the window and run until it is closed."""
    # Needed for the built-in web browser, which is only loaded when it is used
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    if sys.argv[1:2] == ["--selftest"]:
        from .selftest import run  # only needed for the build

        sys.exit(run(sys.argv[2]))
    app.setApplicationName(say("app.name"))
    app.setDesktopFileName("oxpecker")
    picture = theme.ROOT / "resources" / "oxpecker.svg"
    app.setWindowIcon(QIcon(str(picture)))
    logic = AppViewModel()
    theme.apply(app, logic.store.settings["look"])
    window = MainWindow(logic)
    window.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
