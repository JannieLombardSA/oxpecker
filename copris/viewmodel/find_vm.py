"""VIEW-MODEL: searching for papers, and what was found."""

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import author
from ..model import topic as tp
from ..model.review import DIRECT, INDIRECT, UNCLEAR

# How many answers of 100 papers to ask for, for each choice of depth
DEPTHS = (1, 2, 5, 10)
FILTERS = ("all", DIRECT, INDIRECT, UNCLEAR, "free")
EARLIER = 8  # how many earlier searches are offered


class FindViewModel(QObject):
    """The words of a search and its results."""

    changed = pyqtSignal()  # there are results to show
    busy = pyqtSignal(bool)  # a search started or stopped

    def __init__(self, app):
        """Start without results.

        Arguments:
        app -- the AppViewModel
        """
        super().__init__()
        self.app, self.data = app, None
        app.results.connect(self._results)
        app.jobs.busy.connect(self._busy)

    def earlier(self):
        """Return the topics that were searched for before."""
        return self.app.store.searches()[:EARLIER]

    def open_earlier(self, topic):
        """Show the results of an earlier search.

        Arguments:
        topic -- its topic
        """
        self.app.finder.open_search(topic)

    @staticmethod
    def suggest(text):
        """Work out the search words from a topic.

        Arguments:
        text -- what was typed

        Returns:
        (author, words that must be there, words beside them).
        """
        writer, rest = author.split(text)
        must, side = tp.to_text(*tp.parse(rest))
        return str(writer) if writer else "", must, side

    def search(self, topic, must, side, year, depth, by):
        """Start a search.

        Arguments:
        topic -- what was typed
        must, side -- the search words
        year -- the first year
        depth -- the place of the choice in DEPTHS
        by -- the author, or an empty text

        Returns:
        False if there is nothing to look for.
        """
        by = by.strip()
        if not topic or not (must.strip() or by):
            return False
        self.data = None
        self.app.finder.search(topic, must, side, year, DEPTHS[depth], by)
        return True

    def _busy(self, lane, on):
        """Pass on that a search started or stopped.

        Arguments:
        lane -- which lane started or stopped
        on -- True if it started
        """
        if lane == "search":
            self.busy.emit(on)

    def _results(self, data):
        """Keep what was found, also while the search goes on.

        Arguments:
        data -- the words, the papers and a note
        """
        self.data = data
        self.changed.emit()

    def papers(self, name):
        """Return the papers that a filter lets through.

        Arguments:
        name -- one of FILTERS
        """
        papers = self.data["papers"]
        if name == "all":
            return papers
        if name == "free":
            return [p for p in papers if p["free"]]
        return [p for p in papers if p["group"] == name]
