"""MODEL: use a language model that the person already has in Ollama.

Ollama (https://ollama.com) is another program that runs models on this
computer. If it is there with a good model, nothing has to be downloaded.
"""

from __future__ import annotations

import http.client
import json
import re
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from typing import Any

from . import graphics
from .net import NetError
from .system import QUIET, program
from .words import say

Told = Callable[[str], object]  # gets what was written so far
Asked = Callable[[], bool]  # tells whether the person wants to stop

HOME = "http://127.0.0.1:11434"  # where Ollama always listens
AFRESH = 0.6  # how freely the model may word another answer
CONTEXT = 4096  # room for the question and the answer, in tokens
THINKING_CONTEXT = 6144  # the same for a model that thinks aloud first
LONGEST_ANSWER = 700  # tokens; stops a model that repeats itself
SMALLEST, LARGEST = 2, 9  # billions of parameters of a fitting model
USUAL = 4  # billions, if the name of a model does not say so
ALL_LAYERS = 99  # more than any model has: all of it on the graphics card
STAY = "30m"  # how long the model stays ready after an answer
ALMOST_ALL = 0.98  # a share of a model that counts as the whole
ANSWER_WAIT = 300  # seconds without a single new word
# Families that write well enough, best first. The number after the colon is
# the size: "qwen3.5:4b" has 4 billion parameters.
_GOOD = (
    "gemma4",
    "gemma-4",
    "qwen3.5",
    "granite4",
    "gemma3",
    "llama3",
    "phi4",
    "mistral",
    "qwen3",
)


def _ask(path: str, body: Any = None, timeout: float = 3) -> Any:
    """Send a request to Ollama.

    Arguments:
    path -- for example "/api/tags"
    body -- what to send, or None to only read
    timeout -- seconds to wait

    Returns:
    The open answer. Closing it stops what Ollama is doing for it.
    """
    # An empty proxy list: this must stay on the computer.
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(body).encode() if body is not None else None
    kind = {"Content-Type": "application/json"}
    asked = urllib.request.Request(HOME + path, data, kind)
    return direct.open(asked, timeout=timeout)


def _open(path: str, body: Any = None, timeout: float = 3) -> Any:
    """Send a request to Ollama and wait for the whole answer.

    Arguments:
    path, body, timeout -- as in _ask()

    Returns:
    The answer from its JSON.
    """
    with _ask(path, body, timeout) as r:
        return json.load(r)


def models() -> dict[str, int] | None:
    """Return the models in Ollama, or None if it is not on.

    Returns:
    The name of each model, and its size in bytes. Models that can't write
    are left out. So are those that run on the computers of someone else:
    nothing may leave this computer without the person knowing it.
    """
    try:
        found = _open("/api/tags").get("models", [])
        return {
            m["name"]: int(m.get("size") or 0)
            for m in found
            if not m.get("remote_host")
            and not m["name"].endswith("cloud")
            and "embed" not in m["name"]
        }
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        return None


def wake() -> bool:
    """Start Ollama if it is installed but does not run.

    Returns:
    True if it answers now.
    """
    if models() is not None:
        return True
    found = program("ollama")
    if not found:
        return False
    try:
        subprocess.Popen(
            [found, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            **QUIET,
        )
    except OSError:
        return False
    for _ in range(20):
        time.sleep(0.25)
        if models() is not None:
            return True
    return False


def after_thinking(text: str) -> str:
    """Return what a model wrote after it had thought.

    Arguments:
    text -- all that it wrote. Some models put their thoughts before the
        answer and close them with "</think>".
    """
    return text.rsplit("</think>", 1)[-1].strip()


def is_slow(name: str) -> bool:
    """Return True for a model that can't answer without thinking first.

    Arguments:
    name -- "qwen3:4b" is one, "qwen3.5:4b" is not
    """
    return name.split("/")[-1].startswith("qwen3:")


def billions(name: str) -> float | None:
    """Return how large a model is, in billions of parameters.

    Arguments:
    name -- "qwen3.5:4b" has 4 billion

    Returns:
    The number, or None if the name does not say so.
    """
    # "qwen3.5:4b" -> "4", "granite4:tiny-7.5b" -> "7.5"
    found = re.search(r":.*?(\d+(?:\.\d+)?)b", name)
    return float(found[1]) if found else None


def choose(names: Iterable[str]) -> str:
    """Choose the best model.

    Arguments:
    names -- from models()

    Returns:
    A name, or an empty text if none is fit to explain papers.
    """
    for family in _GOOD:
        mine = [n for n in names if n.split("/")[-1].startswith(family)]
        # "4b" is large enough and still quick; "0.6b" is too small.
        sizes = {n: billions(n) or USUAL for n in mine}
        # Larger ones do not fit on an ordinary graphics card.
        fit = [n for n in mine if SMALLEST <= sizes[n] <= LARGEST]
        if fit:
            return min(fit, key=lambda n: abs(sizes[n] - USUAL))
    return ""


def listen(
    lines: Iterable[bytes],
    pick: Callable[[bytes], str | None],
    told: Told | None = None,
    stopped: Asked | None = None,
) -> str:
    """Read an answer while the model is still writing it.

    Arguments:
    lines -- the answer of the engine, line by line
    pick -- returns the new words in one line, or None at the end
    told -- called with all that was written so far, or None
    stopped -- tells whether the person wants to stop, or None

    Returns:
    The answer as text, without the thoughts of the model.
    """
    text = ""
    for line in lines:
        if stopped and stopped():
            break  # closing the connection also stops the engine
        if not line.strip():
            continue
        new = pick(line)
        if new is None:
            break
        text += new
        thinks = "<think>" in text and "</think>" not in text
        if new and told and not thinks:
            told(after_thinking(text))
    return after_thinking(text)


def _pick(line: bytes) -> str | None:
    """Return the new words in one line of Ollama, or None at the end.

    Arguments:
    line -- one line of its answer, which is JSON
    """
    got = json.loads(line)
    if got.get("error"):
        raise ValueError(got["error"])
    if got.get("done"):
        return None
    return got["message"].get("content") or ""


class Helper:
    """One model in Ollama, ready to answer."""

    def __init__(self, name: str) -> None:
        """Choose the model.

        Arguments:
        name -- for example "qwen3.5:4b"
        """
        self.name = name
        # This one always thinks first, whatever it is told.
        self.is_slow = is_slow(name)
        # The whole model on the graphics card is twice as quick as the part
        # that Ollama puts there by itself. False once it did not fit.
        self.whole = True
        self.is_loaded = False  # by this app

    def _body(self, rules: str, task: str, afresh: bool) -> dict[str, Any]:
        """Return the task as Ollama wants it.

        Arguments:
        rules, task, afresh -- as in ask()
        """
        options = {
            # At 0 the same question always gets the same answer.
            "temperature": AFRESH if afresh else 0,
            "num_ctx": THINKING_CONTEXT if self.is_slow else CONTEXT,
        }
        if self.whole:
            options["num_gpu"] = ALL_LAYERS
        if not self.is_slow:
            options["num_predict"] = LONGEST_ANSWER
        return {
            "model": self.name,
            "messages": [
                {"role": "system", "content": rules},
                {"role": "user", "content": task},
            ],
            "stream": True,
            "think": self.is_slow,
            "keep_alive": STAY,
            "options": options,
        }

    def ask(
        self,
        rules: str,
        task: str,
        afresh: bool = False,
        told: Told | None = None,
        stopped: Asked | None = None,
    ) -> str:
        """Give the model a task.

        Arguments:
        rules -- how it must behave
        task -- what to do, with the sentences to work from
        afresh -- True for another answer than the last time
        told -- called with what was written so far, or None
        stopped -- tells whether the person wants to stop, or None

        Returns:
        The answer as text.
        """
        body = self._body(rules, task, afresh)
        self.is_loaded = True
        for _ in range(3):
            try:
                return self._send(body, told, stopped)
            except urllib.error.HTTPError as e:
                why = str(e)
                if e.code == 400 and "think" in body:
                    del body["think"]  # some models refuse this setting
                elif e.code >= 500 and self.whole:
                    self.whole = False  # it does not fit on the card
                    del body["options"]["num_gpu"]
                else:
                    break
            except (OSError, ValueError, KeyError) as e:
                why = str(e)
                break
        raise NetError(say("helper.broken", why=why))

    @staticmethod
    def _send(
        body: dict[str, Any], told: Told | None, stopped: Asked | None
    ) -> str:
        """Send one task and return the answer as text.

        Arguments:
        body -- the task
        told, stopped -- as in ask()
        """
        with _ask("/api/chat", body, ANSWER_WAIT) as r:
            return listen(r, _pick, told, stopped)

    def place(self) -> graphics.Place | None:
        """Return where the model runs, or None if that is not known."""
        try:
            running = _open("/api/ps").get("models", [])
            for one in running:
                if one["name"] == self.name:
                    on_card = one["size_vram"] / one["size"]
                    if not on_card:
                        return graphics.no_card()
                    whole = on_card > ALMOST_ALL
                    where = graphics.CARD if whole else graphics.PART
                    return graphics.Place(where)
        except (
            OSError,
            ValueError,
            LookupError,
            ArithmeticError,
            http.client.HTTPException,
        ):
            pass  # the answers come all the same
        return None

    def warm(self) -> None:
        """Load the model, so that the first answer does not wait for it."""
        body = self._body("", "", False)
        body.update(messages=[], stream=False)
        self.is_loaded = True
        try:
            _open("/api/chat", body, ANSWER_WAIT)
        except (OSError, ValueError):
            pass  # the first question will say what is wrong

    def stop(self) -> None:
        """Free the memory that the model takes.

        Ollama itself goes on: it belongs to the person, not to the app.
        """
        if not self.is_loaded:
            return
        self.is_loaded = False
        try:
            _open("/api/generate", {"model": self.name, "keep_alive": 0})
        except (OSError, ValueError, http.client.HTTPException):
            pass  # it goes by itself after a while
