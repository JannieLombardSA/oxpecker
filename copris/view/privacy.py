"""VIEW: what leaves this computer, told where it happens and as a whole."""

from __future__ import annotations

from typing import Any

from PyQt6.QtWidgets import QDialog, QVBoxLayout, QWidget

from ..model.words import raw, say
from .widgets import Card, Page, button, column, label, points, row

# In the order of the list on the page Privacy
STEPS = (
    "search",
    "check",
    "cited",
    "pdf",
    "similar",
    "web",
    "model",
    "update",
    "link",
)


def told(name: str, line: str = "") -> QVBoxLayout:
    """Return the line that says what a step sends, before it is done.

    Arguments:
    name -- the step, one of STEPS
    line -- the entry with its words, if that has another name

    Returns:
    A column with the line, and a button that shows exactly what is sent.
    """
    words = label(say(f"privacy.line.{line or name}"), "soft")
    more = button(say("privacy.more"), lambda: _show(words, name), "link")
    out = column(words, row(more, None))
    out.setSpacing(2)
    return out


def _show(part: QWidget, name: str) -> None:
    """Show what a step sends.

    Arguments:
    part -- the part of the window that asks
    name -- the step
    """
    SentForm(part.window(), name).exec()


def _sent(name: str) -> list[QWidget]:
    """Return who gets what in a step, as texts.

    Arguments:
    name -- the step
    """
    out = []
    for who, what in raw(f"privacy.sent.{name}"):
        out.append(label(say("privacy.to", who=who), "strong"))
        out.append(label(what))
    return out


class SentForm(QDialog):
    """Who gets what in one step."""

    def __init__(self, parent: Any, name: str) -> None:
        """Make the window.

        Arguments:
        parent -- the window that asks
        name -- the step
        """
        super().__init__(parent)
        self.setObjectName("page")
        title = say("privacy.sent_title", name=say(f"privacy.name.{name}"))
        self.setWindowTitle(title)
        page = Page(560)
        page.box.addWidget(label(title, "heading"))
        for text in _sent(name):
            page.box.addWidget(text)
        page.box.addWidget(label(say("privacy.nothing_else"), "strong"))
        page.box.addWidget(label(say("privacy.ip"), "soft"))
        page.box.addStretch(1)

        def everything() -> None:
            """Close this window and open the page about privacy."""
            self.accept()
            main = parent
            while main and not hasattr(main, "do_privacy"):
                if isinstance(main, QDialog):
                    main.accept()  # it stands before the page
                main = main.parentWidget()
            if main:
                main.do_privacy()

        go = button(say("privacy.all"), everything)
        shut = button(say("word.close"), self.accept, "main")
        shut.setDefault(True)
        self.setLayout(column(page, row(None, go, shut)))
        self.resize(620, 440)


def cards() -> list[Card]:
    """Return the cards of the page about privacy."""

    def listed(name: str) -> Card:
        """Return a card with a list.

        Arguments:
        name -- its entry in the language file
        """
        card = Card(label(say(f"privacy.{name}_title"), "heading"))
        card.box.addLayout(points(raw(f"privacy.{name}")))
        return card

    leaves = Card(
        label(say("privacy.leaves_title"), "heading"),
        label(say("privacy.leaves_text")),
    )
    for name in STEPS:
        words = say(f"privacy.name.{name}")
        leaves.box.addWidget(label(words[0].upper() + words[1:], "strong"))
        for who, what in raw(f"privacy.sent.{name}"):
            leaves.box.addWidget(label(f"{who}: {what}"))
    leaves.box.addWidget(label(say("privacy.ip"), "soft"))
    return [
        listed("short"),
        leaves,
        listed("kept"),
        listed("ai"),
        listed("train"),
        listed("delete"),
    ]
