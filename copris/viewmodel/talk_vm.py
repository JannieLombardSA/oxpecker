"""VIEW-MODEL: a conversation about the paper that is open."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, pyqtSignal

from ..model import ai_log, explain, projects
from ..model.review import paper_key
from ..model.words import count, say
from .answers import as_text, pack, unpack

if TYPE_CHECKING:
    from .app_vm import AppViewModel
    from .projects_vm import ProjectsViewModel
    from .summary_vm import SummaryViewModel

Entry = dict[str, Any]  # a question with its answer
SHORT = 120  # letters of a highlighted text that are repeated


class TalkViewModel(QObject):
    """The questions and answers. They are kept with the paper.

    An entry is a dictionary with "question" and, once there is an answer,
    any of "points", "said", "terms", "note" and "small".
    """

    changed = pyqtSignal()  # draw the conversation again
    asked = pyqtSignal()  # a question was added
    grew = pyqtSignal()  # the model wrote more of the answer
    replied = pyqtSignal()  # its answer was added

    def __init__(
        self,
        app: AppViewModel,
        summary: SummaryViewModel,
        projects_vm: ProjectsViewModel,
    ) -> None:
        """Start without a paper.

        Arguments:
        app -- the AppViewModel
        summary -- the SummaryViewModel, which reads the paper
        projects_vm -- the ProjectsViewModel
        """
        super().__init__()
        self.app, self.projects = app, projects_vm
        self.summary: Any = summary  # a file without type hints yet
        self.key = ""
        self.entries: list[Entry] = []
        self.pending: Entry | None = (
            None  # the entry that waits for its answer
        )
        self.asked_at = 0.0
        summary.ready.connect(self._go_on)
        app.answered.connect(self._answered)
        app.explained.connect(self._explained)
        app.writing.connect(self._writing)

    def open(self, paper: dict[str, Any]) -> None:
        """Take the conversation about another paper.

        Arguments:
        paper -- the paper dictionary
        """
        self.key = paper_key(paper)
        self.entries = self.app.store.talk(self.key)
        self.pending = None
        self.changed.emit()

    def clear(self) -> None:
        """Start again with an empty conversation."""
        self.entries = []
        self.app.store.save_talk(self.key, [])
        self.changed.emit()

    def waited(self) -> str:
        """Return how long the model has been busy, in words."""
        n = round(time.monotonic() - self.asked_at)
        return say("talk.thinking", n=n)

    # ---- asking ----
    def ask(self, question: str) -> bool:
        """Ask a question.

        Arguments:
        question -- the question

        Returns:
        False if it is empty, or if another one waits for its answer.
        """
        question = question.strip()
        return bool(question) and self._wait_for({"question": question})

    def explain(self, text: str, around: str) -> None:
        """Explain a text that was highlighted in the paper.

        Arguments:
        text -- what was highlighted
        around -- the paragraph it stands in
        """
        short = text if len(text) <= SHORT else text[:SHORT] + "\u2026"
        self._wait_for(
            {
                "question": say("talk.explain", text=short),
                "text": text,
                "around": around,
                "terms": explain.lookup(text),
            }
        )

    def _wait_for(self, entry: Entry) -> bool:
        """Take a question, and get its answer.

        Arguments:
        entry -- the question

        Returns:
        False if another one waits for its answer.
        """
        if self.pending:
            return False
        self.pending = entry
        self.asked_at = time.monotonic()
        self.changed.emit()
        self.asked.emit()
        if self.summary.found is None:
            self.summary.read()  # _go_on() follows when it is ready
        else:
            self._go_on()
        return True

    def _go_on(self) -> None:
        """Give the question to the model, now that the paper was read."""
        entry, helper = self.pending, self.summary.helper
        if not entry or entry.get("sent"):
            return
        entry["sent"] = True
        if helper:
            entry["by"] = helper.name
            what = ai_log.EXPLAIN if "text" in entry else ai_log.QUESTION
            self._record(what, entry, entry["question"])
        if "text" not in entry:
            before = [
                (e["question"], self.as_text(e, False))
                for e in self.entries
                if e.get("points") and not e.get("near")
            ]
            found = self.summary.found
            self.app.model.ask(helper, found, entry["question"], before, entry)
        elif helper:
            title = self.summary.paper["title"]
            text, around = entry["text"], entry["around"]
            self.app.model.explain(helper, text, around, title, entry)
        else:
            if not entry["terms"]:
                entry["note"] = say("explain.nothing")
            self._done(entry)

    def stop(self) -> None:
        """Do not wait any longer."""
        entry = self.pending
        if entry:
            self.app.model.give_up()
            entry.update(note=say("talk.stopped"), terms=[])
            entry.pop("points", None)  # it was not finished
            entry.pop("said", None)
            self._done(entry)

    def _answered(
        self,
        entry: Entry,
        points: list[Any],
        dropped: int,
        near: list[Any] | str,
    ) -> None:
        """Keep the answer to a question.

        Arguments:
        entry -- the question
        points -- a list of Point
        dropped -- how many sentences did not pass the check
        near -- the paper's own sentences that come closest, as points, or
            words that say what went wrong
        """
        if entry is not self.pending:
            return  # stopped, or another paper was opened
        helper, small = self.summary.helper, []
        if isinstance(near, str):
            entry["note"], near = near, []
        elif not points:
            key = "no_answer" if not near else "no_clear" if helper else ""
            entry["note"] = say(f"summary.{key or 'closest'}")
            if key == "no_clear":
                entry["note"] += " " + say("summary.closest")
            for p in near:
                p.opens = True
        entry["near"] = not points
        entry["points"] = pack(points or near)
        if dropped:
            small.append(count("summary.dropped", dropped))
        if any(not p.sources for p in points):
            small.append(say("summary.no_page"))
        if points:
            small.append(say("talk.by", name=helper.name))
        elif not helper:
            small.append(say("summary.no_model"))
        entry["small"] = small
        self._done(entry)

    def _writing(self, entry: Entry, so_far: Any) -> None:
        """Show what the model has written so far.

        Arguments:
        entry -- the question
        so_far -- the points that passed the check, or an explanation
        """
        if entry is self.pending:
            if isinstance(so_far, str):
                entry["said"] = so_far
            else:
                entry["points"] = pack(so_far)
            self.grew.emit()

    def _explained(self, entry: Entry, text: str, problem: str) -> None:
        """Keep what the model says about the highlighted text.

        Arguments:
        entry -- the question
        text -- the explanation, or an empty text if there is none
        problem -- what went wrong, or an empty text
        """
        if entry is self.pending:
            entry["said"] = text
            if text:
                entry["small"] = [say("explain.plain_help")]
            else:
                entry["note"] = problem or say("explain.failed")
            self._done(entry)

    def _done(self, entry: Entry) -> None:
        """Keep an answer.

        Arguments:
        entry -- the question with its answer
        """
        for name in ("sent", "around"):
            entry.pop(name, None)
        self.pending = None
        self.entries.append(entry)
        self.app.store.save_talk(self.key, self.entries)
        self.changed.emit()
        self.replied.emit()

    # ---- keeping it ----
    @staticmethod
    def points(entry: Entry) -> list[Any]:
        """Return the sentences of an answer as a list of Point.

        Arguments:
        entry -- the question with its answer
        """
        return unpack(entry.get("points", []))

    def as_text(self, entry: Entry, with_question: bool = True) -> str:
        """Return an answer as plain text.

        Arguments:
        entry -- the question with its answer
        with_question -- True to put the question above it
        """
        parts = [entry["question"]] if with_question else []
        parts += [f"{t['title']}: {t['text']}" for t in entry.get("terms", [])]
        parts.append(as_text(self.points(entry)))
        parts.append(entry.get("said", ""))
        return "\n\n".join(p for p in parts if p)

    def _record(self, what: str, entry: Entry, detail: str) -> None:
        """Record that the model was used, or that its words were taken.

        Arguments:
        what -- a name from ai_log.py
        entry -- the question
        detail -- what was asked, or where the words went
        """
        title, by = self.summary.paper["title"], entry.get("by", "")
        self.app.store.ai.add(self.key, title, what, by, detail)

    @staticmethod
    def _by_model(entry: Entry) -> bool:
        """Return True if the model wrote something in an answer.

        Sentences of the paper and the app's own list of terms are not its
        work.

        Arguments:
        entry -- the question with its answer
        """
        own = entry.get("points") and not entry.get("near")
        return bool(own or entry.get("said"))

    def copied(self, entry: Entry) -> str:
        """Record a copy, and return what to tell the person.

        Arguments:
        entry -- the question with its answer
        """
        if not self._by_model(entry):
            return say("summary.copied")
        self._record(ai_log.COPIED, entry, entry["question"])
        return say("ai.copied")

    def add_to(self, number: int, entry: Entry, section: str = "") -> None:
        """Put an answer in a project.

        Arguments:
        number -- the project
        section -- one of its sections, or an empty text
        entry -- the question with its answer
        """
        kind = projects.PAPER if entry.get("near") else projects.AI
        text, paper = self.as_text(entry), self.summary.paper
        self.projects.add_note(kind, text, paper, 0, number, section)
        if self._by_model(entry):
            where = f"{entry['question']} ({say('ai.in_project')})"
            self._record(ai_log.KEPT, entry, where)
        self.app.told.emit(say("talk.added"))
