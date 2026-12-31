"""VIEW: everything about one paper on one page."""

from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QMenu,
    QVBoxLayout,
)

from ...model.words import raw, say
from ...viewmodel import paper_vm
from ...viewmodel.paper_vm import PaperViewModel
from ..paper_card import action_buttons, badges
from ..printing import write_pdf
from ..widgets import (
    Card,
    Flow,
    Fold,
    MenuButton,
    Note,
    Page,
    badge,
    button,
    clear,
    column,
    label,
    row,
    turn,
)

WIDE = 1100  # pixels; from here on there is room for two columns


def finding_view(finding, vm, nav):
    """Show one finding with everything needed to verify it.

    Arguments:
    finding -- a Finding
    vm -- the PaperViewModel
    nav -- the main window, which opens the record

    Returns:
    A Card.
    """
    f = finding
    out = Card(row(badge(f.label, vm.tone(f)), None), label(f.title, "strong"))
    if f.detail:
        out.box.addWidget(label(f.detail))
    if f.evidence:
        out.box.addWidget(label(f.evidence, "quote"))
    for name in ("source", "basis", "fair"):
        value = getattr(f, name)
        if value:
            out.box.addWidget(label(say(f"paper.{name}") + value, "soft"))
    if vm.may_open(f):
        out.box.addLayout(
            row(
                button(
                    say("paper.notice"),
                    lambda: nav.browse_address(f.link, f.title),
                    "link",
                    "web",
                ),
                None,
            )
        )
    return out


class PaperPage(Page):
    """Title, buttons, "Can I trust it?", summary and own opinion."""

    def __init__(self, app, nav):
        """Make the page.

        Arguments:
        app -- the AppViewModel
        nav -- the main window
        """
        super().__init__(1500)
        self.app, self.nav = app, nav
        self.vm = PaperViewModel(app, nav.projects)
        self.unfolded = False  # True while every check is shown
        self.head, self.trust = QVBoxLayout(), QVBoxLayout()
        self.rest = QVBoxLayout()
        for part in (self.head, self.trust, self.rest):
            part.setSpacing(10)
        self.box.addLayout(self.head)
        self.columns = row(column(self.trust, None), column(self.rest, None))
        self.columns.setSpacing(32)
        for i in (0, 1):
            self.columns.setStretch(i, 1)
        self.box.addLayout(self.columns)
        self.box.addStretch(1)
        self.vm.changed.connect(self._news)

    def resizeEvent(self, event):
        """Use two columns in a wide window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        turn(self.columns, self.width() < WIDE)

    def _news(self):
        """Draw the changing parts again."""
        self._draw_head()
        self._draw_trust()

    def open(self, paper):
        """Show a paper, and check it if that was not done before.

        Arguments:
        paper -- the paper dictionary
        """
        self.vm.open(paper)
        self.unfolded = False
        self._draw_head()
        self._draw_trust()
        self._draw_rest()
        self.top()
        self.vm.check()

    def _draw_head(self):
        """Draw the title and the buttons."""
        clear(self.head)
        p, state = self.vm.paper, self.vm.state
        self.head.addWidget(label(p["title"], "title"))
        self.head.addWidget(label(paper_vm.authors(p, 12), "names"))
        self.head.addWidget(label(self.vm.about(), "soft"))
        self.head.addLayout(Flow(*badges(paper_vm.tags(p, state))))
        buttons = action_buttons(self, self.app, self.nav, p, state)
        add = MenuButton(say("project.add"))
        add.setMenu(QMenu(add))
        self.nav.project_menu(add.menu(), self.vm.add_to)
        buttons.append(add)
        self.head.addLayout(Flow(*buttons))
        if state.message:
            role = "good" if state.pdf else "warn"
            self.head.addWidget(label(state.message, role))

    def _draw_trust(self):
        """Draw the answer to "Can I trust it?"."""
        clear(self.trust)
        self.trust.addWidget(label(say("paper.sound"), "heading"))
        verdict = self.vm.verdict()
        if not verdict:
            self.trust.addWidget(Card(label(say("paper.checking"), "soft")))
            return
        headline, why, checked, role = verdict
        self.trust.addWidget(
            Card(
                label(headline, "heading"),
                label(why),
                label(checked, "soft"),
                role=role,
            )
        )
        buttons = [
            button(
                say("paper.check_again"),
                lambda: self.vm.check(True),
            ),
            button(say("paper.report"), self._save_report, "", "file"),
        ]
        if self.vm.paper["doi"]:
            buttons.append(button(say("paper.pubpeer"), self._pubpeer))
        self.trust.addLayout(Flow(*buttons))
        # Problems are shown at once. The rest is folded.
        bad, rest = self.vm.findings()
        for f in bad:
            self.trust.addWidget(finding_view(f, self.vm, self.nav))
        findings = [finding_view(f, self.vm, self.nav) for f in rest]
        checks = Fold(say("paper.details"), say("paper.no_details"), *findings)
        if self.unfolded:  # as the person left it
            checks.toggle()
        checks.switch.clicked.connect(self._fold)
        self.trust.addWidget(checks)

    def _fold(self):
        """Remember whether every check is shown."""
        self.unfolded = not self.unfolded

    def _draw_rest(self):
        """Draw the summary and the person's own opinion."""
        clear(self.rest)
        p = self.vm.paper
        text = p["abstract"] or say("paper.no_abstract")
        self.rest.addWidget(label(say("paper.abstract"), "heading"))
        self.rest.addWidget(label(text))
        if p.get("reasons"):
            why = say("paper.match")
            lines = [label(r) for r in p["reasons"]]
            lines.append(label(say("match.explain"), "soft"))
            self.rest.addWidget(Fold(why, why, *lines))
        decision, notes = self.vm.opinion()
        self.choice = QComboBox()
        self.choice.addItems(raw("paper.decisions"))
        self.choice.setCurrentText(decision)
        self.choice.setAccessibleName(say("paper.opinion"))
        self.notes = Note(notes, say("paper.notes"))
        self.notes.setAccessibleName(say("paper.notes"))
        save = button(say("word.save"), self._save_opinion, "", "save")
        self.rest.addWidget(label(say("paper.opinion"), "heading"))
        self.rest.addWidget(label(say("paper.opinion_help"), "soft"))
        self.rest.addLayout(row(self.choice, None))
        self.rest.addWidget(self.notes)
        self.rest.addLayout(row(save, None))

    def _save_opinion(self):
        """Save the person's own opinion."""
        self.vm.save_opinion(
            self.choice.currentText(), self.notes.toPlainText()
        )

    def _pubpeer(self):
        """Open the comments of other scientists in the web browser."""
        address = self.vm.comments_address()
        self.nav.browse_address(address, say("paper.pubpeer"))

    def _save_report(self):
        """Save the evidence report as a PDF."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            say("paper.report"),
            self.vm.report_place(),
            say("paper.pdf_file"),
        )
        if path:
            path = path if path.lower().endswith(".pdf") else path + ".pdf"
            html = self.vm.report_html()
            ok = write_pdf(path, html, say("evidence.title"))
            key = "paper.report_saved" if ok else "paper.report_failed"
            self.nav.tell(say(key))
