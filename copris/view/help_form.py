"""VIEW: a short explanation of the page that is open."""

from PyQt6.QtWidgets import QDialog, QGridLayout

from ..model.words import raw, say
from .widgets import Page, button, column, label, points, row

_NAMES = 150  # pixels for the names of the keys


def keys_table():
    """Return a grid with the keys of the keyboard and what they do."""
    out = QGridLayout()
    out.setColumnMinimumWidth(0, _NAMES)
    out.setColumnStretch(1, 1)
    for i, (keys, what) in enumerate(raw("settings.keys_list")):
        out.addWidget(label(keys, "strong"), i, 0)
        out.addWidget(label(what), i, 1)
    return out


class HelpForm(QDialog):
    """What the page is for, what to do first, and the keys."""

    def __init__(self, parent, name, to_academy):
        """Make the window.

        Arguments:
        parent -- the main window
        name -- the name of the page
        to_academy -- opens the Academy
        """
        super().__init__(parent)
        self.setObjectName("page")
        title = say(f"nav.{name}")
        self.setWindowTitle(say("help.title", name=title))
        page = Page(600)
        page.box.addWidget(label(title, "heading"))
        page.box.addLayout(points(raw(f"help.{name}")))
        page.box.addWidget(label(say("settings.keys"), "heading"))
        page.box.addLayout(keys_table())
        page.box.addStretch(1)

        def learn():
            """Close this window and open the Academy."""
            self.accept()
            to_academy()

        def privacy():
            """Close this window and open the page about privacy."""
            self.accept()
            parent.do_privacy()

        go = button(say("help.academy"), learn, "", "learn")
        own = button(say("privacy.all"), privacy)
        shut = button(say("word.close"), self.accept, "main")
        shut.setDefault(True)
        self.setLayout(column(page, row(None, own, go, shut)))
        self.resize(660, 620)
