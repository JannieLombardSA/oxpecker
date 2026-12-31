"""Starts Copris, or the program that connects it to an assistant."""

from __future__ import annotations

import argparse
import os
import sys

BROKEN = 70  # what the system hears if a job could not be ended in time


def _arguments(given: list[str]) -> argparse.Namespace:
    """Read the command line.

    Arguments:
    given -- what stands behind the name of the program

    Returns:
    What was asked, with a value for each option.
    """
    reader = argparse.ArgumentParser(prog="copris")
    reader.add_argument(
        "--link",
        nargs="?",
        const="",
        metavar="FOLDER",
        help="connect an assistant, without a window",
    )
    reader.add_argument(
        "--test", action="store_true", help="open the test library"
    )
    reader.add_argument(
        "--new-test", action="store_true", help="make the test library again"
    )
    reader.add_argument(
        "--selftest", metavar="FILE", help="check this copy, for the build"
    )
    # Qt has options of its own, which it reads itself.
    return reader.parse_known_args(given)[0]


def _open_window(asked: argparse.Namespace) -> int:
    """Open the window and run until it is closed.

    Arguments:
    asked -- from _arguments()

    Returns:
    The number that tells the system how it went; 0 is well.
    """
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
    if asked.selftest:
        from .selftest import run  # only needed for the build

        return run(asked.selftest)
    app.setApplicationName(say("app.name"))
    app.setDesktopFileName("copris")
    picture = theme.ROOT / "resources" / "copris.svg"
    app.setWindowIcon(QIcon(str(picture)))
    # Before the lock: Windows gives no new name to a folder with an open file.
    moving.bring_over(documents_folder())
    single = Single(home_folder("XDG_CONFIG_HOME", ".config"))
    if not single.may_start():
        return 0  # the window that is open came to the front
    usual = sys.excepthook
    record = None
    try:
        if asked.test or asked.new_test:
            logic = open_test_library(asked.new_test)
        else:
            logic = AppViewModel()
        theme.apply(app, logic.look_name)
        window = MainWindow(logic)
        window.leaving.connect(single.give_up)
        single.called.connect(window.come_forward)
        record = faults.watch(logic.store.data)
        sys.excepthook = window.fault  # or Qt would close the app at once
        window.showMaximized()
        code = app.exec()
    finally:
        sys.excepthook = usual
        if record:
            record.close()
        single.give_up()
    if not window.is_clean:
        # A job still runs. Taking Qt apart around it would be a crash.
        sys.stdout.flush()
        os._exit(code or BROKEN)
    return code


def main(given: list[str] | None = None) -> int:
    """Do what the command line asks for.

    Arguments:
    given -- the command line, or None for that of this program

    Returns:
    The number that tells the system how it went; 0 is well.
    """
    asked = _arguments(sys.argv[1:] if given is None else given)
    if asked.link is not None:
        from .model.link_relay import run

        run(asked.link or None)
        return 0
    return _open_window(asked)


if __name__ == "__main__":
    sys.exit(main())
