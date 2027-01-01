"""VIEW-MODEL: what the pages can do. It knows nothing about widgets."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, QStandardPaths, pyqtSignal

from ..model import (
    evidence,
    faults,
    layout,
    moving,
    old_icon,
    reflow,
    review,
    test_library,
    websites,
)
from ..model.sources import Sources
from ..model.store import Store
from ..model.system import WINDOWS, own_folder
from ..model.words import count, raw, say
from .checks_vm import Checks
from .fetch_vm import Fetcher
from .filer_vm import Filer
from .jobs import Jobs
from .model_vm import ModelViewModel
from .pick_vm import PickViewModel
from .removal import Removal
from .search_vm import Finder
from .setup_vm import SetupViewModel
from .update_vm import Updates

Paper = dict[str, Any]


@dataclass
class State:
    """What a card needs to know about one paper."""

    saved: bool = False
    pdf: str = ""
    busy: bool = False
    message: str = ""  # what came of the last download
    need_key: bool = False  # True if a free key would bring the paper
    report: object = None


def documents_folder() -> str:
    """Return the folder with the person's documents."""
    place = QStandardPaths.StandardLocation.DocumentsLocation
    return QStandardPaths.writableLocation(place)


def open_test_library(new: bool) -> AppViewModel:
    """Return the app's logic with a copy of the library.

    Arguments:
    new -- True to make the copy again
    """
    folder = test_library.make() if new else test_library.find()
    app = AppViewModel(Store(folder))
    # The language model is large, so the copy uses the one that is there.
    app.model.models = folder.parent / "models"
    return app


class AppViewModel(QObject):
    """The app's logic, shared by all pages."""

    results = pyqtSignal(dict)  # a search, finished or so far
    paper_changed = pyqtSignal(str)  # the paper's key
    library_changed = pyqtSignal()
    taken_out = pyqtSignal(list)  # the papers
    data_changed = pyqtSignal()  # by hand, in the database itself
    document_moved = pyqtSignal(str, str)  # its old and its new path
    choices = pyqtSignal(list)  # papers that a title could mean
    pdf_in_doubt = pyqtSignal(str, list)  # a PDF, the papers it could be
    opened = pyqtSignal(dict)  # a paper to show
    list_checked = pyqtSignal(list, bool)  # (paper, report) pairs, finished
    summarised = pyqtSignal(
        str, str, object, int
    )  # PDF, part, points, dropped
    # ticket, points, how many were dropped, the closest or what went wrong
    answered = pyqtSignal(object, object, int, object)
    summarising = pyqtSignal(str, str, object)  # PDF, part, points so far
    explained = pyqtSignal(object, str, str)  # ticket, words, problem
    writing = pyqtSignal(object, object)  # ticket, what there is so far
    laid_out = pyqtSignal(str, list, object)  # PDF, blocks, folder
    words_read = pyqtSignal(str, list)  # PDF, the words of each page
    update_found = pyqtSignal(object, bool)  # a Release or None, was asked
    update_step = pyqtSignal(str, int, int)  # step, done, of how much
    update_ready = pyqtSignal()  # installed; the app can start again
    update_problem = pyqtSignal()  # looking or installing did not work
    judged = pyqtSignal(object, object, str)  # ticket, Feedback, problem
    model_news = pyqtSignal()  # another language model, or another place
    helper_news = pyqtSignal(object)  # words, (done, total), or True/False
    refused = pyqtSignal(dict)  # a paper that only a web browser can get
    in_browser = pyqtSignal(str, bool)  # what came of its download, well
    told = pyqtSignal(str)  # a short message for the person

    def __init__(
        self,
        store: Store | None = None,
        make_sources: Callable[[], Sources] | None = None,
    ) -> None:
        """Start the app's logic.

        Arguments:
        store -- the Store, or None for the person's own
        make_sources -- makes the online Sources (tests replace it)
        """
        super().__init__()
        self.store = store or Store()
        self.jobs = Jobs()
        self._make = make_sources or self._sources
        websites.trust(self.store.settings["trusted"])
        self.link_folder = None  # the usual place (tests replace it)
        # Each part of the logic has one job, and a file of its own.
        self.checks, self.finder = Checks(self), Finder(self)
        self.fetcher, self.filer = Fetcher(self), Filer(self)
        self.updates, self.model = Updates(self), ModelViewModel(self)
        self.setup = SetupViewModel(self)
        self.picker = PickViewModel(self)
        self.hand = ("", 0.0)  # the assistant that used the app, and when

    def _sources(self) -> Sources:
        """Return the online services with the person's settings."""
        s = self.store.settings
        return Sources(s["email"], s["openalex_key"])

    @property
    def sources(self) -> Sources:
        """Return a fresh set of online services."""
        return self._make()

    @property
    def folder(self) -> Path:
        """Return the folder for PDFs."""
        usual = own_folder(documents_folder(), *moving.IN_DOCUMENTS)
        return Path(self.store.settings["folder"] or usual)

    # ---- one paper ----
    def note_fault(
        self, kind: type[BaseException], what: BaseException, trace: Any
    ) -> None:
        """Write down what went wrong in the app.

        Arguments:
        kind, what, trace -- as Python gives them
        """
        faults.note(kind, what, trace, self.store.data)

    def state(self, paper: Paper) -> State:
        """Return what a card needs to know.

        Arguments:
        paper -- the paper dictionary

        Returns:
        A State.
        """
        key = review.paper_key(paper)
        e = self.store.entry(key)
        out = State(busy=key in self.fetcher.busy_keys)
        out.message = self.fetcher.messages.get(key, "")
        out.need_key = key in self.fetcher.need_key
        if e:
            out.saved, out.pdf, out.report = e.saved, e.pdf, e.report
        return out

    def pdf_of(self, paper: Paper) -> str:
        """Return the PDF of a paper, or an empty text.

        Arguments:
        paper -- the paper dictionary
        """
        return self.state(paper).pdf

    def last_read(self) -> Paper | None:
        """Return the paper that was read last, or None."""
        key = self.store.settings["last_read"]
        entry = self.store.entry(key) if key else None
        return entry.paper if entry and entry.pdf else None

    def keep(self, paper: Paper) -> None:
        """Put a paper in the library, because the person asked for it.

        Arguments:
        paper -- the paper dictionary
        """
        self.store.keep(paper)
        self.told.emit(say("places.kept"))
        self.changed(paper)

    def take_out(self, papers: list[Paper]) -> None:
        """Take papers out of the library.

        Arguments:
        papers -- the paper dictionaries
        """
        for p in papers:
            self.store.take_out(review.paper_key(p))
            self.changed(p)
        self.taken_out.emit(papers)

    def removal(self, papers: list[Paper]) -> Removal:
        """Return what goes if papers are deleted.

        Arguments:
        papers -- the paper dictionaries

        Returns:
        A Removal. A PDF outside the folder of the app is never deleted.
        """
        entries = [self.store.entry(review.paper_key(p)) for p in papers]
        pdfs = [Path(e.pdf) for e in entries if e.pdf]
        if len(papers) == 1:
            name = papers[0]["title"]
        else:
            name = count("library.count", len(papers))
        return Removal(
            name,
            lambda: self._forget(entries),
            raw("remove.paper"),
            [p for p in pdfs if self.folder in p.parents],
        )

    def _forget(self, entries: list[Any]) -> None:
        """Delete what the app knows about papers.

        Arguments:
        entries -- their Entries
        """
        for e in entries:
            self.store.delete(e.key, e.pdf)
            self.paper_changed.emit(e.key)
        self.library_changed.emit()

    def put_back(self, papers: list[Paper]) -> None:
        """Undo take_out().

        Arguments:
        papers -- the paper dictionaries
        """
        for p in papers:
            self.store.put_back(review.paper_key(p))
            self.changed(p)

    def changed(self, paper: Paper) -> None:
        """Tell the pages that a paper changed.

        Arguments:
        paper -- the paper dictionary
        """
        self.paper_changed.emit(review.paper_key(paper))
        self.library_changed.emit()

    # ---- reading ----
    def lay_out(self, path: str) -> None:
        """Work out how a paper is built up, for easy reading.

        Arguments:
        path -- the PDF
        """
        place = self.store.data / "layout"
        self.jobs.start(
            "layout",
            lambda job: iter([reflow.prepare(path, place)]),
            lambda got: self.laid_out.emit(str(path), *got),
        )

    def read_words(self, path: str) -> None:
        """Find the place of every word, to highlight text on the pages.

        Arguments:
        path -- the PDF
        """
        self.jobs.start(
            "words",
            lambda job: iter([layout.words(path)]),
            lambda got: self.words_read.emit(str(path), got),
        )

    def is_laid_out(self, path: str) -> bool:
        """Return True if a paper can be shown and summarised at once.

        Arguments:
        path -- the PDF
        """
        return reflow.is_ready(path, self.store.data / "layout")

    @property
    def look_name(self) -> str:
        """Return the look of the app: "light" or "dark"."""
        return self.store.settings["look"]

    @look_name.setter
    def look_name(self, name: str) -> None:
        """Keep another look.

        Arguments:
        name -- "light" or "dark"
        """
        self.store.save_settings(look=name)

    def close(self) -> bool:
        """Stop everything, because the window is closing.

        Returns:
        True if all work ended. If not, the app must leave at once.
        """
        self.fetcher.look.stop()
        late = self.jobs.end_all()
        self.model.close()
        return not late

    # ---- from before the app had this name ----
    @property
    def old_icon(self) -> Path | None:
        """Return the icon of Oxpecker on the desktop, if it is a problem."""
        if WINDOWS or self.store.settings["keep_icon"]:
            return None
        place = QStandardPaths.StandardLocation.DesktopLocation
        return old_icon.find(Path(QStandardPaths.writableLocation(place)))

    def answer_icon(self, is_yes: bool) -> None:
        """Replace the old icon, or never ask again.

        Arguments:
        is_yes -- whether it may be replaced
        """
        icon = self.old_icon
        if not is_yes or not icon:
            self.store.save_settings(keep_icon=True)
            return
        try:
            old_icon.replace(icon)
            self.told.emit(say("icon.done"))
        except OSError as e:
            self.store.save_settings(keep_icon=True)
            self.told.emit(say("icon.failed", why=str(e)))

    @staticmethod
    def evidence_html(report: Any) -> str:
        """Return the evidence report as a page.

        Arguments:
        report -- a Report
        """
        return evidence.build(report)
