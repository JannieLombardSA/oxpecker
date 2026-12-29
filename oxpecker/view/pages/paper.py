"""VIEW: everything about one paper on one page."""

from urllib.parse import quote

from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QMenu,
    QPushButton,
    QVBoxLayout,
)

from ...model import websites
from ...model.checker import short_authors
from ...model.findings import WATCH, Level
from ...model.review import paper_key
from ...model.words import count, raw, say
from ..paper_card import action_buttons, byline, status_badges
from ..printing import write_pdf
from ..widgets import (
    Card,
    Flow,
    Fold,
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
# The colour of the verdict card
_ROLE = {
    Level.STOP: "danger",
    Level.SERIOUS: "danger",
    Level.CAUTION: "warn",
    Level.UNKNOWN: "warn",
    Level.PASS: "good",
}
_TONE = {
    Level.STOP: "danger",
    Level.SERIOUS: "danger",
    Level.CAUTION: "warn",
    Level.NOTE: "soft",
    Level.UNKNOWN: "soft",
    Level.PASS: "",
}


def finding_view(finding, nav):
    """Show one finding with everything needed to verify it.

    Arguments:
    finding -- a Finding
    nav -- the main window, which opens the record

    Returns:
    A Card.
    """
    f = finding
    tone = "soft" if f.kind == WATCH else _TONE[f.level]
    out = Card(row(badge(f.label, tone), None), label(f.title, "strong"))
    if f.detail:
        out.box.addWidget(label(f.detail))
    if f.evidence:
        out.box.addWidget(label(f.evidence, "quote"))
    for name in ("source", "basis", "fair"):
        value = getattr(f, name)
        if value:
            out.box.addWidget(label(say(f"paper.{name}") + value, "soft"))
    if websites.known(f.link):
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
        self.app, self.nav, self.paper = app, nav, None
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
        app.paper_changed.connect(self._news)

    def resizeEvent(self, event):
        """Use two columns in a wide window (called by Qt).

        Arguments:
        event -- the new size
        """
        super().resizeEvent(event)
        turn(self.columns, self.width() < WIDE)

    def _news(self, key):
        """Draw the changing parts again if it is about this paper.

        Arguments:
        key -- the key of the paper that changed
        """
        if self.paper and key == paper_key(self.paper):
            self._draw_head()
            self._draw_trust()

    def open(self, paper):
        """Show a paper, and check it if that was not done before.

        Arguments:
        paper -- the paper dictionary
        """
        self.paper = paper
        self._draw_head()
        self._draw_trust()
        self._draw_rest()
        self.top()
        self.app.check(paper)

    def _draw_head(self):
        """Draw the title and the buttons."""
        clear(self.head)
        p, state = self.paper, self.app.state(self.paper)
        self.head.addWidget(label(p["title"], "title"))
        self.head.addWidget(label(short_authors(p["authors"], 12)))
        doi = f"   DOI {p['doi']}" if p["doi"] else ""
        self.head.addWidget(label(byline(p) + doi, "soft"))
        self.head.addLayout(Flow(*status_badges(p, state)))
        buttons = action_buttons(self, self.app, self.nav, p, state)
        add = QPushButton(say("project.add"))
        add.setMenu(QMenu(add))
        self.nav.project_menu(add.menu(), self._add_to)
        buttons.append(add)
        self.head.addLayout(Flow(*buttons))
        if state.message:
            role = "good" if state.pdf else "warn"
            self.head.addWidget(label(state.message, role))

    def _add_to(self, number):
        """Put the paper in a project.

        Arguments:
        number -- the project
        """
        self.nav.projects.add_papers(number, [self.paper])
        self.app.told.emit(count("project.papers_added", 1))

    def _draw_trust(self):
        """Draw the answer to "Can I trust it?"."""
        clear(self.trust)
        self.trust.addWidget(label(say("paper.sound"), "heading"))
        report = self.app.state(self.paper).report
        if not report:
            self.trust.addWidget(Card(label(say("paper.checking"), "soft")))
            return
        when = report.checked[:16]
        scope = say("scope." + report.text_scope.replace(" ", "_"))
        self.trust.addWidget(
            Card(
                label(report.verdict, "heading"),
                label(report.explanation),
                label(say("paper.checked", when=when, scope=scope), "soft"),
                role=_ROLE[report.level],
            )
        )
        buttons = [
            button(
                say("paper.check_again"),
                lambda: self.app.check(self.paper, True),
            ),
            button(say("paper.report"), self._save_report, "", "file"),
        ]
        if self.paper["doi"]:
            buttons.append(button(say("paper.pubpeer"), self._pubpeer))
        self.trust.addLayout(Flow(*buttons))
        # Problems are shown at once, with their source. The rest is folded.
        bad = [
            f
            for f in report.findings
            if f.level >= Level.CAUTION and f.kind != WATCH
        ]
        for f in bad:
            self.trust.addWidget(finding_view(f, self.nav))
        rest = [f for f in report.findings if f not in bad]
        findings = [finding_view(f, self.nav) for f in rest]
        self.trust.addWidget(
            Fold(say("paper.details"), say("paper.no_details"), *findings)
        )

    def _draw_rest(self):
        """Draw the summary and the person's own opinion."""
        clear(self.rest)
        p = self.paper
        text = p["abstract"] or say("paper.no_abstract")
        self.rest.addWidget(label(say("paper.abstract"), "heading"))
        self.rest.addWidget(label(text))
        if p.get("reasons"):
            why = say("paper.match")
            lines = [label(r) for r in p["reasons"]]
            lines.append(label(say("match.explain"), "soft"))
            self.rest.addWidget(Fold(why, why, *lines))
        entry = self.app.store.entry(paper_key(p))
        own = entry.judgement if entry else {}
        self.choice = QComboBox()
        self.choice.addItems(raw("paper.decisions"))
        self.choice.setCurrentText(own.get("decision", ""))
        self.notes = Note(own.get("notes", ""), say("paper.notes"))
        save = button(say("word.save"), self._save_opinion, "", "save")
        self.rest.addWidget(label(say("paper.opinion"), "heading"))
        self.rest.addWidget(label(say("paper.opinion_help"), "soft"))
        self.rest.addLayout(row(self.choice, None))
        self.rest.addWidget(self.notes)
        self.rest.addLayout(row(save, None))

    def _save_opinion(self):
        """Save the person's own opinion."""
        data = {
            "decision": self.choice.currentText(),
            "notes": self.notes.toPlainText().strip(),
        }
        self.app.store.save_judgement(paper_key(self.paper), data)
        self.app.told.emit(say("paper.opinion_saved"))

    def _pubpeer(self):
        """Open the comments of other scientists in the web browser."""
        doi = quote(self.paper["doi"], safe="")
        address = f"https://pubpeer.com/search?q={doi}"
        self.nav.browse_address(address, say("paper.pubpeer"))

    def _save_report(self):
        """Save the evidence report as a PDF."""
        report = self.app.state(self.paper).report
        path, _ = QFileDialog.getSaveFileName(
            self,
            say("paper.report"),
            say("paper.report_file"),
            say("paper.pdf_file"),
        )
        if path:
            path = path if path.lower().endswith(".pdf") else path + ".pdf"
            html = self.app.evidence_html(report)
            ok = write_pdf(path, html, say("evidence.title"))
            key = "paper.report_saved" if ok else "paper.report_failed"
            self.app.told.emit(say(key))
