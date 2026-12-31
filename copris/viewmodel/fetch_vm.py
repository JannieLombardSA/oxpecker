"""VIEW-MODEL: brings the PDF of a paper into the library."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QStandardPaths, QTimer

from ..model import documents, download, filing, review
from ..model.words import say
from .jobs import Job

if TYPE_CHECKING:
    from .app_vm import AppViewModel

Paper = dict[str, Any]

LOOK_EVERY = 2000  # milliseconds between looks in the Downloads folder
WAIT_FOR = 20 * 60  # seconds to go on looking after a page was opened


class Fetcher:
    """Downloads PDFs, and links those that the person already has."""

    def __init__(self, app: AppViewModel) -> None:
        """Start with nothing to wait for.

        Arguments:
        app -- the AppViewModel
        """
        self.app = app
        self.busy_keys: set[str] = set()
        self.messages: dict[str, str] = (
            {}
        )  # paper key -> what came of the last download
        self.need_key: set[str] = (
            set()
        )  # papers a free OpenAlex key would bring
        self.awaited: dict[str, tuple[Paper, float]] = (
            {}
        )  # paper key -> (paper, since when)
        self.seen: set[Path] = set()  # new PDFs that were already looked at
        self.look = QTimer(app)
        self.look.setInterval(LOOK_EVERY)
        self.look.timeout.connect(self._look_for_downloads)

    def download(self, paper: Paper) -> None:
        """Fetch a paper that the person chose, and keep it.

        Arguments:
        paper -- the paper dictionary
        """
        key, sources = review.paper_key(paper), self.app.sources
        folder = self.app.folder
        filing.explain(folder)
        if key in self.busy_keys:
            return
        self.busy_keys.add(key)
        self.messages.pop(key, None)
        self.app.paper_changed.emit(key)
        self.app.jobs.start(
            "papers",
            lambda job: iter([download.fetch(paper, folder, sources)]),
            lambda got: self._downloaded(paper, *got),
            lambda ok: self._done_with(key),
        )

    def _downloaded(
        self, paper: Paper, path: str, outcome: str, text: str
    ) -> None:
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
            self.app.refused.emit(paper)
        if path:
            self.app.store.keep(paper)
            self.app.store.set_pdf(paper, path, text)
            self.app.told.emit(say("places.saved", folder=Path(path).parent))
            self.app.library_changed.emit()

    def _done_with(self, key: str) -> None:
        """Note that nothing is running for a paper any more.

        Arguments:
        key -- the paper's key
        """
        self.busy_keys.discard(key)
        self.app.paper_changed.emit(key)

    def try_again(self) -> None:
        """Offer downloads again, because the settings changed."""
        self.messages.clear()
        self.need_key.clear()

    @staticmethod
    def browser_folder() -> Path:
        """Return the folder where web browsers save files."""
        place = QStandardPaths.StandardLocation.DownloadLocation
        return Path(QStandardPaths.writableLocation(place))

    def wait_for(self, paper: Paper) -> None:
        """Watch the Downloads folder for a paper for a while.

        Arguments:
        paper -- the paper whose web page was opened
        """
        key = review.paper_key(paper)
        self.awaited[key] = (paper, time.time())
        folder = self.browser_folder().name
        self.messages[key] = say("download.waiting", folder=folder)
        self.look.start()
        self.app.paper_changed.emit(key)

    def _look_for_downloads(self) -> None:
        """Look for new PDFs, and see whether a paper is among them."""
        for key, (paper, since) in list(self.awaited.items()):
            if time.time() - since > WAIT_FOR:
                del self.awaited[key]
                self.messages.pop(key, None)
                self.app.paper_changed.emit(key)
        if not self.awaited:
            self.look.stop()
            return
        papers = [p for p, _ in self.awaited.values()]
        since = min(s for _, s in self.awaited.values())
        new = download.new_pdfs(self.browser_folder(), since)
        new = [p for p in new if p not in self.seen]
        if new:
            self.seen.update(new)
            self.app.jobs.start(
                "papers",
                lambda job: download.match(new, papers, self.app.folder),
                lambda got: self._found_download(*got),
            )

    def _found_download(self, paper: Paper, path: str, text: str) -> None:
        """Keep a paper that was downloaded in the web browser.

        Arguments:
        paper, path, text -- as returned by download.match()
        """
        key = review.paper_key(paper)
        self.awaited.pop(key, None)
        self.app.store.keep(paper)
        self.app.store.set_pdf(paper, path, text)
        self.messages[key] = say("download.found")
        self.app.changed(paper)
        self.app.told.emit(say("download.found_which", title=paper["title"]))

    def add_from_browser(self, paper: Paper, path: str) -> None:
        """Look whether a file from the app's own browser is the paper.

        Arguments:
        paper -- the paper whose page is open
        path -- the file, in a temporary place
        """

        def work(job: Job) -> Iterator[Any]:
            """Yield the paper if it is in the file.

            Arguments:
            job -- the running Job
            """
            got = list(download.match([path], [paper], self.app.folder))
            yield got[0] if got else None

        def show(got: Any) -> None:
            """Keep the paper, or say that this was another file.

            Arguments:
            got -- as in _found_download(), or None
            """
            if got:
                self._found_download(*got)
                self.app.in_browser.emit(say("browser.added"), True)
            else:
                self.app.in_browser.emit(say("browser.other"), False)

        self.app.jobs.start("papers", work, show)

    def attach(self, paper: Paper, path: str) -> str:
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
        self.app.store.keep(paper)
        self.app.store.set_pdf(paper, self._filed(paper, path), text)
        key = review.paper_key(paper)
        self.messages[key] = say("download.attached")
        self.app.changed(paper)
        return ""

    def _filed(self, paper: Paper, path: str) -> str:
        """Put a copy of a PDF from elsewhere in its proper place.

        Arguments:
        paper -- the paper dictionary
        path -- the PDF, which stays where it is

        Returns:
        The path of the copy, or of the PDF itself if that is in the folder
        of the app already, or if it can't be copied.
        """
        root = self.app.folder
        if root in Path(path).parents:
            return str(path)
        filing.explain(root)
        new = filing.free(filing.place_of(root, paper))
        moves = [filing.Move("", str(path), str(new), copied=True)]
        failed = filing.carry_out(root, moves, lambda _: None)
        return str(path) if failed else str(new)
