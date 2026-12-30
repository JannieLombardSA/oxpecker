"""VIEW-MODEL: the summary of the paper that is open."""

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import projects, summary
from ..model.review import paper_key
from ..model.system import WINDOWS
from ..model.words import count, say
from .answers import as_text

# On Windows the engine comes with the app.
NEED = "summary.need_size_windows" if WINDOWS else "summary.need_size"
QUICK, PLAIN = "quick", "plain"


class SummaryViewModel(QObject):
    """What is it about, what did they do, find and say."""

    changed = pyqtSignal()  # draw everything again
    ready = pyqtSignal()  # the sentences of the paper are there
    # The set-up of a model: words, how much of how much, still running
    news = pyqtSignal(str, int, int, bool)

    def __init__(self, app, projects_vm):
        """Start without a paper.

        Arguments:
        app -- the AppViewModel
        projects_vm -- the ProjectsViewModel
        """
        super().__init__()
        self.app, self.projects = app, projects_vm
        self.paper, self.path, self.found = None, "", None
        self.helper, self.kind = None, PLAIN
        self.plain, self.dropped = {}, 0
        self.begun = False  # True once the model was asked for this paper
        self.waiting = False  # True until the paper is worked out
        self.wanted = False  # True if the summary itself must be shown
        app.laid_out.connect(self._laid_out)
        app.summarised.connect(self._part_ready)
        app.helper_news.connect(self._news)

    # ---- the paper ----
    def open(self, paper, path):
        """Prepare for another paper.

        Arguments:
        paper -- the paper dictionary
        path -- its PDF
        """
        self.paper, self.path, self.found = paper, path, None
        self.plain, self.dropped = {}, 0
        self.begun = self.waiting = self.wanted = False
        # A summary of the paper before this one may still be running. The
        # set-up may too, but that must go on.
        if self.helper:
            self.app.jobs.stop("helper")

    def read(self):
        """Read the paper. "ready" follows when that is done."""
        if self.found is None:
            if not self.app.is_laid_out(self.path):
                # The reader is working it out. This goes on when it is done.
                self.waiting = True
                self.changed.emit()
                return
            self.waiting = False
            self.found = self.app.sentences(self.path)
            self.helper = self.app.helper()
            self.ready.emit()
        self._begin()
        self.changed.emit()

    def start(self):
        """Read the paper and summarise it."""
        self.wanted = True
        self.read()

    def _begin(self):
        """Let the model summarise, once for each paper."""
        if (
            self.wanted
            and self.helper
            and self.found
            and self.kind == PLAIN
            and not self.begun
        ):
            self.begun = True
            self.app.summarise(self.path, self.helper, self.found)

    def _laid_out(self, path, *_):
        """Go on once the paper is worked out.

        Arguments:
        path -- the PDF it is about
        _ -- its parts and pictures, which are not needed here
        """
        if path == self.path and self.waiting:
            self.read()

    def set_kind(self, kind):
        """Show the key sentences or the summary in plain words.

        Arguments:
        kind -- QUICK or PLAIN
        """
        self.kind = kind
        self._begin()
        self.changed.emit()

    def _part_ready(self, path, part, points, dropped):
        """Keep the answer to one question as soon as it is there.

        Arguments:
        path -- the PDF the answer is about
        part -- one of summary.PARTS
        points -- the points that passed the check
        dropped -- how many did not
        """
        if path != self.path:
            return  # the person has opened another paper since
        self.plain[part] = points
        self.dropped += dropped
        if self.kind == PLAIN:
            self.changed.emit()

    # ---- what to show ----
    @property
    def can_choose(self):
        """Return True if there are two kinds of summary to choose from."""
        return bool(self.helper and self.found)

    @property
    def needs_model(self):
        """Return True if a model must still be set up."""
        return bool(self.found) and not self.helper

    @property
    def _shown(self):
        """Return which kind is shown now."""
        return self.kind if self.helper else QUICK

    def help(self):
        """Return the line that says what is shown."""
        if self.found is None:
            return say("summary.working")
        if not self.found:
            return say("summary.no_text")
        return say(f"summary.{self._shown}_help")

    def parts(self):
        """Return a list of (title, points).

        The points are None while the model is busy with them.
        """
        if not self.found:
            return []
        if self._shown == QUICK:
            parts = summary.quick(self.found)
        else:
            parts = {part: self.plain.get(part) for part in summary.PARTS}
        return [(say(f"summary.{k}"), v) for k, v in parts.items()]

    def notes(self):
        """Return what must be said below the summary."""
        if not self.found or self._shown == QUICK:
            return []
        out = []
        if any(not p.sources for v in self.plain.values() for p in v):
            out.append(say("summary.no_page"))
        if self.dropped:
            out.append(count("summary.dropped", self.dropped))
        return out

    # ---- setting up a model ----
    @property
    def setting_up(self):
        """Return True while a model is being set up."""
        return not self.helper and "helper" in self.app.jobs.running

    @staticmethod
    def need():
        """Return how much has to be downloaded, in words."""
        return say(NEED)

    def look_for_model(self):
        """Look for a model that the person already has in Ollama."""
        if self.app.look_for_ollama():
            self._news(True)
        else:
            self.news.emit(say("summary.no_ollama"), 0, 0, self.setting_up)

    def set_up(self):
        """Install and download what is missing."""
        self.news.emit(self.need(), 0, 0, True)
        self.app.set_up_helper()

    def _news(self, news):
        """Pass on how the set-up goes.

        Arguments:
        news -- words, (done, total) in MB, True when it is ready, or False
        """
        if news is True:
            self.helper = self.app.helper()
            self.app.told.emit(say("summary.got"))
            if self.found is not None:
                self._begin()
                self.changed.emit()
        elif news is False:
            self.news.emit(say("summary.not_got"), 0, 0, False)
        elif isinstance(news, str):
            self.news.emit(news, 0, 0, True)
        else:
            done, total = news
            text = say("summary.getting", done=done, total=total)
            self.news.emit(text, done, total, True)

    # ---- keeping it ----
    @property
    def _is_plain(self):
        """Return True if what is shown was written by the model."""
        return bool(self._shown == PLAIN and self.plain)

    def as_text(self):
        """Return the summary as plain text with page numbers."""
        found = self.found or []
        parts = self.plain if self._is_plain else summary.quick(found)
        lines = [self.paper["title"]]
        for part in summary.PARTS:
            if parts.get(part):
                lines += ["", say(f"summary.{part}")]
                lines.append(as_text(parts[part]))
        return "\n".join(lines)

    def add_to(self, number):
        """Put the summary in a project.

        Arguments:
        number -- the project
        """
        kind = projects.AI if self._is_plain else projects.PAPER
        self.projects.add_note(kind, self.as_text(), self.paper, 0, number)
        self.app.told.emit(say("project.summary_saved"))

    def add_to_notes(self):
        """Add the summary to the person's notes on this paper."""
        key = paper_key(self.paper)
        entry = self.app.store.entry(key)
        own = dict(entry.judgement) if entry else {}
        own["notes"] = f"{own.get('notes', '')}\n\n{self.as_text()}".strip()
        self.app.store.save_judgement(key, own)
        self.app.told.emit(say("summary.saved"))
