"""VIEW-MODEL: the summary of the paper that is open.

A summary takes the model a while, so it is kept with the paper. Each part
is kept as soon as it is there. After a break only the rest is made.
"""

from datetime import date

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import ai_log, projects, summary
from ..model.review import paper_key
from ..model.words import count, say
from .answers import as_text, pack, unpack

QUICK, PLAIN = "quick", "plain"


class SummaryViewModel(QObject):
    """What is it about, what did they do, find and say."""

    changed = pyqtSignal()  # draw everything again
    ready = pyqtSignal()  # the sentences of the paper are there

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
        self.growing = {}  # the part that is being written now
        self.by, self.when = "", ""  # which model wrote it, on which day
        self.begun = False  # True once the model was asked for this paper
        self.afresh = False  # True while another summary is being made
        self.waiting = False  # True until the paper is worked out
        self.wanted = False  # True if the summary itself must be shown
        app.laid_out.connect(self._laid_out)
        app.summarised.connect(self._part_ready)
        app.summarising.connect(self._part_grows)
        app.setup.ready.connect(self._model_ready)

    # ---- the paper ----
    def open(self, paper, path):
        """Prepare for another paper.

        Arguments:
        paper -- the paper dictionary
        path -- its PDF
        """
        self.paper, self.path, self.found = paper, path, None
        self.begun = self.waiting = self.wanted = self.afresh = False
        self._recall()
        # A summary of the paper before this one may still be running. The
        # set-up may too, but that must go on.
        if self.helper:
            self.app.jobs.stop("helper")

    def _recall(self):
        """Take the summary that was made before, if there is one."""
        kept = self.app.store.summary(paper_key(self.paper))
        parts = kept.get("parts", {})
        self.plain = {k: unpack(v) for k, v in parts.items()}
        self.dropped = kept.get("dropped", 0)
        self.by, self.when = kept.get("by", ""), kept.get("when", "")

    def _keep(self):
        """Keep the summary with the paper."""
        self.app.store.save_summary(
            paper_key(self.paper),
            {
                "parts": {k: pack(v) for k, v in self.plain.items()},
                "dropped": self.dropped,
                "by": self.by,
                "when": self.when,
            },
        )

    @property
    def _left(self):
        """Return the questions that have no answer yet."""
        return [part for part in summary.PARTS if part not in self.plain]

    def read(self):
        """Read the paper. "ready" follows when that is done."""
        if self.found is None:
            if not self.app.is_laid_out(self.path):
                # The reader is working it out. This goes on when it is done.
                self.waiting = True
                self.changed.emit()
                return
            self.waiting = False
            self.found = self.app.model.sentences(self.path)
            self.helper = self.app.model.helper()
            self.ready.emit()
        self._begin()
        self.changed.emit()

    def start(self):
        """Show the summary, and make it if that was not done before."""
        self.wanted = True
        if self.kind == PLAIN and not self._left:
            self.changed.emit()  # nothing has to be read or asked
        else:
            self.read()

    def again(self):
        """Make another summary, because this one is not good enough.

        The old one is only replaced when the new one is complete.
        """
        self.plain, self.dropped, self.begun = {}, 0, False
        self.afresh = self.wanted = True
        self.read()

    def _begin(self):
        """Let the model summarise, once for each paper."""
        if (
            self.wanted
            and self.helper
            and self.found
            and self.kind == PLAIN
            and self._left
            and not self.begun
        ):
            self.begun = True
            self.by = self.helper.name
            self.when = date.today().isoformat()
            self._record(ai_log.SUMMARY)
            self.app.model.summarise(
                self.path, self.helper, self.found, self._left, self.afresh
            )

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
        self.start()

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
        self.growing = {}
        self.dropped += dropped
        if not self._left:
            self.afresh = False
        if not self.afresh:
            self._keep()
        if self.kind == PLAIN:
            self.changed.emit()

    def _part_grows(self, path, part, points):
        """Show what the model has written of a part so far.

        Arguments:
        path -- the PDF the answer is about
        part -- one of summary.PARTS
        points -- the points that passed the check until now
        """
        if path == self.path and part not in self.plain:
            self.growing = {part: points}
            if self.kind == PLAIN:
                self.changed.emit()

    # ---- what to show ----
    @property
    def can_choose(self):
        """Return True if there are two kinds of summary to choose from."""
        return bool((self.helper and self.found) or not self._left)

    @property
    def can_repeat(self):
        """Return True if there is a finished summary to make again."""
        return self._is_plain and not self._left

    @property
    def _shown(self):
        """Return which kind is shown now."""
        return self.kind if self.helper or not self._left else QUICK

    def help(self):
        """Return the line that says what is shown."""
        if self._is_plain:
            return say("summary.plain_help")
        if self.found is None:
            return say("summary.working")
        if not self.found:
            return say("summary.no_text")
        return say(f"summary.{self._shown}_help")

    def parts(self):
        """Return a list of (title, points, is_busy).

        The points are None if the model has not written any yet.
        """
        if not self.found and not self._is_plain:
            return []
        if self._shown == QUICK:
            parts = summary.quick(self.found)
        else:
            parts = {**dict.fromkeys(summary.PARTS), **self.growing}
            parts |= self.plain
        busy = self._shown == PLAIN
        return [
            (say(f"summary.{k}"), v, busy and k not in self.plain)
            for k, v in parts.items()
        ]

    def notes(self):
        """Return what must be said below the summary."""
        if not self._is_plain:
            return []
        out = [say("summary.made", name=self.by, when=self.when)]
        if any(not p.sources for v in self.plain.values() for p in v):
            out.append(say("summary.no_page"))
        if self.dropped:
            out.append(count("summary.dropped", self.dropped))
        return out

    def _model_ready(self):
        """Go on with the model that was set up just now."""
        self.helper = self.app.model.helper()
        if self.found is not None:
            self._begin()
            self.changed.emit()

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

    def _record(self, what, detail=""):
        """Record that the model was used, or that its words were taken.

        Arguments:
        what -- a name from ai_log.py
        detail -- where the words went, or an empty text
        """
        key, title = paper_key(self.paper), self.paper["title"]
        self.app.store.ai.add(key, title, what, self.by, detail)

    def copied(self):
        """Record a copy, and return what to tell the person."""
        if not self._is_plain:
            return say("summary.copied")
        self._record(ai_log.COPIED, say("ai.the_summary"))
        return say("ai.copied")

    def add_to(self, number, section=""):
        """Put the summary in a project.

        Arguments:
        number -- the project
        section -- one of its sections, or an empty text
        """
        kind = projects.AI if self._is_plain else projects.PAPER
        self.projects.add_note(
            kind, self.as_text(), self.paper, 0, number, section
        )
        if self._is_plain:
            self._record(ai_log.KEPT, say("ai.in_project"))
        self.app.told.emit(say("project.summary_saved"))

    def add_to_notes(self):
        """Add the summary to the person's notes on this paper."""
        key = paper_key(self.paper)
        entry = self.app.store.entry(key)
        own = dict(entry.judgement) if entry else {}
        own["notes"] = f"{own.get('notes', '')}\n\n{self.as_text()}".strip()
        self.app.store.save_judgement(key, own)
        if self._is_plain:
            self._record(ai_log.KEPT, say("ai.in_notes"))
        self.app.told.emit(say("summary.saved"))
