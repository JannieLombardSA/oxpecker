"""VIEW-MODEL: the settings, and updating the app."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, pyqtSignal

from .. import __version__
from ..model import faults, guided_report, websites
from ..model.system import WINDOWS
from ..model.words import count, raw, say
from .removal import Removal

if TYPE_CHECKING:
    from .app_vm import AppViewModel

# On Windows the update goes on after the app has closed.
ON = "_windows" if WINDOWS else ""


def _megabytes(size: int) -> str:
    """Return a number of bytes in megabytes, such as "5.2".

    Arguments:
    size -- in bytes
    """
    return f"{size / 1_000_000:.1f}"


def _split(notes: str) -> tuple[str, str]:
    """Divide the notes about a version in a summary and the rest.

    Arguments:
    notes -- a part of the changelog, which can start with "### In short"

    Returns:
    (summary, everything else), both as Markdown. Without a summary the
    first of them is the whole text.
    """
    m = re.match(r"\s*### In short\s*\n(.*?)(?=^### |\Z)", notes, re.S | re.M)
    if not m:
        return notes.strip(), ""
    return m[1].strip(), notes[m.end() :].strip()


class SettingsViewModel(QObject):
    """What a person can set, and whether there is a newer version."""

    changed = pyqtSignal()  # the news about updates is different

    def __init__(self, app: AppViewModel) -> None:
        """Start with the installed version.

        Arguments:
        app -- the AppViewModel
        """
        super().__init__()
        self.app = app
        self.version = __version__
        self.release: Any = None  # a newer version, once it was found
        self.busy = self.installed = False
        self.title = say("update.version", n=__version__)
        self.text = say("update.help")
        self.all_notes = ""  # every change of the newer version, as Markdown
        self.far: tuple[int, int] | None = (
            None  # (done, of) while something is downloaded
        )
        self.restart_words = say(f"update.restart{ON}")
        app.update_found.connect(self._found)
        app.update_step.connect(self._step)
        app.update_ready.connect(self._ready)
        app.update_problem.connect(self._problem)
        app.jobs.busy.connect(self._busy)

    # ---- settings ----
    @property
    def values(self) -> dict[str, Any]:
        """Return all settings by name."""
        return self.app.store.settings

    @property
    def licences(self) -> Path:
        """Return the folder with the licences of what others made."""
        return Path(__file__).resolve().parent.parent / "resources/editor"

    @property
    def folder(self) -> Path:
        """Return the folder for PDFs that is used now."""
        return self.app.folder

    def places(self) -> list[tuple[str, str, str]]:
        """Return where everything is kept on this computer.

        Returns:
        A list of (title, what is in it, folder).
        """
        store = self.app.store
        out = [
            ("pdfs", self.app.folder),
            ("library", store.data),
            ("settings", store.settings_file.parent),
        ]
        if self.app.model.models.is_dir():
            out.append(("model", self.app.model.models))
        return [
            (say(f"places.{name}"), say(f"places.{name}_text"), str(folder))
            for name, folder in out
        ]

    # ---- the use of AI ----
    @property
    def has_ai_record(self) -> bool:
        """Return True if AI was used for anything."""
        return self.app.store.ai.size > 0

    def ai_summary(self) -> str:
        """Return how much is in the record of the use of AI, in words."""
        n = self.app.store.ai.size
        return count("ai.count", n) if n else say("ai.none")

    def ai_place(self) -> str:
        """Return where the record is saved unless the person says else."""
        parts = [say("ai.file")]
        return self.app.filer.export_place(["exports"], parts, ".csv")

    def ai_removal(self) -> Removal:
        """Return what goes if the record of the use of AI is deleted.

        Returns:
        A Removal. The lines are first written in a file, so that they can
        go to the wastebasket like everything else that is deleted.
        """
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        file = self.app.store.data / f"{say('ai.file')}_{stamp}.csv"
        guided_report.write_uses(file, self.app.store.ai.uses())
        forget = self.app.store.ai.clear
        return Removal(say("ai.title"), forget, raw("ai.removed"), [file])

    @staticmethod
    def keep_ai(removal: Removal) -> None:
        """Take the file away again, because nothing was deleted.

        Arguments:
        removal -- from ai_removal()
        """
        for file in removal.places:
            file.unlink(missing_ok=True)

    def save_ai(self, path: str) -> str:
        """Save the record of the use of AI as a table.

        Arguments:
        path -- the file

        Returns:
        A sentence that says where it is.
        """
        path = path if path.lower().endswith(".csv") else f"{path}.csv"
        guided_report.write_uses(path, self.app.store.ai.uses())
        return say("ai.saved", file=path)

    # ---- filing ----
    @property
    def can_undo(self) -> bool:
        """Return True if the last order can be undone."""
        return bool(self.app.store.settings["filed"])

    def out_of_place(self) -> list[Any]:
        """Return the PDFs that are not where they belong."""
        return self.app.filer.out_of_place()

    def as_lines(self, moves: list[Any]) -> list[tuple[str, str, bool]]:
        """Describe moves for the person.

        Arguments:
        moves -- from out_of_place()

        Returns:
        A list of (old place, new place, True if the old one stays). Paths
        inside the folder of the app are shown without that folder.
        """
        root = f"{self.app.folder}{os.sep}"
        return [
            (m.old.removeprefix(root), m.new.removeprefix(root), m.copied)
            for m in moves
        ]

    def put_in_order(self, moves: list[Any]) -> str:
        """Move the files.

        Arguments:
        moves -- from out_of_place()

        Returns:
        What came of it, in words.
        """
        failed = self.app.filer.put_in_order(moves)
        text = count("filing.done", len(moves) - failed)
        return f"{text} {count('filing.failed', failed)}" if failed else text

    def undo_order(self) -> str:
        """Bring the files back.

        Returns:
        What came of it, in words.
        """
        failed = self.app.filer.undo_order()
        if failed:
            return count("filing.failed", failed)
        return say("filing.undone")

    @property
    def faults(self) -> Path | None:
        """Return the record of what went wrong, or None if it is empty."""
        file = faults.file_of(self.app.store.data)
        return file if file.exists() and file.stat().st_size else None

    def save(self, **values: Any) -> None:
        """Save some of the settings.

        Arguments:
        values -- the settings by name
        """
        self.app.store.save_settings(**values)
        if "trusted" in values:
            websites.trust(values["trusted"])
        self.app.fetcher.try_again()
        self.app.told.emit(say("settings.saved"))

    def set_auto(self, on: bool) -> None:
        """Look for updates by itself, or not.

        Arguments:
        on -- True to look once a day
        """
        self.app.store.save_settings(may_look=on)

    def set_cited(self, on: bool) -> None:
        """Look up the references of a paper without asking, or not.

        Arguments:
        on -- True to do it without asking
        """
        self.app.store.save_settings(look_up_cited=on)

    # ---- updates ----
    def look(self) -> None:
        """Look for a newer version."""
        self.text = say("update.looking")
        self.changed.emit()
        self.app.updates.look_for_update()

    def _found(self, release: Any, asked: bool) -> None:
        """Say whether there is a newer version.

        Arguments:
        release -- the Release, or None
        asked -- True if the person pressed the button
        """
        self.release = release
        if release:
            self.title = say("update.new", n=release.version)
            self.text, self.all_notes = _split(release.notes)
            self.text = self.text or say("update.no_notes")
        elif asked:
            self.text = say("update.newest")
        self.changed.emit()

    def get(self) -> None:
        """Download and install it."""
        self.title = say("update.busy", n=self.release.version)
        self.app.updates.update(self.release)

    @property
    def get_words(self) -> str:
        """Return the words on the button that gets the new version."""
        size = self.release.size if self.release else 0
        if not size:
            return say("update.get")
        return say("update.get_size", mb=_megabytes(size))

    def _step(self, step: str, done: int, of: int) -> None:
        """Show how far the update is.

        Arguments:
        step -- "download", "password" or "install"
        done, of -- how much of how much; for the download in bytes
        """
        words = {"mb": _megabytes(done), "of": _megabytes(of), "n": done}
        if step == "download" and not of:
            step = "download_unknown"
        elif step == "download" and done >= of:
            step = "check"
        self.text = say(f"update.steps.{step}", **words)
        # Without an end the bar only shows that something is going on.
        self.far = (done, of) if of else (0, 0)
        self.changed.emit()

    def _problem(self) -> None:
        """Say that it did not work, in place of "Looking"."""
        self.far = None
        if self.release:
            self.title = say("update.new", n=self.release.version)
            self.text = say("update.again")
        else:
            self.text = say("update.problem")
        self.changed.emit()

    def _ready(self) -> None:
        """Say that it is installed."""
        self.installed, self.far = True, None
        self.title = say(f"update.ready{ON}", n=self.release.version)
        self.text = say(f"update.ready_help{ON}")
        self.changed.emit()

    def _busy(self, lane: str, on: bool) -> None:
        """Note whether an update runs.

        Arguments:
        lane -- which lane started or stopped
        on -- True if it started
        """
        if lane == "update":
            self.busy = on
            self.changed.emit()
