"""VIEW-MODEL: what the pages can do. It knows nothing about widgets."""

import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PyQt6.QtCore import QObject, QStandardPaths, QTimer, pyqtSignal

from ..model import (
    assistant,
    author,
    checker,
    documents,
    download,
    drafts,
    evidence,
    explain,
    faults,
    feedback,
    filing,
    guided_report,
    layout,
    moving,
    ollama,
    reflow,
    review,
    summary,
    test_library,
    update,
    websites,
    writing,
)
from ..model import topic as tp
from ..model.findings import Level
from ..model.net import NetError, NotFound
from ..model.sources import Sources
from ..model.store import Store
from ..model.system import WINDOWS, own_folder
from ..model.words import count, raw, say
from .jobs import Jobs
from .removal import Removal

LOOK_EVERY = 2000  # milliseconds between looks in the Downloads folder
WAIT_FOR = 20 * 60  # seconds to go on looking after a page was opened
FEW = 3  # with fewer papers on a topic, one of its words may be a name
SHOW_EVERY = 2  # show results after every second answer, to stay quick


@dataclass
class State:
    """What a card needs to know about one paper."""

    saved: bool = False
    pdf: str = ""
    busy: bool = False
    message: str = ""  # what came of the last download
    need_key: bool = False  # True if a free key would bring the paper
    report: object = None


def documents_folder():
    """Return the folder with the person's documents."""
    place = QStandardPaths.StandardLocation.DocumentsLocation
    return QStandardPaths.writableLocation(place)


def open_test_library(new):
    """Return the app's logic with a copy of the library.

    Arguments:
    new -- True to make the copy again
    """
    folder = test_library.make() if new else test_library.find()
    app = AppViewModel(Store(folder))
    # The language model is large, so the copy uses the one that is there.
    app.models = folder.parent / "models"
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
    opened = pyqtSignal(dict)  # a paper to show
    list_checked = pyqtSignal(list, bool)  # (paper, report) pairs, finished
    summarised = pyqtSignal(
        str, str, object, int
    )  # PDF, part, points, dropped
    # ticket, points, how many were dropped, the closest or what went wrong
    answered = pyqtSignal(object, object, int, object)
    explained = pyqtSignal(str, str)  # the text, what the model says
    laid_out = pyqtSignal(str, list, object)  # PDF, blocks, folder
    words_read = pyqtSignal(str, list)  # PDF, the words of each page
    update_found = pyqtSignal(object, bool)  # a Release or None, was asked
    update_step = pyqtSignal(str, int, int)  # step, done, of how much
    update_ready = pyqtSignal()  # installed; the app can start again
    update_problem = pyqtSignal()  # looking or installing did not work
    judged = pyqtSignal(object, object, str)  # ticket, Feedback, problem
    helper_news = pyqtSignal(object)  # words, (done, total), or True/False
    refused = pyqtSignal(dict)  # a paper that only a web browser can get
    in_browser = pyqtSignal(str, bool)  # what came of its download, well
    told = pyqtSignal(str)  # a short message for the person

    def __init__(self, store=None, make_sources=None):
        """Start the app's logic.

        Arguments:
        store -- the Store, or None for the person's own
        make_sources -- makes the online Sources (tests replace it)
        """
        super().__init__()
        self.store = store or Store()
        self.jobs = Jobs()
        self._make = make_sources or self._sources
        self.busy_keys = set()
        self.messages = {}
        self.need_key = set()  # papers a free OpenAlex key would bring
        websites.trust(self.store.settings["trusted"])
        self.models = self.store.data / "models"
        self.link_folder = None  # the usual place (tests replace it)
        self.hand = ("", 0.0)  # the assistant that used the app, and when
        self.engine = None  # the app's own model, once it was needed
        self.package = None  # an update that was downloaded
        self.theirs = None  # a model in Ollama; False if there is none
        self.awaited = {}  # paper key -> (paper, since when)
        self.seen = set()  # new PDFs that were already looked at
        self.look = QTimer(self, interval=LOOK_EVERY)
        self.look.timeout.connect(self._look_for_downloads)

    def _sources(self):
        """Return the online services with the person's settings."""
        s = self.store.settings
        return Sources(s["email"], s["openalex_key"])

    @property
    def sources(self):
        """Return a fresh set of online services."""
        return self._make()

    @property
    def folder(self):
        """Return the folder for PDFs."""
        usual = own_folder(documents_folder(), *moving.IN_DOCUMENTS)
        return Path(self.store.settings["folder"] or usual)

    # ---- one paper ----
    def note_fault(self, kind, what, trace):
        """Write down what went wrong in the app.

        Arguments:
        kind, what, trace -- as Python gives them
        """
        faults.note(kind, what, trace, self.store.data)

    def state(self, paper):
        """Return what a card needs to know.

        Arguments:
        paper -- the paper dictionary

        Returns:
        A State.
        """
        key = review.paper_key(paper)
        e = self.store.entry(key)
        out = State(busy=key in self.busy_keys)
        out.message = self.messages.get(key, "")
        out.need_key = key in self.need_key
        if e:
            out.saved, out.pdf, out.report = e.saved, e.pdf, e.report
        return out

    def pdf_of(self, paper):
        """Return the PDF of a paper, or an empty text.

        Arguments:
        paper -- the paper dictionary
        """
        return self.state(paper).pdf

    def last_read(self):
        """Return the paper that was read last, or None."""
        key = self.store.settings["last_read"]
        entry = self.store.entry(key) if key else None
        return entry.paper if entry and entry.pdf else None

    def keep(self, paper):
        """Put a paper in the library, because the person asked for it.

        Arguments:
        paper -- the paper dictionary
        """
        self.store.keep(paper)
        self.told.emit(say("places.kept"))
        self._changed(paper)

    def take_out(self, papers):
        """Take papers out of the library.

        Arguments:
        papers -- the paper dictionaries
        """
        for p in papers:
            self.store.take_out(review.paper_key(p))
            self._changed(p)
        self.taken_out.emit(papers)

    def removal(self, papers):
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

    def _forget(self, entries):
        """Delete what the app knows about papers.

        Arguments:
        entries -- their Entries
        """
        for e in entries:
            self.store.delete(e.key, e.pdf)
            self.paper_changed.emit(e.key)
        self.library_changed.emit()

    def put_back(self, papers):
        """Undo take_out().

        Arguments:
        papers -- the paper dictionaries
        """
        for p in papers:
            self.store.put_back(review.paper_key(p))
            self._changed(p)

    def _changed(self, paper):
        """Tell the pages that a paper changed.

        Arguments:
        paper -- the paper dictionary
        """
        self.paper_changed.emit(review.paper_key(paper))
        self.library_changed.emit()

    def download(self, paper):
        """Fetch a paper that the person chose, and keep it.

        Arguments:
        paper -- the paper dictionary
        """
        key, sources = review.paper_key(paper), self.sources
        folder = self.folder
        filing.explain(folder)
        if key in self.busy_keys:
            return
        self.busy_keys.add(key)
        self.messages.pop(key, None)
        self.paper_changed.emit(key)
        self.jobs.start(
            "papers",
            lambda job: iter([download.fetch(paper, folder, sources)]),
            lambda got: self._downloaded(paper, *got),
            lambda ok: self._done_with(key),
        )

    def _downloaded(self, paper, path, outcome, text):
        """Keep what a download brought.

        Arguments:
        paper -- the paper dictionary
        path, outcome, text -- as returned by download.fetch()
        """
        key = review.paper_key(paper)
        site = download.site_of(paper)
        self.messages[key] = say(f"download.{outcome}", site=site)
        if outcome == download.REFUSED_KEY:
            self.need_key.add(key)
        if outcome in (download.REFUSED, download.REFUSED_KEY):
            self.refused.emit(paper)
        if path:
            self.store.keep(paper)
            self.store.set_pdf(paper, path, text)
            self.told.emit(say("places.saved", folder=Path(path).parent))
            self.library_changed.emit()

    def _done_with(self, key):
        """Note that nothing is running for a paper any more.

        Arguments:
        key -- the paper's key
        """
        self.busy_keys.discard(key)
        self.paper_changed.emit(key)

    def try_again(self):
        """Offer downloads again, because the settings changed."""
        self.messages.clear()
        self.need_key.clear()

    # ---- papers the person downloads in the web browser ----
    @staticmethod
    def browser_folder():
        """Return the folder where web browsers save files."""
        place = QStandardPaths.StandardLocation.DownloadLocation
        return Path(QStandardPaths.writableLocation(place))

    def wait_for(self, paper):
        """Watch the Downloads folder for a paper for a while.

        Arguments:
        paper -- the paper whose web page was opened
        """
        key = review.paper_key(paper)
        self.awaited[key] = (paper, time.time())
        folder = self.browser_folder().name
        self.messages[key] = say("download.waiting", folder=folder)
        self.look.start()
        self.paper_changed.emit(key)

    def _look_for_downloads(self):
        """Look for new PDFs, and see whether a paper is among them."""
        for key, (paper, since) in list(self.awaited.items()):
            if time.time() - since > WAIT_FOR:
                del self.awaited[key]
                self.messages.pop(key, None)
                self.paper_changed.emit(key)
        if not self.awaited:
            self.look.stop()
            return
        papers = [p for p, _ in self.awaited.values()]
        since = min(s for _, s in self.awaited.values())
        new = download.new_pdfs(self.browser_folder(), since)
        new = [p for p in new if p not in self.seen]
        if new:
            self.seen.update(new)
            self.jobs.start(
                "papers",
                lambda job: download.match(new, papers, self.folder),
                lambda got: self._found_download(*got),
            )

    def _found_download(self, paper, path, text):
        """Keep a paper that was downloaded in the web browser.

        Arguments:
        paper, path, text -- as returned by download.match()
        """
        key = review.paper_key(paper)
        self.awaited.pop(key, None)
        self.store.keep(paper)
        self.store.set_pdf(paper, path, text)
        self.messages[key] = say("download.found")
        self._changed(paper)
        self.told.emit(say("download.found_which", title=paper["title"]))

    def add_from_browser(self, paper, path):
        """Look whether a file from the app's own browser is the paper.

        Arguments:
        paper -- the paper whose page is open
        path -- the file, in a temporary place
        """

        def work(job):
            """Yield the paper if it is in the file.

            Arguments:
            job -- the running Job
            """
            got = list(download.match([path], [paper], self.folder))
            yield got[0] if got else None

        def show(got):
            """Keep the paper, or say that this was another file.

            Arguments:
            got -- as in _found_download(), or None
            """
            if got:
                self._found_download(*got)
                self.in_browser.emit(say("browser.added"), True)
            else:
                self.in_browser.emit(say("browser.other"), False)

        self.jobs.start("papers", work, show)

    def attach(self, paper, path):
        """Link a PDF that the person already has.

        Arguments:
        paper -- the paper dictionary
        path -- the PDF

        Returns:
        An empty text, or why it was not linked.
        """
        try:
            text = documents.read_text(path)
        except (ValueError, OSError) as e:
            return str(e)
        if not documents.matches_title(text, paper["title"]):
            return say("download.wrong_pdf", title=paper["title"])
        self.store.keep(paper)
        self.store.set_pdf(paper, self._filed(paper, path), text)
        key = review.paper_key(paper)
        self.messages[key] = say("download.attached")
        self._changed(paper)
        return ""

    def _filed(self, paper, path):
        """Put a copy of a PDF from elsewhere in its proper place.

        Arguments:
        paper -- the paper dictionary
        path -- the PDF, which stays where it is

        Returns:
        The path of the copy, or of the PDF itself if that is in the folder
        of the app already, or if it can't be copied.
        """
        root = self.folder
        if root in Path(path).parents:
            return str(path)
        filing.explain(root)
        new = filing.free(filing.place_of(root, paper))
        moves = [filing.Move("", str(path), str(new), copied=True)]
        failed = filing.carry_out(root, moves, lambda _: None)
        return str(path) if failed else str(new)

    # ---- filing ----
    def out_of_place(self):
        """Return the files that are not where they belong, as Moves."""
        entries = [
            (e.key, e.paper, e.pdf) for e in self.store.library() if e.pdf
        ]
        known = [path for path, _, _ in self.store.documents()]
        return filing.plan(self.folder, entries) + drafts.plan(
            self.folder, self.store.data, known
        )

    def put_in_order(self, moves):
        """Move files to their proper place, and remember how to undo it.

        Arguments:
        moves -- from out_of_place()

        Returns:
        How many could not be moved.
        """
        return self._carry_out(moves, moves)

    def undo_order(self):
        """Bring the files back that were moved last.

        Returns:
        How many could not be moved.
        """
        kept = [filing.Move(*m) for m in self.store.settings["filed"]]
        return self._carry_out(filing.back(kept), [])

    def _carry_out(self, moves, undo):
        """Move files, and keep the library in step after each one.

        Arguments:
        moves -- the Moves
        undo -- what is remembered to undo it later

        Returns:
        How many failed.
        """
        filing.explain(self.folder)
        failed = filing.carry_out(self.folder, moves, self._note_move)
        old = [self.folder.parent / drafts.OLD_PLACE]
        old += (self.store.data / drafts.OLD_VERSIONS).glob("*")
        for folder in [*old, self.store.data / drafts.OLD_VERSIONS]:
            try:
                folder.rmdir()  # only works if there is nothing in it
            except OSError:
                pass  # it holds something of the person, or is gone already
        self.store.save_settings(
            filed=[
                [m.key, m.old, m.new, m.copied, m.kind]
                for m in undo
                if m not in failed
            ]
        )
        self.library_changed.emit()
        return len(failed)

    def _note_move(self, move):
        """Keep the library in step with a file that was moved.

        Arguments:
        move -- the Move
        """
        if move.kind == drafts.DOCUMENT:
            title = Path(move.old).stem
            self.store.move_document(move.old, move.new, title)
            self.document_moved.emit(move.old, move.new)
        elif move.kind == drafts.COPY:
            pass  # these are found by their name
        else:
            self.store.move_pdf(move.key, move.old, move.new)

    def export_place(self, folder, parts, ending):
        """Return where something that the app writes is best saved.

        Arguments:
        folder -- a folder and its subfolders, such as ["02_Projects", "x"]
        parts -- what it is, for its name
        ending -- such as ".docx"

        Returns:
        The path as text. The folder is made, so the window for saving can
        open in it.
        """
        place = self.folder.joinpath(folder[0], *map(filing.clean, folder[1:]))
        filing.explain(self.folder)
        try:
            place.mkdir(parents=True, exist_ok=True)
        except OSError:
            place = Path.home()
        return str(filing.dated(place, parts, ending))

    def check(self, paper, again=False):
        """Check a paper against the records. This does not save it.

        Arguments:
        paper -- the paper dictionary
        again -- True to check even if it was checked before
        """
        key = review.paper_key(paper)
        known = self.store.entry(key)
        if known and known.report and not again:
            return
        sources, watch = self.sources, self.store.watch
        text = self.store.full_text(key)
        self.jobs.start(
            "papers",
            lambda job: iter(
                [checker.check(sources, paper["doi"], None, text, watch)]
            ),
            lambda report: self._checked(paper, report, text),
        )

    def _checked(self, paper, report, text=""):
        """Keep the result of a check.

        Arguments:
        paper -- the paper dictionary
        report -- its Report
        text -- the text of the PDF that was used, or an empty text
        """
        if not paper["doi"]:
            report.title = paper["title"]
        self.store.save_report(paper, report, text)
        self.paper_changed.emit(review.paper_key(paper))

    def check_text(self, text):
        """Find the paper that someone typed, and open it.

        Arguments:
        text -- a DOI, a web link or a title
        """
        text, sources = text.strip(), self.sources
        if not text:
            return
        dois = documents.find_dois(text)

        def work(job):
            """Look the paper up and yield what was found.

            Arguments:
            job -- the running Job
            """
            job.said.emit(say("paper.checking"))
            if not dois:
                yield [review.basic_paper(w) for w in sources.search(text)]
                return
            try:
                yield review.basic_paper(sources.work(dois[0]))
            except NetError:
                # Unknown to OpenAlex. The check itself will say so.
                empty = {"display_name": dois[0], "id": dois[0]}
                yield {**review.basic_paper(empty), "doi": dois[0]}

        self.jobs.start("search", work, self._found)

    def _found(self, got):
        """Open the paper, or let the person choose.

        Arguments:
        got -- one paper dictionary, or a list of them
        """
        if isinstance(got, dict):
            self.opened.emit(got)
        else:
            self.choices.emit(got)

    def check_pdf(self, path):
        """Check a paper from its PDF, and open it.

        Arguments:
        path -- the PDF
        """
        sources, watch = self.sources, self.store.watch

        def work(job):
            """Read the PDF, find its record and check it.

            Arguments:
            job -- the running Job

            Returns:
            A generator of one row: the paper, its report and its text.
            """
            job.said.emit(say("paper.checking"))
            text = documents.read_text(path)
            doi, work_found = documents.article_doi(text), None
            if doi:
                try:
                    work_found = sources.work(doi)
                except NetError:
                    pass  # then it is checked without a record
            title = (work_found or {}).get("display_name") or ""
            # The first DOI can belong to a paper it refers to. Never pin
            # one paper's record on another.
            if not documents.matches_title(text, checker.clean(title)):
                doi, work_found = "", None
            name = Path(path).stem
            paper = review.basic_paper(work_found or {"display_name": name})
            paper["id"] = paper["id"] or name
            report = checker.check(sources, doi, None, text, watch)
            yield paper, report, text

        self.jobs.start(
            "search", work, lambda got: self._pdf_checked(path, *got)
        )

    def _pdf_checked(self, path, paper, report, text):
        """Keep and open a paper that came from a PDF.

        Arguments:
        path -- the PDF
        paper, report, text -- what was found
        """
        self.store.set_pdf(paper, path, text)
        self._checked(paper, report, text)
        self.opened.emit(paper)

    def check_list(self, path):
        """Check every reference in a document.

        Arguments:
        path -- a Word, LibreOffice, PDF or reference file

        Returns:
        An empty text, or why it could not be done.
        """
        try:
            dois = documents.find_dois(documents.read_text(path))
        except (ValueError, OSError) as e:
            return str(e)
        if not dois:
            return say("home.list_none")
        self._check_many(dois)
        return ""

    def recheck_library(self):
        """Check every paper in the library for new retractions."""
        self._check_many(
            [e.key for e in self.store.library() if e.paper["doi"]]
        )

    def _check_many(self, dois):
        """Check papers one after the other.

        Arguments:
        dois -- their DOIs
        """
        sources, watch, total = self.sources, self.store.watch, len(dois)
        texts = {d: self.store.full_text(d) for d in dois}
        known = {d: self.store.entry(d) for d in dois}
        done = []

        def work(job):
            """Check each paper and yield it with its report.

            Arguments:
            job -- the running Job
            """
            for i, doi in enumerate(dois):
                if job.stop:
                    return
                job.counted.emit(i, total)
                job.said.emit(say("library.rechecking", n=i, of=total))
                report = checker.check(sources, doi, None, texts[doi], watch)
                old = known[doi]
                if old:
                    yield old.paper, report
                    continue
                paper = review.basic_paper({"display_name": report.title})
                paper.update(id=doi, doi=doi, year=report.year)
                paper.update(journal=report.journal)
                paper["authors"] = [report.authors]
                yield paper, report

        def step(got):
            """Keep one result.

            Arguments:
            got -- (paper, report)
            """
            done.append(got)
            self._checked(*got)
            self.list_checked.emit(done, False)

        def end(ok):
            """Tell the person how it ended.

            Arguments:
            ok -- True if nothing went wrong
            """
            bad = sum(r.level >= Level.SERIOUS for _, r in done)
            self.list_checked.emit(done, True)
            if ok:
                self.told.emit(say("library.rechecked", bad=bad))

        self.jobs.start("search", work, step, end)

    # ---- finding papers ----
    def search(self, topic, must, side, year, pages, by=""):
        """Search for papers on a topic.

        Arguments:
        topic -- what the person typed
        must, side -- the search words (see topic.from_text)
        year -- the earliest year
        pages -- how deep to look: 1, 2, 5 or 10
        by -- the name of an author, or an empty text

        Returns:
        False if there are no words to search for.
        """
        subjects, aspects = tp.from_text(must, side)
        writer = author.read(by)
        if not subjects and not writer:
            return False
        sources = self.sources
        about = {"topic": topic, "must": must, "side": side, "year": year}
        about["by"] = by

        def ask(job, run, plan):
            """Ask the questions of a plan and yield the results so far.

            Arguments:
            job -- the running Job
            run -- the review.Search
            plan -- its questions
            """
            for i, (where, query, page) in enumerate(plan):
                if job.stop:
                    return
                who = "Zenodo" if "zenodo" in where else "OpenAlex"
                job.counted.emit(i, len(plan))
                n = len(run.pile.papers)
                job.said.emit(say("find.asking", who=who, n=n))
                run.ask(where, query, page)
                if i % SHOW_EVERY == 0 and run.pile.papers:
                    papers = run.results()
                    yield {**about, "papers": papers, "note": run.note()}

        def work(job):
            """Search, first by author if there is one, and then by topic.

            Arguments:
            job -- the running Job

            Returns:
            A generator of results.
            """
            found = None
            if writer:
                run = review.Search(sources, subjects, aspects, year, writer)
                yield from ask(job, run, run.author_plan())
                found = run.found_author()
                if not found and not author.is_sure(topic):
                    # "GPS Collar" only looked like a name.
                    run = review.Search(sources, *tp.parse(topic), year)
            else:
                run = review.Search(sources, subjects, aspects, year)
            if not found and run.subjects:
                yield from ask(job, run, run.quick_plan(pages))
            if not writer and run.totals.get("title", 0) < FEW:
                # "Westfall plant number scale": one word may be a name.
                for one, rest in author.guesses(subjects):
                    other = review.Search(sources, rest, aspects, year, one)
                    yield from ask(job, other, other.author_plan())
                    if other.found_author():
                        run = other
                        break
            run.check_reached()
            papers = run.results()
            note = run.note()
            if job.stop:
                note = f"{say('find.stopped')} {note}"
            yield {**about, "papers": papers, "note": note, "final": True}

        return self.jobs.start("search", work, self._searched)

    def _searched(self, data):
        """Show the results, and remember them when they are complete.

        Arguments:
        data -- the words, the papers and a note
        """
        if data.get("final"):
            self.store.save_search(data["topic"], data)
        self.results.emit(data)

    def open_search(self, topic):
        """Show an earlier search again.

        Arguments:
        topic -- what was typed
        """
        data = self.store.search(topic)
        if not data:
            return
        # Searches from older versions kept the words under other names, and
        # their papers may lack newer parts.
        old = "must" not in data
        data.setdefault("by", "")
        data.setdefault("must", data.get("subject", ""))
        data.setdefault("side", data.get("aspect", ""))
        data["final"] = True
        for p in data["papers"]:
            p["group"] = p.get("group", "unclear").lower()
            if p.get("status") in ("Not checked yet", "Zenodo upload"):
                p["status"] = ""
            p["status"] = p["status"].lower().split(" ")[0]
            p.setdefault("sources", ["OpenAlex"])
            p.setdefault("depth", 0)
        # They also kept things that are not articles or theses.
        data["papers"] = [
            p
            for p in data["papers"]
            if p["status"] not in ("preprint", "own_upload", "zenodo")
            and (p["doi"] or websites.known(p["page"]))
        ]
        # They also ranked papers with the loose words of a term too high.
        term = review.as_phrase(tp.parse(topic)[0])[0] if old else ""
        if term:
            data["papers"] = review.ordered(data["papers"], term)
        self.results.emit(data)

    # ---- reading ----
    def lay_out(self, path):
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

    def read_words(self, path):
        """Find the place of every word, to highlight text on the pages.

        Arguments:
        path -- the PDF
        """
        self.jobs.start(
            "words",
            lambda job: iter([layout.words(path)]),
            lambda got: self.words_read.emit(str(path), got),
        )

    def is_laid_out(self, path):
        """Return True if a paper can be shown and summarised at once.

        Arguments:
        path -- the PDF
        """
        return reflow.is_ready(path, self.store.data / "layout")

    # ---- updates ----
    def look_for_update(self, asked=True):
        """Look for a newer version of the app.

        Arguments:
        asked -- True if the person pressed the button; False for the look
            once a day, which says nothing if it does not work
        """
        today = date.today().isoformat()
        settings = self.store.settings
        if not asked and (
            not settings["look_for_updates"]
            or settings["looked_for_update"] == today
        ):
            return

        def work(_job):
            """Ask, and yield the answer.

            Arguments:
            _job -- the running Job, which is not needed

            Returns:
            A generator of a Release or None.
            """
            try:
                yield update.look()
            except NotFound:
                yield None  # nothing was published yet
            except NetError:
                if asked:
                    raise

        def show(found):
            """Remember the day, and tell the window.

            Arguments:
            found -- a Release or None
            """
            self.store.save_settings(looked_for_update=today)
            self.update_found.emit(found, asked)

        def over(well):
            """Let the page say so if it did not work.

            Arguments:
            well -- False if there was a problem
            """
            if not well:
                self.update_problem.emit()

        self.jobs.start("update", work, show, over)

    def update(self, release):
        """Download and install a newer version.

        Arguments:
        release -- the Release
        """

        def work(job):
            """Do it, and yield when it is done.

            Arguments:
            job -- the running Job, which passes on how far it is

            Returns:
            A generator of (step, done, of).
            """

            def tell(step, done=0, of=0):
                """Say how far it is.

                Arguments:
                step -- one of the names in "update.steps"
                done, of -- how much of how much
                """
                job.step.emit((step, done, of))

            tell("download", 0, release.size)
            self.package = update.fetch(
                release, lambda done, of: tell("download", done, of)
            )
            tell("password")
            update.install(
                self.package, lambda percent: tell("install", percent, 100)
            )
            yield "ready", 1, 1

        def over(well):
            """Let the page say so if it did not work.

            Arguments:
            well -- False if there was a problem
            """
            if not well:
                self.update_problem.emit()

        def show(step):
            """Pass on how far it is.

            Arguments:
            step -- (step, done, of)
            """
            if step[0] == "ready":
                self.update_ready.emit()
            else:
                self.update_step.emit(*step)

        self.jobs.start("update", work, show, over)

    def replace(self):
        """Let the new version take over once the app has closed.

        Returns:
        True if it then starts by itself, as on Windows.
        """
        if WINDOWS:
            update.replace(self.package)
        return WINDOWS

    @property
    def look_name(self):
        """Return the look of the app: "light" or "dark"."""
        return self.store.settings["look"]

    @look_name.setter
    def look_name(self, name):
        """Keep another look.

        Arguments:
        name -- "light" or "dark"
        """
        self.store.save_settings(look=name)

    # ---- summary ----
    def sentences(self, path):
        """Return the sentences of the paper that is open.

        Arguments:
        path -- the PDF

        Returns:
        A list of Sentence objects, empty for a scan.
        """
        blocks, _ = reflow.prepare(path, self.store.data / "layout")
        return summary.sentences(reflow.to_text(blocks))

    def helper(self):
        """Return the model on this computer, or None if not set up yet."""
        if self.theirs is None:
            # A model in Ollama comes first: it is there already.
            name = ollama.choose(ollama.models() if ollama.wake() else [])
            self.theirs = ollama.Helper(name) if name else False
        if self.theirs:
            return self.theirs
        if not assistant.has_engine() or not assistant.has_model(self.models):
            return None
        if self.engine is None:
            self.engine = assistant.Helper(self.models)
        return self.engine

    def summarise(self, path, helper, found, parts, afresh=False):
        """Summarise in plain words, one question after the other.

        Arguments:
        path -- the PDF, so that a late answer is not shown at another one
        helper -- the local model
        found -- the sentences of the paper
        parts -- the questions to answer, from summary.PARTS
        afresh -- True for another summary than the last time
        """

        def work(job):
            """Answer each question and yield the points.

            Arguments:
            job -- the running Job
            """
            for part in parts:
                if job.stop:
                    return
                yield (part, *writing.summarise(helper, found, part, afresh))

        self.jobs.start(
            "helper", work, lambda got: self.summarised.emit(path, *got)
        )

    def ask(self, helper, found, question, before, ticket):
        """Answer a question about the paper.

        Arguments:
        helper -- the local model, or None for the paper's own sentences
        found -- the sentences of the paper
        question -- what the person asked
        before -- (question, answer) pairs from earlier
        ticket -- comes back with the answer, to know where it belongs
        """

        def work(_job):
            """Answer it.

            Arguments:
            _job -- the running Job, which is not needed

            Returns:
            A generator of one answer.
            """
            try:
                yield writing.answer(helper, found, question, before)
            except NetError as e:
                yield [], 0, str(e)

        # A lane of its own, so that it need not wait for the whole summary
        self.jobs.start(
            "talk", work, lambda got: self.answered.emit(ticket, *got)
        )

    def judge(self, helper, about, ticket):
        """Let the model judge an answer in the Academy.

        Arguments:
        helper -- the local model
        about -- (what was asked, a good answer, the points, the answer)
        ticket -- comes back with the result, to know where it belongs
        """

        def work(_job):
            """Judge it.

            Arguments:
            _job -- the running Job, which is not needed

            Returns:
            A generator of one (Feedback or None, problem).
            """
            try:
                yield feedback.judge(helper, *about), ""
            except NetError as e:
                yield None, str(e)

        self.jobs.start(
            "talk", work, lambda got: self.judged.emit(ticket, *got)
        )

    def explain(self, helper, text, around, title):
        """Let the model explain a text the person highlighted.

        Arguments:
        helper -- the local model
        text -- what was highlighted
        around -- the paragraph it stands in
        title -- the title of the paper
        """
        self.jobs.start(
            "explain",
            lambda job: iter([explain.ask(helper, text, around, title)]),
            lambda said: self.explained.emit(text, said),
        )

    def look_for_ollama(self):
        """Look again for a model in Ollama.

        Returns:
        True if there is one that is good enough.
        """
        self.theirs = None
        self.helper()
        return bool(self.theirs)

    def set_up_helper(self):
        """Install the engine and download the model, whichever is missing."""

        def work(job):
            """Do it, and yield how far it is.

            Arguments:
            job -- the running Job
            """
            if not assistant.has_engine():
                yield say("helper.installing")
                assistant.install_engine()
            if not assistant.has_model(self.models):
                yield from assistant.fetch_model(self.models, lambda: job.stop)

        self.jobs.start(
            "helper",
            work,
            self.helper_news.emit,
            lambda ok: self.helper_news.emit(self.helper() is not None),
        )

    def close(self):
        """Stop everything, because the window is closing."""
        self.look.stop()
        self.jobs.end_all()
        if self.engine:
            self.engine.stop()

    # ---- library ----
    def export(self, path, papers):
        """Write papers to a file for another program.

        Arguments:
        path -- a .ris or .csv file
        papers -- paper dictionaries

        Returns:
        An empty text, or why it could not be written.
        """
        try:
            if str(path).lower().endswith(".ris"):
                text = review.ris(papers)
                Path(path).write_text(text, "utf-8", newline="")
            else:
                self._export_table(path, papers)
        except OSError as e:
            return str(e)
        self.told.emit(say("library.exported"))
        return ""

    def _export_table(self, path, papers):
        """Write papers as a table.

        Arguments:
        path -- the .csv file
        papers -- paper dictionaries
        """
        rows = []
        for p in papers:
            e = self.store.entry(review.paper_key(p))
            own = e.judgement if e else {}
            rows.append(
                (
                    p["title"],
                    "; ".join(p["authors"]),
                    p["year"],
                    p["journal"],
                    p["doi"],
                    e.report.verdict if e and e.report else "",
                    e.pdf if e else "",
                    own.get("decision", ""),
                    own.get("notes", ""),
                )
            )
        guided_report.write_table(path, raw("library.columns"), rows)

    @staticmethod
    def evidence_html(report):
        """Return the evidence report as a page.

        Arguments:
        report -- a Report
        """
        return evidence.build(report)
