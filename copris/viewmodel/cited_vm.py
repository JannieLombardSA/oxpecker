"""VIEW-MODEL: the references of the paper that is open.

The list itself comes from the PDF. Nothing is looked up on the internet
before the person agrees, once for each paper or once and for all.
"""

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import cited, documents
from ..model.review import paper_key
from ..model.words import count, say

ALL = "all"
FILTERS = (ALL, cited.CERTAIN, cited.LIKELY, cited.MISSING)
KEEP_EVERY = 10  # answers between two savings


class CitedViewModel(QObject):
    """What a paper refers to, and what was found of it."""

    changed = pyqtSignal()  # draw everything again
    one_changed = pyqtSignal(int)  # only this reference is different
    ask = pyqtSignal(int)  # may this many be looked up?

    def __init__(self, app, projects_vm, guided_vm):
        """Start without a paper.

        Arguments:
        app -- the AppViewModel
        projects_vm -- the ProjectsViewModel
        guided_vm -- the GuidedViewModel
        """
        super().__init__()
        self.app, self.projects = app, projects_vm
        self.guided = guided_vm
        self.paper, self.path = None, ""
        self.items = None  # None until the list was read
        self.busy = False  # True while they are looked up
        self.asked = set()  # the papers the person was asked about
        self.show = ALL

    @property
    def key(self):
        """Return the key of the paper that is open."""
        return paper_key(self.paper)

    # ---- the list ----
    def open(self, paper, path):
        """Prepare for another paper.

        Arguments:
        paper -- the paper dictionary
        path -- its PDF
        """
        self.app.jobs.stop("cited")
        self.paper, self.path, self.show = paper, path, ALL
        self.items, self.busy = None, False

    def start(self):
        """Show the references, and read them if that was not done yet."""
        if self.items is not None:
            self._offer()
            return
        kept = self.app.store.cited(self.key)
        if kept is not None:
            self.items = cited.unpack(kept)
            self.changed.emit()
            self._offer()
            return
        self.changed.emit()
        path = self.path

        def work(_job):
            """Read the list from the PDF.

            Arguments:
            _job -- the running Job

            Returns:
            A generator of one list of Cited.
            """
            yield cited.split(documents.read_text(path))

        def show(items):
            """Show the list.

            Arguments:
            items -- a list of Cited
            """
            if path == self.path:
                self.items = items
                self._keep()
                self.changed.emit()
                self._offer()

        def over(well):
            """Show an empty list if the text could not be read.

            Arguments:
            well -- False if there was a problem
            """
            if not well and path == self.path:
                self.items = []
                self.changed.emit()

        self.app.jobs.start("cited", work, show, over)

    def _keep(self):
        """Keep the list with the paper."""
        self.app.store.save_cited(self.key, [i.packed() for i in self.items])

    @property
    def left(self):
        """Return how many references were not looked up yet."""
        return sum(i.match == cited.LATER for i in self.items or [])

    def _offer(self):
        """Look the references up, or ask whether that is wanted."""
        if not self.left or self.busy or self.key in self.asked:
            return
        self.asked.add(self.key)
        if self.app.store.settings["look_up_cited"]:
            self.look_up()
        else:
            self.ask.emit(self.left)

    def answer(self, yes, always):
        """Take the answer to the question in "ask".

        Arguments:
        yes -- True to look them up
        always -- True to do that from now on without asking
        """
        if always:
            self.app.store.save_settings(look_up_cited=yes)
        if yes:
            self.look_up()

    # ---- looking up ----
    def look_up(self):
        """Look up every reference that was not looked up yet."""
        if self.busy or not self.left:
            return
        self.busy = True
        self.changed.emit()
        path, items = self.path, self.items
        todo = [i for i, c in enumerate(items) if c.match == cited.LATER]
        # The job works on copies: the window reads the list meanwhile.
        copies = cited.unpack([items[i].packed() for i in todo])
        finder = cited.Finder(self.app.sources)
        doi = self.paper.get("doi", "")
        done = [0]

        def work(job):
            """Look them up, one after the other.

            Arguments:
            job -- the running Job

            Returns:
            A generator of (place in the list, Cited).
            """
            for place, one in finder.look(copies, doi):
                yield todo[place], one
                if job.stop:
                    return

        def show(got):
            """Show what was found.

            Arguments:
            got -- (place in the list, Cited)
            """
            if path != self.path:
                return  # another paper was opened meanwhile
            place, one = got
            items[place] = cited.Cited(**one.packed())
            done[0] += 1
            if done[0] % KEEP_EVERY == 0:
                self._keep()
            self.one_changed.emit(place)

        def over(_well):
            """Keep everything.

            Arguments:
            _well -- False if there was a problem
            """
            if path == self.path:
                self.busy = False
                self._keep()
                self.changed.emit()

        self.app.jobs.start("cited", work, show, over)

    # ---- showing ----
    def head(self):
        """Return the line above the list."""
        if self.items is None:
            return say("cited.reading")
        if not self.items:
            return say("cited.none")
        n = len(self.items)
        if self.busy:
            return say("cited.busy", n=n - self.left, of=n)
        if self.left == n:
            return count("cited.not_yet", n)
        found = [sum(i.match == m for i in self.items) for m in FILTERS[1:]]
        return say("cited.result", n=n, a=found[0], b=found[1], c=found[2])

    def shown(self):
        """Return the places in the list that pass the filter."""
        return [
            i
            for i, one in enumerate(self.items or [])
            if self.show in (ALL, one.match)
        ]

    def set_show(self, name):
        """Show all references, or those with one result.

        Arguments:
        name -- one of FILTERS
        """
        self.show = name
        self.changed.emit()

    def badge(self, one):
        """Return the words and the tone that say how sure the app is.

        Arguments:
        one -- the Cited
        """
        tones = {cited.CERTAIN: "good", cited.LIKELY: "warn"}
        return say(f"cited.match.{one.match}"), tones.get(one.match, "")

    @staticmethod
    def doubtful(one):
        """Return True if the person must say whether it is right.

        Arguments:
        one -- the Cited
        """
        return one.match == cited.LIKELY

    # ---- what the person does ----
    def settle(self, place, right):
        """Take what the person says about a doubtful match.

        Arguments:
        place -- its place in the list
        right -- True if it is the paper that is meant
        """
        one = self.items[place]
        one.match = cited.CERTAIN if right else cited.MISSING
        if not right:
            one.paper = {}
        self._keep()
        self.changed.emit()

    def add_to_project(self, number, paper, section=""):
        """Put a paper in a project.

        Arguments:
        number -- the project
        paper -- the paper dictionary
        section -- a section of it, or an empty text
        """
        self.projects.add_papers(number, [paper], section)
        self.app.told.emit(say("cited.in_project"))

    def add_to_review(self, number, paper):
        """Put a paper in a literature review.

        Arguments:
        number -- the review
        paper -- the paper dictionary
        """
        title = self.paper["title"]
        new = self.guided.add_cited(number, paper, title)
        self.app.told.emit(
            say("cited.in_review" if new else "cited.in_review_before")
        )
