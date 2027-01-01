"""VIEW-MODEL: getting a language model, or a quicker one."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, pyqtSignal

from ..model.system import WINDOWS
from ..model.words import say

if TYPE_CHECKING:
    from .app_vm import AppViewModel

MISSING, SLOW = "missing", "slow"  # why a model must be fetched


class SetupViewModel(QObject):
    """Whether there is a good model, and how far the download is."""

    changed = pyqtSignal()  # another card must be shown, or none
    moved = pyqtSignal()  # the download went on
    ready = pyqtSignal()  # there is a quick model now

    def __init__(self, app: AppViewModel) -> None:
        """Start without looking for a model. That can take a moment.

        Arguments:
        app -- the AppViewModel
        """
        super().__init__()
        self.app = app
        self.words, self.done, self.total = self._size(), 0, 0
        self.is_running = False
        app.helper_news.connect(self._news)

    @staticmethod
    def _size() -> str:
        """Return how much has to be downloaded, in words."""
        # On Windows the engine comes with the app.
        return say("helper.size_windows" if WINDOWS else "helper.size")

    @property
    def has_news(self) -> bool:
        """Return True if something happened since the card was shown."""
        return self.words != self._size()

    @property
    def line(self) -> str:
        """Return the name of the words that say what is fetched from whom."""
        return "model_windows" if WINDOWS else "model"

    @property
    def need(self) -> str:
        """Return MISSING, SLOW, or an empty text if all is well."""
        helper = self.app.model.helper()
        if helper is None:
            return MISSING
        # A slow model that the person chose is not called wrong every time.
        is_slow = helper.is_slow and not self.app.model.is_chosen
        return SLOW if is_slow else ""

    @property
    def name(self) -> str:
        """Return the name of the model that is used now."""
        helper = self.app.model.helper()
        return helper.name if helper else ""

    def start(self) -> None:
        """Install and download what is missing."""
        self.is_running = True
        self.words = self._size()
        self.moved.emit()
        self.app.model.set_up_helper()

    def look_again(self) -> None:
        """Look for a model that the person already has in Ollama."""
        self.app.model.look_for_ollama()
        if self.need:
            self.words = say("helper.no_ollama")
            self.moved.emit()
        else:
            self._news(True)

    def _news(self, news: Any) -> None:
        """Take how the set-up goes.

        Arguments:
        news -- words, (done, total) in MB, True when it is ready, or False
        """
        self.done = self.total = 0
        self.is_running = not isinstance(news, bool)
        if news is True:
            self.app.told.emit(say("helper.got"))
            self.changed.emit()
            self.ready.emit()
            return
        if news is False:
            self.words = say("helper.not_got")
        elif isinstance(news, str):
            self.words = news
        else:
            self.done, self.total = news
            self.words = say(
                "helper.getting", done=self.done, total=self.total
            )
        self.moved.emit()
