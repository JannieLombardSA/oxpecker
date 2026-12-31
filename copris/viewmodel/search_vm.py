"""VIEW-MODEL: searches for papers on a topic."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from ..model import author, review, websites
from ..model import topic as tp
from ..model.words import say
from .jobs import Job

if TYPE_CHECKING:
    from .app_vm import AppViewModel


FEW = 3  # with fewer papers on a topic, one of its words may be a name
SHOW_EVERY = 2  # show results after every second answer, to stay quick


class Finder:
    """Searches in OpenAlex and Zenodo, and keeps what was found."""

    def __init__(self, app: AppViewModel) -> None:
        """Remember the logic that all pages share.

        Arguments:
        app -- the AppViewModel
        """
        self.app = app

    def search(
        self,
        topic: str,
        must: str,
        side: str,
        year: int,
        pages: int,
        by: str = "",
    ) -> bool:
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
        sources = self.app.sources
        about = {"topic": topic, "must": must, "side": side, "year": year}
        about["by"] = by

        def ask(
            job: Job, run: review.Search, plan: list[Any]
        ) -> Iterator[Any]:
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

        def work(job: Job) -> Iterator[Any]:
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
                    names, sides = tp.parse(topic)
                    run = review.Search(sources, names, sides, year)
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

        return self.app.jobs.start("search", work, self._searched)

    def _searched(self, data: dict[str, Any]) -> None:
        """Show the results, and remember them when they are complete.

        Arguments:
        data -- the words, the papers and a note
        """
        if data.get("final"):
            self.app.store.save_search(data["topic"], data)
        self.app.results.emit(data)

    def open_search(self, topic: str) -> None:
        """Show an earlier search again.

        Arguments:
        topic -- what was typed
        """
        data = self.app.store.search(topic)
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
        self.app.results.emit(data)
