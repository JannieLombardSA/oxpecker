"""VIEW: text in the document that is the same as in a source."""

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QMessageBox, QVBoxLayout

from ...model.words import say
from ...viewmodel.similar_vm import SimilarViewModel
from ..widgets import (
    SHOW,
    Card,
    Flow,
    Page,
    button,
    clear,
    label,
    more_button,
    points,
)

FINE, ONLINE, AI = "fine", "online", "ai"


class SimilarList(Page):
    """The passages, with their sources and what can be done."""

    def __init__(self, write, read):
        """Make the list.

        Arguments:
        write -- the WriteViewModel
        read -- opens a paper beside the text
        """
        super().__init__(620)
        self.vm, self.read, self.most = SimilarViewModel(write), read, SHOW
        self.go = button(say("similar.check"), self._check, "main", "find")
        self.online = button(say("similar.online"), self._look_online)
        self.halt = button(say("word.stop"), self.vm.stop)
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        self.box.setContentsMargins(14, 6, 12, 14)
        self.box.setSpacing(8)
        self.box.addWidget(label(say("similar.text")))
        self.box.addLayout(Flow(self.go, self.online, self.halt))
        self.box.addLayout(self.list)
        self.box.addStretch(1)
        self.vm.changed.connect(self.refresh)

    def _check(self):
        """Compare the document with everything on this computer."""
        self.most = SHOW
        self.vm.check()

    def _look_online(self):
        """Look online, if the person agrees that sentences are sent."""
        sure = QMessageBox.question(
            self, say("similar.online"), say("similar.online_ask")
        )
        if sure == QMessageBox.StandardButton.Yes:
            self.vm.look_online()

    def _more(self):
        """Show more passages."""
        self.most += SHOW
        self.refresh()

    def refresh(self):
        """Show the result."""
        if self.isHidden():
            return
        busy, done = self.vm.is_busy, bool(self.vm.when)
        self.go.setEnabled(not busy)
        self.online.setVisible(done)
        self.online.setEnabled(not busy)
        self.halt.setVisible(busy)
        clear(self.list)
        if self.vm.progress:
            self.list.addWidget(label(self.vm.progress, "strong"))
        if not done:
            return
        self.list.addWidget(label(self.vm.summary(), "heading"))
        self.list.addWidget(label(self.vm.about(), "soft"))
        self.list.addWidget(Card(label(say("similar.limit")), role="warn"))
        found = self.vm.ordered()
        for passage in found[: self.most]:
            self.list.addWidget(self._card(passage))
        if len(found) > self.most:
            more = more_button(len(found) - self.most, self._more)
            self.list.addWidget(more)

    def _card(self, passage):
        """Return the card of one passage.

        Arguments:
        passage -- the similarity.Passage
        """
        state = passage.state
        ai = any(s.kind == AI for s, _ in passage.sources)
        role = "good" if state == FINE and not ai else "strong"
        words = say("similar.state.ai" if ai else f"similar.state.{state}")
        card = Card(label(words, role))
        card.box.addWidget(label(passage.text, "quote"))
        names = [
            say(f"similar.in_{s.kind}", title=s.title)
            for s, _ in passage.sources[:5]
        ]
        card.box.addLayout(points(list(dict.fromkeys(names))))
        source, theirs = passage.sources[0]
        if theirs and theirs.lower() != passage.text.lower():
            card.box.addWidget(label(say("similar.theirs"), "soft"))
            card.box.addWidget(label(theirs, "quote"))
        if source.kind != ONLINE:
            see = button(
                say("card.read"),
                lambda p=source.paper: self.read(p),
                "",
                "read",
            )
            card.box.addLayout(Flow(see))
        elif source.paper["page"]:
            page = QUrl(source.paper["page"])
            see = button(
                say("card.publisher"), lambda: QDesktopServices.openUrl(page)
            )
            card.box.addLayout(Flow(see))
        return card
