"""VIEW: the panel beside the paper: summary, conversation, references."""

from PyQt6.QtWidgets import QStackedWidget, QWidget

from ...model.words import say
from ..model_card import ModelCard
from ..model_picker import ModelForm, ModelPicker
from ..widgets import Chips, column, label, row
from .cited_panel import CitedPanel
from .summary_panel import SummaryPanel
from .talk_panel import TalkPanel

SUMMARY, ASK, CITED = TABS = ("summary", "ask", "cited")


class AssistantPanel(QWidget):
    """Shows the summary, the conversation or the references."""

    def __init__(self, summary, talk, cited, nav, go_to):
        """Make the panel.

        Arguments:
        summary -- the SummaryViewModel
        talk -- the TalkViewModel
        cited -- the CitedViewModel
        nav -- the main window
        go_to -- shows a sentence in the paper
        """
        super().__init__()
        self.summary = SummaryPanel(summary, nav, go_to)
        self.talk = TalkPanel(talk, nav, go_to)
        self.cited = CitedPanel(cited, nav)
        self.tabs = Chips([(n, say(f"talk.{n}")) for n in TABS], SUMMARY)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.summary)
        self.stack.addWidget(self.talk)
        self.stack.addWidget(self.cited)
        top = row(self.tabs, None)
        top.setContentsMargins(18, 0, 12, 0)
        # Always in sight, so nobody can use the AI without knowing this.
        self.told = label(say("ai.told"), "aside")
        self.told.setContentsMargins(18, 0, 12, 0)
        self.card = ModelCard(summary.app.setup, True)
        self.card.setContentsMargins(18, 0, 12, 0)
        self.picker = ModelPicker(summary.app.picker)
        self.picker.setContentsMargins(18, 0, 12, 10)
        whole = column(top, self.told, self.card, self.stack, self.picker)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setStretch(3, 1)
        self.setLayout(whole)
        self.tabs.changed.connect(self._show)

    def _show(self, name):
        """Show one of the three.

        Arguments:
        name -- SUMMARY, ASK or CITED
        """
        self.stack.setCurrentIndex(TABS.index(name))
        self.told.setVisible(name != CITED)  # references need no AI
        self._look()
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
        self.cited.vm.open(paper, path)
        if not self.isHidden():
            self.start()

    def start(self):
        """Read the paper, and summarise it if that is what is shown.

        A question gets its answer sooner without a summary before it.
        """
        self._look()
        if self.tabs.value == SUMMARY:
            self.summary.vm.start()
        elif self.tabs.value == CITED:
            self.cited.vm.start()
        else:
            self.summary.vm.read()

    def _look(self):
        """Offer a model if there is none, or only a slow one."""
        if self.tabs.value == CITED:
            self.card.hide()
            self.picker.hide()
            return
        self.card.look()
        self.picker.look()
        self.summary.vm.app.model.warm()

    def show_references(self):
        """Go to the references."""
        if self.tabs.value != CITED:
            self.tabs.choose(CITED)

    def explain(self, text, around):
        """Explain a text that was highlighted in the paper.

        Arguments:
        text -- what was highlighted
        around -- the paragraph it stands in

        Returns:
        False if the person was asked for a model, and chose none.
        """
        if not ModelForm.agrees(self, self.summary.vm.app.picker):
            return False
        self.tabs.choose(ASK)
        self.talk.vm.explain(text, around)
        return True
