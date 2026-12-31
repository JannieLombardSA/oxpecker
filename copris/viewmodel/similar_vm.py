"""VIEW-MODEL: text in the document that is the same as in a source."""

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import manuscript, similarity
from ..model.store import now
from ..model.words import count, say

LANE = "similar"
PHRASES = 60  # that are looked up online at a time
LONG = 9  # words of each phrase


class SimilarViewModel(QObject):
    """Compares the open document with the library, and with the internet."""

    changed = pyqtSignal()

    def __init__(self, write):
        """Start without a result.

        Arguments:
        write -- the WriteViewModel
        """
        super().__init__()
        self.write, self.app = write, write.app
        self.path = None  # the document the result is about
        self.waiting = False  # True until the document is saved
        self.forget()
        write.changed.connect(self._other)

    def forget(self):
        """Throw the result away."""
        self.passages, self.text, self.when = [], "", ""
        self.compared = self.unread = 0  # papers with and without a text
        self.online = ""  # what came of looking online, in words
        self.progress = ""

    def _other(self):
        """Throw the result away if another document was opened."""
        if self.path != self.write.path:
            self.app.jobs.stop(LANE)
            self.forget()
            self.changed.emit()

    @property
    def is_busy(self):
        """Return True while it is comparing."""
        return LANE in self.app.jobs.running

    # ---- in the library ----
    def _sources(self):
        """Return everything on this computer to compare with.

        Returns:
        A list of similarity.Source: the papers in the library, and what the
        language model wrote about them.
        """
        store, out = self.app.store, []
        self.compared = self.unread = 0
        for entry in store.library():
            title, text = entry.paper["title"], store.full_text(entry.key)
            self.compared += bool(text)
            self.unread += not text
            text = text or entry.paper.get("abstract") or ""
            if text:
                kind = similarity.PAPER
                one = similarity.Source(title, text, kind, entry.paper)
                out.append(one)
            for text in self._by_model(entry.key):
                kind = similarity.AI
                out.append(similarity.Source(title, text, kind, entry.paper))
        return out

    def _by_model(self, key):
        """Return what the language model wrote about a paper.

        Arguments:
        key -- the paper's key

        Returns:
        A list of texts.
        """
        out = []
        for points in self.app.store.summary(key).get("parts", {}).values():
            out.append(" ".join(p[0] for p in points))
        for entry in self.app.store.talk(key):
            if entry.get("said"):
                out.append(entry["said"])
            if entry.get("points") and not entry.get("near"):
                out.append(" ".join(p[0] for p in entry["points"]))
        return out

    def check(self):
        """Compare the document with everything on this computer."""
        if self.is_busy or not self.write.is_open:
            return
        if (self.write.dirty or self.write.saving) and not self.waiting:
            # First let the editor give what was typed last.
            self.waiting = True
            self.write.news.connect(self._go_on)
            self.write.save()
            return
        self.waiting = False
        self.forget()
        self.path = self.write.path
        self.text = manuscript.text_of(self.write.data)
        text, sources = self.text, self._sources()

        def work(job):
            """Compare, and yield the passages.

            Arguments:
            job -- the running Job
            """
            yield similarity.compare(text, sources, lambda: job.stop)

        self.progress = say("similar.busy")
        self.app.jobs.start(LANE, work, self._found, self._ended)
        self.changed.emit()

    def _go_on(self):
        """Compare once the document is saved."""
        if not self.write.saving:
            self.write.news.disconnect(self._go_on)
            self.check()

    def _found(self, passages):
        """Keep the passages.

        Arguments:
        passages -- a list of similarity.Passage
        """
        self.passages, self.when = passages, now()

    def _ended(self, _well=True):
        """Show the result.

        Arguments:
        _well -- False if something went wrong, which was told already
        """
        self.progress = ""
        self.changed.emit()

    # ---- online ----
    def look_online(self):
        """Look phrases of the document up in open papers."""
        if self.is_busy or not self.when:
            return
        chosen, whole = similarity.phrases(
            self.text, self.passages, PHRASES, LONG
        )
        sources = self.app.sources

        def work(job):
            """Look the phrases up one by one, and yield each answer.

            Arguments:
            job -- the running Job
            """
            for n, (start, end, phrase) in enumerate(chosen, 1):
                if job.stop:
                    return
                yield n, start, end, phrase, sources.with_phrase(phrase)

        self.asked, self.online = 0, ""
        self.hits = []

        def one(step):
            """Take the answer about one phrase.

            Arguments:
            step -- its number, place, words, and the papers with it
            """
            n, start, end, phrase, papers = step
            self.asked = n
            if papers:
                self.hits.append((start, end, phrase, papers))
            self.progress = say("similar.asking", n=n, of=len(chosen))
            self.changed.emit()

        self.progress = say("similar.asking", n=0, of=len(chosen))
        self.app.jobs.start(
            LANE, work, one, lambda well=True: self._asked(whole, well)
        )
        self.changed.emit()

    def _asked(self, whole, well):
        """Put what was found online with the rest.

        Arguments:
        whole -- how many sentences could have been looked up
        well -- False if a service gave no answer
        """
        for start, end, phrase, papers in self.hits:
            self.passages.append(
                similarity.found_online(self.text, start, end, phrase, papers)
            )
        self.passages.sort(key=lambda p: p.start)
        self.online = say("similar.asked", n=self.asked, of=whole)
        self.online += " " + count("similar.online_hits", len(self.hits))
        if not well:
            self.online += " " + say("similar.broken_off")
        self._ended()

    def stop(self):
        """Do not go on."""
        self.app.jobs.stop(LANE)

    # ---- what to show ----
    def summary(self):
        """Return the result in one line, or an empty text."""
        if not self.when:
            return ""
        got, whole = similarity.share(self.text, self.passages)
        n = sum(p.state != similarity.FINE for p in self.passages)
        if not n:
            return say("similar.none")
        return count("similar.found", n, words=got, of=whole)

    def about(self):
        """Return what was compared, and what was not."""
        out = [count("similar.compared", self.compared, when=self.when)]
        if self.unread:
            out.append(count("similar.unread", self.unread))
        if self.online:
            out.append(self.online)
        return " ".join(out)

    def ordered(self):
        """Return the passages, those that need attention first."""
        order = (
            similarity.BARE,
            similarity.NO_MARKS,
            similarity.NO_SOURCE,
            similarity.FINE,
        )
        return sorted(self.passages, key=lambda p: order.index(p.state))
