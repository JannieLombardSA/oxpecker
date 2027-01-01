"""VIEW-MODEL: lets the language model on this computer work."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..model import (
    assistant,
    choice,
    explain,
    feedback,
    ollama,
    reflow,
    summary,
    writing,
)
from ..model.graphics import Place
from ..model.net import NetError
from ..model.words import say
from .jobs import Job

if TYPE_CHECKING:
    from .app_vm import AppViewModel

Helper = ollama.Helper | assistant.Helper
OFTEN = 0.15  # seconds between two looks at what the model has written
PAUSE = 0.2  # seconds between looks whether a summary may go on


class ModelViewModel:
    """Chooses the language model, and gives it its tasks."""

    def __init__(self, app: AppViewModel) -> None:
        """Start without a model. It is looked for when it is needed.

        Arguments:
        app -- the AppViewModel
        """
        self.app = app
        self.models: Path = app.store.data / "models"
        self.engine: assistant.Helper | None = None  # the app's own model
        self.theirs: ollama.Helper | None = None  # a model in Ollama
        # What Ollama has; None if it was not looked for yet
        self.names: dict[str, int] | None = None
        self.loaded: Helper | None = None  # only one is in the memory
        self.placed: Place | None = None  # where it runs, once it does
        self.is_warm = False
        # Tasks for which the person waits. A summary makes room for them.
        self.urgent = 0

    def sentences(self, path: str) -> list[summary.Sentence]:
        """Return the sentences of the paper that is open.

        Arguments:
        path -- the PDF

        Returns:
        A list of Sentence objects, empty for a scan.
        """
        blocks, _ = reflow.prepare(path, self.app.store.data / "layout")
        return summary.sentences(reflow.to_text(blocks))

    # ---- which model ----
    def _look(self) -> dict[str, int]:
        """Return the models in Ollama. It is only asked once."""
        if self.names is None:
            self.names = (ollama.models() or {}) if ollama.wake() else {}
        return self.names

    def _in_ollama(self, name: str) -> ollama.Helper:
        """Return a model in Ollama, ready to answer.

        Arguments:
        name -- the name of the model
        """
        if self.theirs is None or self.theirs.name != name:
            self.theirs = ollama.Helper(name)
        return self.theirs

    def _own(self, path: Path) -> assistant.Helper:
        """Return a model of the app, ready to answer.

        Arguments:
        path -- its file
        """
        if self.engine is None or self.engine.model != path:
            self.engine = assistant.Helper(path)
        return self.engine

    def _chosen(self) -> Helper | None:
        """Return the model that the person chose.

        Returns:
        None if the app may choose, or if that model is not there any more.
        """
        who, _, name = self.app.store.settings["model"].partition(":")
        if who == choice.OLLAMA and name in self._look():
            return self._in_ollama(name)
        if who == choice.OWN and assistant.has_engine():
            for path in assistant.models_in(self.models):
                if path.name == name:
                    return self._own(path)
        return None

    def helper(self) -> Helper | None:
        """Return the model to use, or None if there is none yet.

        If the person did not choose, a quick model comes first, whether it
        is in Ollama or in the app.
        """
        chosen = self._chosen()
        if chosen:
            return chosen
        name = ollama.choose(self._look())
        if name and not ollama.is_slow(name):
            return self._in_ollama(name)
        model = assistant.model_in(self.models)
        if model and assistant.has_engine():
            return self._own(model)
        return self._in_ollama(name) if name else None

    @property
    def is_chosen(self) -> bool:
        """Return True if the person chose the model that is used."""
        return self._chosen() is not None

    def choices(self) -> list[choice.Choice]:
        """Return the models from which the person can choose."""
        return choice.available(self.models, self._look())

    def choose(self, key: str) -> None:
        """Use another model from now on. The one before it is unloaded.

        Arguments:
        key -- from a Choice, or an empty text to let the app choose
        """
        self.app.store.save_settings(model=key)
        self.is_warm, self.placed = False, None
        self.app.model_news.emit()
        self.warm()

    def _only(self, helper: Helper) -> None:
        """Make room: two models at once would not fit on a small card.

        Arguments:
        helper -- the model that is needed now
        """
        before, self.loaded = self.loaded, helper
        if before is not None and before is not helper:
            before.stop()

    def _runs(self, place: Place | None) -> None:
        """Note where the model runs, and tell the pages.

        Arguments:
        place -- the Place, or None if it is not known
        """
        if place != self.placed:
            self.placed = place
            self.app.model_news.emit()

    def warm(self) -> None:
        """Load the model now, because it will probably be asked soon."""
        helper = self.helper()
        if not helper or self.is_warm:
            return
        self.is_warm = True

        def work(_job: Job) -> Iterator[Place | None]:
            """Load it.

            Arguments:
            _job -- the running Job, which is not needed

            Returns:
            A generator of one Place.
            """
            self._only(helper)
            helper.warm()
            yield helper.place()

        self.app.jobs.start("talk", work, self._runs)

    def close(self) -> None:
        """Free the memory, because the app is closing."""
        for helper in (self.loaded, self.engine, self.theirs):
            if helper:  # the same one can be stopped twice
                helper.stop()

    def look_for_ollama(self) -> bool:
        """Look again for a model in Ollama.

        Returns:
        True if there is one that is good enough.
        """
        self.names = None
        return bool(ollama.choose(self._look()))

    def set_up_helper(self) -> None:
        """Install the engine and download the model, whichever is missing."""

        def work(job: Job) -> Iterator[Any]:
            """Do it, and yield how far it is.

            Arguments:
            job -- the running Job
            """
            if not assistant.has_engine():
                yield say("helper.installing")
                assistant.install_engine()
            if assistant.model_in(self.models) is None:
                yield from assistant.fetch_model(self.models, lambda: job.stop)

        def over(_well: bool) -> None:
            """Tell the pages whether there is a model now.

            Arguments:
            _well -- whether it went well, which the model itself shows
            """
            self.is_warm = False
            helper = self.helper()
            self.app.helper_news.emit(
                helper is not None and not helper.is_slow
            )

        self.app.jobs.start("helper", work, self.app.helper_news.emit, over)

    # ---- its tasks ----
    def summarise(
        self,
        path: str,
        helper: Helper,
        found: list[summary.Sentence],
        parts: list[str],
        afresh: bool = False,
    ) -> None:
        """Summarise in plain words, one question after the other.

        Arguments:
        path -- the PDF, so that a late answer is not shown at another one
        helper -- the local model
        found -- the sentences of the paper
        parts -- the questions to answer, from summary.PARTS
        afresh -- True for another summary than the last time
        """

        def work(job: Job) -> Iterator[tuple[Any, ...]]:
            """Answer each question and yield the points.

            Arguments:
            job -- the running Job
            """
            self._only(helper)
            for part in parts:
                watch = writing.Watch(
                    self._now_and_then(partial(self._pass_on, job, part)),
                    lambda: job.stop or self.urgent > 0,
                )
                while not job.stop:
                    while self.urgent and not job.stop:
                        time.sleep(PAUSE)
                    got = writing.summarise(helper, found, part, afresh, watch)
                    if not self.urgent:  # else it was broken off halfway
                        break
                if job.stop:
                    return
                yield (part, *got)

        self.app.jobs.start(
            "helper",
            work,
            lambda got: self.app.summarised.emit(path, *got),
            on_part=lambda got: self.app.summarising.emit(path, *got),
        )

    def ask(
        self,
        helper: Helper | None,
        found: list[summary.Sentence],
        question: str,
        before: list[tuple[str, str]],
        ticket: Any,
    ) -> None:
        """Answer a question about the paper.

        Arguments:
        helper -- the local model, or None for the paper's own sentences
        found -- the sentences of the paper
        question -- what the person asked
        before -- (question, answer) pairs from earlier
        ticket -- comes back with the answer, to know where it belongs
        """

        def do(told: Any, stopped: Any) -> tuple[Any, ...]:
            """Answer it.

            Arguments:
            told, stopped -- as in writing.Watch
            """
            watch = writing.Watch(told, stopped)
            return writing.answer(helper, found, question, before, watch)

        self._urgent(
            helper,
            do,
            lambda got: self.app.answered.emit(ticket, *got),
            lambda why: self.app.answered.emit(ticket, [], 0, why),
            ticket,
        )

    def judge(
        self,
        helper: Helper,
        about: tuple[str, str, list[str], str],
        ticket: Any,
    ) -> None:
        """Let the model judge an answer in the Academy.

        Arguments:
        helper -- the local model
        about -- (what was asked, a good answer, the points, the answer)
        ticket -- comes back with the result, to know where it belongs
        """
        self._urgent(
            helper,
            lambda told, stopped: feedback.judge(helper, about, told, stopped),
            lambda got: self.app.judged.emit(ticket, got, ""),
            lambda why: self.app.judged.emit(ticket, None, why),
            ticket,
        )

    def explain(
        self, helper: Helper, text: str, around: str, title: str, ticket: Any
    ) -> None:
        """Let the model explain a text the person highlighted.

        Arguments:
        helper -- the local model
        text -- what was highlighted
        around -- the paragraph it stands in
        title -- the title of the paper
        ticket -- comes back with the explanation
        """
        self._urgent(
            helper,
            lambda told, stopped: explain.ask(
                helper, text, around, title, told, stopped
            ),
            lambda said: self.app.explained.emit(ticket, said, ""),
            lambda why: self.app.explained.emit(ticket, "", why),
            ticket,
        )

    def give_up(self) -> None:
        """Stop the task for which the person waits."""
        self.app.jobs.stop("talk")

    def _urgent(
        self,
        helper: Helper | None,
        do: Callable[[Any, Any], Any],
        show: Callable[[Any], None],
        fail: Callable[[str], None],
        ticket: Any,
    ) -> None:
        """Give the model a task for which the person waits.

        Arguments:
        helper -- the model, or None if it is done without one
        do -- does it, given Watch.told and Watch.stopped
        show -- called with the result
        fail -- called with what went wrong
        ticket -- goes with what the model has written so far
        """
        self.urgent += 1
        is_shown = False

        def work(job: Job) -> Iterator[tuple[Any, str, Place | None]]:
            """Do it.

            Arguments:
            job -- the running Job

            Returns:
            A generator of one (result or None, problem, where it ran).
            """
            told = self._now_and_then(job.part.emit)
            if helper:
                self._only(helper)
            try:
                got = do(told, lambda: job.stop)
            except NetError as e:
                yield None, str(e), None
                return
            if not job.stop:
                yield got, "", helper.place() if helper else None

        def result(got: tuple[Any, str, Place | None]) -> None:
            """Pass on the result.

            Arguments:
            got -- (result or None, problem, where it ran)
            """
            nonlocal is_shown
            is_shown = True
            if got[2]:
                self._runs(got[2])
            if got[1]:
                fail(got[1])
            else:
                show(got[0])

        def over(_well: bool) -> None:
            """Let a summary that made room go on.

            Arguments:
            _well -- whether it went well, which result() knows better
            """
            self.urgent -= 1
            if not is_shown:
                fail(say("talk.stopped"))

        self.app.jobs.start(
            "talk",
            work,
            result,
            over,
            lambda so_far: self.app.writing.emit(ticket, so_far),
        )

    @staticmethod
    def _pass_on(job: Job, part: str, points: object) -> None:
        """Show what there is of a part of a summary so far.

        Arguments:
        job -- the running Job
        part -- which part it is
        points -- its points so far
        """
        job.part.emit((part, points))

    @staticmethod
    def _now_and_then(tell: Callable[[Any], None]) -> Callable[[Any], None]:
        """Return a function that passes things on, but not too often.

        Arguments:
        tell -- where they go. The end result comes by itself, so nothing is
            lost if the last one is left out.
        """
        last = 0.0

        def told(what: Any) -> None:
            """Pass it on, if the last time was long enough ago.

            Arguments:
            what -- what the model has written so far
            """
            nonlocal last
            now = time.monotonic()
            if now - last >= OFTEN:
                last = now
                tell(what)

        return told
