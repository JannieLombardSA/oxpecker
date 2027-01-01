"""VIEW-MODEL: choosing a language model, and seeing where it runs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import QObject, pyqtSignal

from ..model.choice import Choice
from ..model.words import say

if TYPE_CHECKING:
    from .app_vm import AppViewModel

LANES = ("talk", "helper")  # where the model works


class PickViewModel(QObject):
    """The models on this computer, and the one that is used."""

    changed = pyqtSignal()  # another model, another place, or busy

    def __init__(self, app: AppViewModel) -> None:
        """Start without looking for models. That can take a moment.

        Arguments:
        app -- the AppViewModel
        """
        super().__init__()
        self.app = app
        self.at_work: set[str] = set()  # the lanes that are busy
        app.model_news.connect(self.changed)
        app.setup.changed.connect(self.changed)
        app.jobs.busy.connect(self._busy)

    def _busy(self, lane: str, is_on: bool) -> None:
        """Note whether the model works.

        Arguments:
        lane -- which lane started or stopped
        is_on -- True if it started
        """
        if lane in LANES:
            (self.at_work.add if is_on else self.at_work.discard)(lane)
            self.changed.emit()

    @property
    def can_change(self) -> bool:
        """Return False while the model is at work."""
        return not self.at_work

    def choices(self) -> list[Choice]:
        """Return the models from which the person can choose."""
        return self.app.model.choices()

    @property
    def key(self) -> str:
        """Return the key of the model that is used, or an empty text."""
        now = self.name
        keys = [c.key for c in self.choices() if c.name == now]
        return keys[0] if keys else ""

    @property
    def is_automatic(self) -> bool:
        """Return True if the app chooses."""
        return not self.app.model.is_chosen

    @property
    def name(self) -> str:
        """Return the name of the model that is used, or an empty text."""
        helper = self.app.model.helper()
        return helper.name if helper else ""

    def choose(self, key: str) -> None:
        """Use another model.

        Arguments:
        key -- from a Choice, or an empty text to let the app choose
        """
        if self.can_change:
            self.app.model.choose(key)
            self.app.setup.changed.emit()
            self.app.setup.ready.emit()  # the open paper takes it too

    # ---- in words ----
    @staticmethod
    def about(one: Choice) -> str:
        """Return what the person should know about a model.

        Arguments:
        one -- the Choice
        """
        size = f"{one.size / 1_000_000_000:.1f}"
        return say(f"model.about.{one.kind}", gb=size)

    def where(self) -> tuple[str, bool]:
        """Return where the model runs.

        Returns:
        (words, whether the person can do something about it). The words are
        empty if it is not known, for example before it was asked anything.
        """
        place = self.app.model.placed
        if not place:
            return "", False
        if place.why:
            return say(f"model.why.{place.why}"), place.why == "restart"
        card = place.card or say("model.card")
        return say(f"model.on.{place.where}", card=card), False

    # ---- asking before Explain this ----
    @property
    def must_ask(self) -> bool:
        """Return True if the person wants to choose each time."""
        wants = self.app.store.settings["ask_model"]
        return bool(wants) and self.can_change and len(self.choices()) > 1

    def set_ask(self, is_on: bool) -> None:
        """Ask which model to use at Explain this, or not.

        Arguments:
        is_on -- True to ask each time
        """
        self.app.store.save_settings(ask_model=is_on)
        self.changed.emit()

    @property
    def asks(self) -> bool:
        """Return whether the app asks each time."""
        return bool(self.app.store.settings["ask_model"])
