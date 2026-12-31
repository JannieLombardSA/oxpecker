"""VIEW-MODEL: checks papers against the records."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..model import checker, documents, identify, review
from ..model.findings import Level
from ..model.net import NetError
from ..model.words import say
from .jobs import Job

if TYPE_CHECKING:
    from .app_vm import AppViewModel

Paper = dict[str, Any]


class Checks:
    """Checks papers against the records, and keeps the results."""

    def __init__(self, app: AppViewModel) -> None:
        """Remember the logic that all pages share.

        Arguments:
        app -- the AppViewModel
        """
        self.app = app

    def check(self, paper: Paper, again: bool = False) -> None:
        """Check a paper against the records. This does not save it.

        Arguments:
        paper -- the paper dictionary
        again -- True to check even if it was checked before
        """
        key = review.paper_key(paper)
        known = self.app.store.entry(key)
        if known and known.report and not again:
            return
        sources, watch = self.app.sources, self.app.store.watch
        text = self.app.store.full_text(key)
        self.app.jobs.start(
            "papers",
            lambda job: iter(
                [checker.check(sources, paper["doi"], None, text, watch)]
            ),
            lambda report: self._checked(paper, report, text),
        )

    def _checked(self, paper: Paper, report: Any, text: str = "") -> None:
        """Keep the result of a check.

        Arguments:
        paper -- the paper dictionary
        report -- its Report
        text -- the text of the PDF that was used, or an empty text
        """
        if not paper["doi"]:
            report.title = paper["title"]
        self.app.store.save_report(paper, report, text)
        self.app.paper_changed.emit(review.paper_key(paper))

    def check_text(self, text: str) -> None:
        """Find the paper that someone typed, and open it.

        Arguments:
        text -- a DOI, a web link or a title
        """
        text, sources = text.strip(), self.app.sources
        if not text:
            return
        dois = documents.find_dois(text)

        def work(job: Job) -> Iterator[Any]:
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

        self.app.jobs.start("search", work, self._found)

    def _found(self, got: Any) -> None:
        """Open the paper, or let the person choose.

        Arguments:
        got -- one paper dictionary, or a list of them
        """
        if isinstance(got, dict):
            self.app.opened.emit(got)
        else:
            self.app.choices.emit(got)

    def check_pdf(
        self, path: str, chosen: Paper | None = None, is_sure: bool = False
    ) -> None:
        """Check a paper from its PDF, and open it.

        Arguments:
        path -- the PDF
        chosen -- the paper that the person chose for it, or None
        is_sure -- True if the person was asked already which paper it is
        """
        sources, watch = self.app.sources, self.app.store.watch

        def run(job: Job) -> Iterator[Any]:
            """Read the PDF, find its record and check it.

            Arguments:
            job -- the running Job

            Returns:
            A generator of one row: the paper, its report and its text. If
            it could be one of several papers, the report is None.
            """
            job.said.emit(say("paper.checking"))
            text = documents.read_text(path)
            found = identify.Found()
            if not is_sure:
                found = identify.identify(sources, path, text)
            if found.choices:
                yield [review.basic_paper(w) for w in found.choices], None, ""
                return
            name = Path(path).stem
            paper = chosen or review.basic_paper(
                found.work or {"display_name": name}
            )
            paper["id"] = paper["id"] or name
            report = checker.check(sources, paper["doi"], None, text, watch)
            yield paper, report, text

        self.app.jobs.start(
            "search", run, lambda got: self._pdf_checked(path, *got)
        )

    def pdf_is(self, path: str, paper: Paper) -> None:
        """Go on with a PDF, now that the person said which paper it is.

        Arguments:
        path -- the PDF
        paper -- the paper dictionary, or None if it was not on the list
        """
        self.check_pdf(path, paper, True)

    def _pdf_checked(
        self, path: str, paper: Paper, report: Any, text: str
    ) -> None:
        """Keep and open a paper that came from a PDF.

        Arguments:
        path -- the PDF
        paper, report, text -- what was found, or a list of papers without a
            report if the person must choose
        """
        if report is None:
            self.app.pdf_in_doubt.emit(path, paper)
            return
        self.app.store.set_pdf(paper, path, text)
        self._checked(paper, report, text)
        self.app.opened.emit(paper)

    def check_list(self, path: str) -> str:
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

    def recheck_library(self) -> None:
        """Check every paper in the library for new retractions."""
        self._check_many(
            [e.key for e in self.app.store.library() if e.paper["doi"]]
        )

    def _check_many(self, dois: list[str]) -> None:
        """Check papers one after the other.

        Arguments:
        dois -- their DOIs
        """
        sources, watch, total = (
            self.app.sources,
            self.app.store.watch,
            len(dois),
        )
        texts = {d: self.app.store.full_text(d) for d in dois}
        known = {d: self.app.store.entry(d) for d in dois}
        done = []

        def work(job: Job) -> Iterator[Any]:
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

        def step(got: Any) -> None:
            """Keep one result.

            Arguments:
            got -- (paper, report)
            """
            done.append(got)
            self._checked(*got)
            self.app.list_checked.emit(done, False)

        def end(ok: bool) -> None:
            """Tell the person how it ended.

            Arguments:
            ok -- True if nothing went wrong
            """
            bad = sum(r.level >= Level.SERIOUS for _, r in done)
            self.app.list_checked.emit(done, True)
            if ok:
                self.app.told.emit(say("library.rechecked", bad=bad))

        self.app.jobs.start("search", work, step, end)
