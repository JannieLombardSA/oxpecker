"""VIEW: what the steps of the guided review share."""

from PyQt6.QtWidgets import QInputDialog, QVBoxLayout, QWidget

from ...model.checker import short_authors
from ...model.words import say
from ..paper_card import byline, status_badges
from ..widgets import Flow, label


class Step(QWidget):
    """One step. It draws itself again when the review changes."""

    def __init__(self, vm, app, nav):
        """Make the step.

        Arguments:
        vm -- the GuidedViewModel
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__()
        self.vm, self.app, self.nav = vm, app, nav
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(10)
        self.build()

    def build(self):
        """Put the parts of the step on the page."""

    def follow(self, draw):
        """Draw a part again whenever the review changes.

        Arguments:
        draw -- the function that draws it
        """
        self.vm.changed.connect(draw)
        draw()


def paper_head(paper, authors=6):
    """Return title, authors, year and journal of a paper.

    Arguments:
    paper -- the paper dictionary
    authors -- how many authors to write out

    Returns:
    Three labels.
    """
    return (
        label(paper["title"], "heading"),
        label(short_authors(paper["authors"], authors)),
        label(byline(paper), "soft"),
    )


def warn_about(card, paper, state):
    """Put the tags of a paper on its card, such as "Retracted".

    Arguments:
    card -- the Card
    paper -- the paper dictionary
    state -- its State
    """
    card.box.addLayout(Flow(*status_badges(paper, state)))


def ask_why(parent, question):
    """Ask for a reason that goes into the record.

    Arguments:
    parent -- the window
    question -- what to ask

    Returns:
    The reason, or an empty text if the person gave none.
    """
    text, ok = QInputDialog.getMultiLineText(
        parent, say("guided.title"), question
    )
    return text.strip() if ok else ""
