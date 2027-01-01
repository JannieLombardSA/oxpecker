"""VIEW-MODEL: what is shown about a paper, and the page of one paper."""

from dataclasses import dataclass
from urllib.parse import quote

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import evidence, websites
from ..model.checker import short_authors
from ..model.filing import file_name
from ..model.findings import WATCH, Finding, Level
from ..model.review import paper_key
from ..model.words import count, say

# How serious a finding looks: a tone from the style file
_TONES = {
    Level.STOP: "danger",
    Level.SERIOUS: "danger",
    Level.CAUTION: "warn",
    Level.NOTE: "soft",
    Level.UNKNOWN: "soft",
    Level.PASS: "",
}


def key_of(paper):
    """Return the key that a paper is kept under.

    Arguments:
    paper -- the paper dictionary
    """
    return paper_key(paper)


def authors(paper, most=6):
    """Return the authors on one line.

    Arguments:
    paper -- the paper dictionary
    most -- how many to write out
    """
    return short_authors(paper["authors"], most)


def byline(paper):
    """Return year and journal on one line.

    Arguments:
    paper -- the paper dictionary
    """
    year = str(paper["year"] or say("word.year_unknown"))
    return " \u00b7 ".join(x for x in (year, paper["journal"]) if x)


def choices(papers):
    """Return a line for each paper, to choose the one that is meant.

    Arguments:
    papers -- the paper dictionaries
    """
    return [
        f"{i}. {p['title']} \u2013 {authors(p, 2)}, {p['year']}"
        for i, p in enumerate(papers, 1)
    ]


def web_address(paper):
    """Return the address of a paper's own page.

    Arguments:
    paper -- the paper dictionary

    Returns:
    An address on a known science website, or an empty text. A DOI comes
    first: it is looked after, and other addresses can go stale.
    """
    if paper["doi"]:
        return "https://doi.org/" + quote(paper["doi"], safe="/:;()")
    return paper["page"] if websites.known(paper["page"]) else ""


def tags(paper, state):
    """Return the tags that warn about a paper or say what is known.

    Arguments:
    paper -- the paper dictionary
    state -- its State

    Returns:
    A list of (words, tone).
    """
    out = []
    report = state.report
    if report and report.level >= Level.SERIOUS:
        out.append((report.verdict, "danger"))
    elif paper.get("status") == "retracted":
        out.append((say("status.retracted"), "danger"))
    elif paper.get("status"):
        out.append((say(f"status.{paper['status']}"), "warn"))
    elif report and report.level == Level.CAUTION:
        out.append((report.verdict, "warn"))
    if paper.get("type") == "dissertation":
        out.append((say("status.thesis"), "soft"))
    if state.pdf:
        out.append((say("library.pdf"), ""))
    elif paper["free"]:
        out.append((say("card.free"), ""))
    else:
        out.append((say("card.not_free"), "soft"))
    if paper.get("cited"):
        out.append((count("card.cited", paper["cited"]), "soft"))
    return out


def short_tags(paper, state):
    """Return only the tags that matter in a list.

    Arguments:
    paper -- the paper dictionary
    state -- its State

    Returns:
    A list of (words, tone). Whether there is a PDF shows from the button.
    """
    thesis = say("status.thesis")
    return [
        (words, tone)
        for words, tone in tags(paper, state)
        if tone in ("danger", "warn") or words == thesis
    ]


def steps(paper, state):
    """Return what can be done with a paper, the next step first.

    Arguments:
    paper -- the paper dictionary
    state -- its State

    Returns:
    A list of "read", "busy", "download", "web", "attach", "key", "saved"
    and "save".
    """
    if state.pdf:
        out = ["read"]
    elif state.busy:
        out = ["busy"]
    elif paper["free"] and not state.message:
        out = ["download"]
    else:
        out = ["web", "attach"]
    if state.need_key and not state.pdf:
        out.append("key")
    return out + ["saved" if state.saved else "save"]


def level_role(report):
    """Return how the card of a checked paper looks in a list.

    Arguments:
    report -- the Report
    """
    if report.level >= Level.SERIOUS:
        return "danger"
    return "warn" if report.level >= Level.UNKNOWN else "card"


@dataclass
class Shown:
    """One place where the app looked, ready to be shown."""

    heading: str  # for example "Crossref, asked on 2026-12-31 18:33"
    answer: list[tuple[str, str]]  # what, and what it says as HTML
    address: str  # what was asked
    may_open: bool  # True if the answer itself can be opened


class PaperViewModel(QObject):
    """The page of one paper: can I trust it, and what do I think of it."""

    changed = pyqtSignal()  # its state or its report is different

    def __init__(self, app, projects):
        """Start without a paper.

        Arguments:
        app -- the AppViewModel
        projects -- the ProjectsViewModel
        """
        super().__init__()
        self.app, self.projects, self.paper = app, projects, None
        self.had_pdf = False
        app.paper_changed.connect(self._news)

    def open(self, paper):
        """Take a paper. check() follows when it is on the screen.

        Arguments:
        paper -- the paper dictionary
        """
        self.paper = paper
        self.had_pdf = bool(self.state.pdf)

    def check(self, again=False):
        """Check the paper, if that was not done before.

        Arguments:
        again -- True to check it once more
        """
        self.app.checks.check(self.paper, again)

    def _news(self, key):
        """Pass on that something changed, if it is about this paper.

        Arguments:
        key -- the key of the paper that changed
        """
        if self.paper and key == paper_key(self.paper):
            self.changed.emit()
            if self.state.pdf and not self.had_pdf:
                # The first check only knew the summary. Now that the PDF is
                # here, the numbers and methods can be checked as well.
                self.had_pdf = True
                self.check(True)

    @property
    def state(self):
        """Return the State of the paper."""
        return self.app.state(self.paper)

    def about(self):
        """Return year, journal and DOI on one line."""
        doi = self.paper["doi"]
        return byline(self.paper) + (f"   DOI {doi}" if doi else "")

    # ---- can I trust it ----
    def verdict(self):
        """Return the answer to "Can I trust it?".

        Returns:
        (headline, explanation, what was checked and when, role), or None
        while it is being checked.
        """
        report = self.state.report
        if not report:
            return None
        scope = say("scope." + report.text_scope.replace(" ", "_"))
        when = report.checked[:16]
        tone = _TONES[report.level] or "good"
        return (
            report.verdict,
            report.explanation,
            say("paper.checked", when=when, scope=scope),
            "warn" if tone == "soft" else tone,
        )

    @property
    def is_from_before(self):
        """Return True if the check does not say what was asked and answered.

        This was not kept before version 1.18.0.
        """
        report = self.state.report
        found = report.findings if report else []
        return bool(found) and not any(f.looks for f in found)

    def findings(self):
        """Return the findings of the check.

        Returns:
        (problems, rest). Problems are shown at once, with their source.
        """
        found = self.state.report.findings
        bad = [
            f for f in found if f.level >= Level.CAUTION and f.kind != WATCH
        ]
        return bad, [f for f in found if f not in bad]

    @staticmethod
    def tone(finding):
        """Return how serious a finding looks.

        Arguments:
        finding -- the Finding
        """
        return "soft" if finding.kind == WATCH else _TONES[finding.level]

    @staticmethod
    def may_open(finding):
        """Return True if the record behind a finding can be opened.

        Arguments:
        finding -- the Finding
        """
        return websites.known(finding.link)

    @staticmethod
    def html(text: str) -> str:
        """Return a text as HTML, with working links.

        Arguments:
        text -- plain text
        """
        return evidence.rich(text)

    def looks(self, finding: Finding) -> list[Shown]:
        """Return where the app looked for a finding, and what it found.

        Arguments:
        finding -- the Finding
        """
        out = []
        for one in finding.looks:
            heading = one.service
            if one.when:
                heading = say("look.asked", service=one.service, when=one.when)
            answer = [(what, self.html(text)) for what, text in one.answer]
            may = websites.known(one.address)
            out.append(Shown(heading, answer, one.address, may))
        return out

    def comments_address(self):
        """Return where other scientists comment on the paper."""
        doi = self.paper["doi"]
        return f"https://pubpeer.com/search?q={quote(doi, safe='')}"

    def report_place(self):
        """Return where the evidence report belongs, with its name."""
        name = file_name(self.paper).removesuffix(".pdf").split("_")
        parts = [*name, say("filing.evidence")]
        return self.app.filer.export_place(["exports"], parts, ".pdf")

    def report_html(self):
        """Return the evidence report."""
        return self.app.evidence_html(self.state.report)

    # ---- the person's own ----
    @property
    def key(self):
        """Return the key of the paper that is shown."""
        return paper_key(self.paper)

    @property
    def is_known(self):
        """Return True if the app keeps something about the paper."""
        return self.app.store.entry(self.key) is not None

    def opinion(self):
        """Return the person's own decision and notes."""
        entry = self.app.store.entry(paper_key(self.paper))
        own = entry.judgement if entry else {}
        return own.get("decision", ""), own.get("notes", "")

    def save_opinion(self, decision, notes):
        """Save the person's own opinion.

        Arguments:
        decision, notes -- what the person chose and wrote
        """
        own = {"decision": decision, "notes": notes.strip()}
        self.app.store.save_judgement(paper_key(self.paper), own)
        self.app.told.emit(say("paper.opinion_saved"))

    def add_to(self, number, section=""):
        """Put the paper in a project.

        Arguments:
        number -- the project
        section -- one of its sections, or an empty text
        """
        self.projects.add_papers(number, [self.paper], section)
        self.app.told.emit(count("project.papers_added", 1))
