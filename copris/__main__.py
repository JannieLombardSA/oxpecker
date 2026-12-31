"""Starts Copris, or the program that connects it to an assistant."""

import sys

LINK, TEST, NEW_TEST = "--link", "--test", "--new-test"


def _open_window():
    """Open the window and run until it is closed."""
    # Only imported here: the connection program must start without windows.
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication

    from .model import faults, moving
    from .model.system import home_folder
    from .model.words import say
    from .view import theme
    from .view.main_window import MainWindow
    from .view.single import Single
    from .viewmodel.app_vm import (
        AppViewModel,
        documents_folder,
        open_test_library,
    )

    # Needed for the built-in web browser, which is only loaded when it is used
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    if sys.argv[1:2] == ["--selftest"]:
        from .selftest import run  # only needed for the build

        sys.exit(run(sys.argv[2]))
    app.setApplicationName(say("app.name"))
    app.setDesktopFileName("copris")
    picture = theme.ROOT / "resources" / "copris.svg"
    app.setWindowIcon(QIcon(str(picture)))
    single = Single(home_folder("XDG_CONFIG_HOME", ".config"))
    if not single.may_start():
        return  # the window that is open came to the front
    moving.bring_over(documents_folder())
    if TEST in sys.argv or NEW_TEST in sys.argv:
        logic = open_test_library(NEW_TEST in sys.argv)
    else:
        logic = AppViewModel()
    theme.apply(app, logic.store.settings["look"])
    window = MainWindow(logic)
    window.leaving.connect(single.give_up)
    single.called.connect(window.come_forward)
    record = faults.watch(logic.store.data)
    sys.excepthook = window.fault  # or Qt would close the app at once
    window.showMaximized()
    code = app.exec()
    record.close()
    single.give_up()
    sys.exit(code)


def main():
    """Do what the command line asks for."""
    if sys.argv[1:2] == [LINK]:
        from .model.link_relay import run

        run(sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        _open_window()


if __name__ == "__main__":
    main()
