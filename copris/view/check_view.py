"""VIEW: one check on a paper. A click on it shows how it was done."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QGridLayout, QLabel, QWidget

from ..model.words import say
from .widgets import Card, Flow, badge, button, label

CLOSED, OPEN = "\u25b8", "\u25be"  # small arrows, to the right and down
NAMES = 170  # pixels for the names at the left of what a source answered


class CheckView(Card):
    """One finding: closed it is one line, open it shows everything."""

    def __init__(
        self,
        finding: Any,
        vm: Any,
        nav: Any,
        is_open: bool,
        told: Callable[[str, bool], None],
    ) -> None:
        """Make the card.

        Arguments:
        finding -- the Finding
        vm -- the PaperViewModel
        nav -- the main window, which opens the records
        is_open -- True to show everything at once
        told -- called with the title and whether it is open now
        """
        super().__init__()
        self.finding, self.vm, self.nav, self.told = finding, vm, nav, told
        self.inside: QWidget | None = None  # made when it is first needed
        self.switch = button("", self.toggle, "check")
        self.switch.setAccessibleDescription(finding.label)
        # In a narrow window the tag goes to the next line.
        self.box.addLayout(
            Flow(self.switch, badge(finding.label, vm.tone(finding)))
        )
        self._show(is_open)

    def toggle(self) -> None:
        """Open it if it is closed, and the other way round."""
        is_open = self.inside is None or self.inside.isHidden()
        self._show(is_open)
        self.told(self.finding.title, is_open)

    def _show(self, is_open: bool) -> None:
        """Show or hide what belongs to the check.

        Arguments:
        is_open -- True to show it
        """
        if is_open and self.inside is None:
            self.inside = QWidget()
            self.inside.setLayout(self._details())
            self.box.addWidget(self.inside)
        if self.inside is not None:
            self.inside.setVisible(is_open)
        arrow = OPEN if is_open else CLOSED
        self.switch.setText(f"{arrow}  {self.finding.title}")
        tip = "paper.check_hide" if is_open else "paper.check_show"
        self.switch.setToolTip(say(tip))

    def _details(self) -> QGridLayout:
        """Return what it means, and where the app looked."""
        f, out = self.finding, QGridLayout()
        out.setContentsMargins(0, 0, 0, 0)
        out.setVerticalSpacing(8)
        out.setHorizontalSpacing(12)
        out.setColumnMinimumWidth(0, NAMES)
        out.setColumnStretch(1, 1)

        def add(*parts: QWidget) -> None:
            """Put a line below the others.

            Arguments:
            parts -- one part for the whole width, or a name and its text
            """
            line = out.rowCount()
            if len(parts) == 1:
                out.addWidget(parts[0], line, 0, 1, 2)
                return
            for i, part in enumerate(parts):
                out.addWidget(part, line, i, Qt.AlignmentFlag.AlignTop)

        if f.detail:
            add(label(f.detail))
        if f.evidence:
            add(self._linked(self.vm.html(f.evidence), "quote"))
        for name in ("source", "basis", "fair"):
            text = getattr(f, name)
            if text:
                html = self.vm.html(say(f"paper.{name}") + text)
                add(self._linked(html, "soft"))
        if self.vm.may_open(f):
            add(self._link(say("paper.notice"), f.link))
        for look in self.vm.looks(f):
            add(label(look.heading, "strong"))
            for what, html in look.answer:
                add(label(what, "soft"), self._linked(html))
            if look.address and look.may_open:
                add(self._link(say("paper.raw"), look.address))
            elif look.address:
                add(label(say("look.address") + look.address, "soft"))
        return out

    def _linked(self, html: str, role: str = "") -> QLabel:
        """Return a text of which the links open in the app.

        Arguments:
        html -- the text
        role -- its look in the style file
        """
        out = label("", role)
        out.setTextFormat(Qt.TextFormat.RichText)
        out.setProperty("plain", False)
        out.setWordWrap(True)
        out.setText(html)
        out.setOpenExternalLinks(False)
        out.linkActivated.connect(self._open)
        return out

    def _link(self, words: str, address: str) -> QWidget:
        """Return a button that opens a web page in the app.

        Arguments:
        words -- what is on it
        address -- the web page
        """
        return button(words, lambda: self._open(address), "link", "web")

    def _open(self, address: str) -> None:
        """Open a web page in the app.

        Arguments:
        address -- the web page
        """
        self.nav.browse_address(address, self.finding.title)
