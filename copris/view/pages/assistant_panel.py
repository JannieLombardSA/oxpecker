"""VIEW: the panel beside the paper, with its summary and a conversation."""

from PyQt6.QtWidgets import QStackedWidget, QWidget

from ...model.words import say
from ..widgets import Chips, column, row
from .summary_panel import SummaryPanel
from .talk_panel import TalkPanel

SUMMARY, ASK = "summary", "ask"


class AssistantPanel(QWidget):
    """Shows either the summary or the conversation."""

    def __init__(self, summary, talk, nav, go_to):
        """Make the panel.

        Arguments:
        summary -- the SummaryViewModel
        talk -- the TalkViewModel
        nav -- the main window
        go_to -- shows a sentence in the paper
        """
        super().__init__()
        self.summary = SummaryPanel(summary, nav, go_to)
        self.talk = TalkPanel(talk, nav, go_to)
        self.tabs = Chips(
            [(n, say(f"talk.{n}")) for n in (SUMMARY, ASK)], SUMMARY
        )
        self.stack = QStackedWidget()
        self.stack.addWidget(self.summary)
        self.stack.addWidget(self.talk)
        top = row(self.tabs, None)
        top.setContentsMargins(18, 0, 12, 0)
        whole = column(top, self.stack)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setStretch(1, 1)
        self.setLayout(whole)
        self.tabs.changed.connect(self._show)

    def _show(self, name):
        """Show the summary or the conversation.

        Arguments:
        name -- SUMMARY or ASK
        """
        self.stack.setCurrentIndex(int(name == ASK))
        if name == ASK:
            self.talk.question.setFocus()
        self.start()

    def open(self, paper, path):
        """Prepare for another paper.

        Arguments:
        paper -- the paper dictionary
        path -- its PDF
        """
        self.talk.vm.open(paper)
        self.summary.vm.open(paper, path)
        if not self.isHidden():
            self.start()

    def start(self):
        """Read the paper, and summarise it if that is what is shown.

        A question gets its answer sooner without a summary before it.
        """
        if self.tabs.value == SUMMARY:
            self.summary.vm.start()
        else:
            self.summary.vm.read()

    def explain(self, text, around):
        """Explain a text that was highlighted in the paper.

        Arguments:
        text -- what was highlighted
        around -- the paragraph it stands in
        """
        self.tabs.choose(ASK)
        self.talk.vm.explain(text, around)
