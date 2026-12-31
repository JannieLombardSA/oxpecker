"""VIEW-MODEL: lets the language model on this computer work."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..model import (
    assistant,
    explain,
    feedback,
    ollama,
    reflow,
    summary,
    writing,
)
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
        # A model in Ollama; None if it was not looked for yet
        self.theirs: ollama.Helper | bool | None = None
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
    def helper(self) -> Helper | None:
        """Return the model on this computer, or None if not set up yet.

        A quick model comes first, whether it is in Ollama or in the app.
        """
        if self.theirs is None:
            name = ollama.choose(
                ollama.models() or [] if ollama.wake() else []
            )
            self.theirs = ollama.Helper(name) if name else False
        theirs = (
            self.theirs if isinstance(self.theirs, ollama.Helper) else None
        )
        if theirs and not theirs.is_slow:
            return theirs
        model = assistant.model_in(self.models)
        if model is None or not assistant.has_engine():
            return theirs
        if self.engine is None:
            self.engine = assistant.Helper(model)
        return self.engine

    def warm(self) -> None:
        """Load the model now, because it will probably be asked soon."""
        helper = self.helper()
        if not helper or self.is_warm:
            return
        self.is_warm = True

        def work(_job: Job) -> Iterator[None]:
            """Load it.

            Arguments:
            _job -- the running Job, which is not needed

            Returns:
            A generator of nothing.
            """
            helper.warm()
            yield None

        self.app.jobs.start("talk", work, lambda _: None)

    def look_for_ollama(self) -> bool:
        """Look again for a model in Ollama.

        Returns:
        True if there is one that is good enough.
        """
        self.theirs = None
        self.helper()
        return bool(self.theirs)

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
        do: Callable[[Any, Any], Any],
        show: Callable[[Any], None],
        fail: Callable[[str], None],
        ticket: Any,
    ) -> None:
        """Give the model a task for which the person waits.

        Arguments:
        do -- does it, given Watch.told and Watch.stopped
        show -- called with the result
        fail -- called with what went wrong
        ticket -- goes with what the model has written so far
        """
        self.urgent += 1
        is_shown = False

        def work(job: Job) -> Iterator[tuple[Any, str]]:
            """Do it.

            Arguments:
            job -- the running Job

            Returns:
            A generator of one (result or None, problem).
            """
            told = self._now_and_then(job.part.emit)
            try:
                got = do(told, lambda: job.stop)
            except NetError as e:
                yield None, str(e)
                return
            if not job.stop:
                yield got, ""

        def result(got: tuple[Any, str]) -> None:
            """Pass on the result.

            Arguments:
            got -- (result or None, problem)
            """
            nonlocal is_shown
            is_shown = True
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
