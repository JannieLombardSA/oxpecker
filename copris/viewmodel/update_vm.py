"""VIEW-MODEL: looks for a newer version and installs it."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from typing import TYPE_CHECKING, Any

from ..model import update
from ..model.net import NetError, NotFound
from ..model.system import WINDOWS
from .jobs import Job

if TYPE_CHECKING:
    from .app_vm import AppViewModel


class Updates:
    """Looks for a newer version, and lets it take over."""

    def __init__(self, app: AppViewModel) -> None:
        """Start without a new version.

        Arguments:
        app -- the AppViewModel
        """
        self.app = app
        self.package = None  # an update that was downloaded

    @property
    def must_ask(self) -> bool:
        """Return True if the person has not said yet whether it may look."""
        return self.app.store.settings["may_look"] is None

    def may_look(self, is_yes: bool) -> None:
        """Take the answer of the person, and look at once after a yes.

        Arguments:
        is_yes -- whether the app may ask GitHub once a day
        """
        self.app.store.save_settings(may_look=is_yes)
        if is_yes:
            self.look_for_update(False)

    def look_for_update(self, asked: bool = True) -> None:
        """Look for a newer version of the app.

        Arguments:
        asked -- True if the person pressed the button; False for the look
            once a day, which says nothing if it does not work
        """
        today = date.today().isoformat()
        settings = self.app.store.settings
        if not asked and (
            not settings["may_look"] or settings["looked_for_update"] == today
        ):
            return

        def work(_job: Job) -> Iterator[Any]:
            """Ask, and yield the answer.

            Arguments:
            _job -- the running Job, which is not needed

            Returns:
            A generator of a Release or None.
            """
            try:
                yield update.look()
            except NotFound:
                yield None  # nothing was published yet
            except NetError:
                if asked:
                    raise

        def show(found: update.Release | None) -> None:
            """Remember the day, and tell the window.

            Arguments:
            found -- a Release or None
            """
            self.app.store.save_settings(looked_for_update=today)
            self.app.update_found.emit(found, asked)

        def over(well: bool) -> None:
            """Let the page say so if it did not work.

            Arguments:
            well -- False if there was a problem
            """
            if not well:
                self.app.update_problem.emit()

        self.app.jobs.start("update", work, show, over)

    def update(self, release: update.Release) -> None:
        """Download and install a newer version.

        Arguments:
        release -- the Release
        """

        def work(job: Job) -> Iterator[Any]:
            """Do it, and yield when it is done.

            Arguments:
            job -- the running Job, which passes on how far it is

            Returns:
            A generator of (step, done, of).
            """

            def tell(step: str, done: int = 0, of: int = 0) -> None:
                """Say how far it is.

                Arguments:
                step -- one of the names in "update.steps"
                done, of -- how much of how much
                """
                job.step.emit((step, done, of))

            tell("download", 0, release.size)
            self.package = update.fetch(
                release, lambda done, of: tell("download", done, of)
            )
            tell("password")
            update.install(
                self.package, lambda percent: tell("install", percent, 100)
            )
            yield "ready", 1, 1

        def over(well: bool) -> None:
            """Let the page say so if it did not work.

            Arguments:
            well -- False if there was a problem
            """
            if not well:
                self.app.update_problem.emit()

        def show(step: Any) -> None:
            """Pass on how far it is.

            Arguments:
            step -- (step, done, of)
            """
            if step[0] == "ready":
                self.app.update_ready.emit()
            else:
                self.app.update_step.emit(*step)

        self.app.jobs.start("update", work, show, over)

    def replace(self) -> bool:
        """Let the new version take over once the app has closed.

        Returns:
        True if it then starts by itself, as on Windows.
        """
        if WINDOWS:
            update.replace(self.package)
        return WINDOWS
