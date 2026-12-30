"""MODEL: use a language model that the person already has in Ollama.

Ollama (https://ollama.com) is another program that runs models on this
computer. If it is there with a good model, nothing has to be downloaded.
"""

import http.client
import json
import re
import subprocess
import time
import urllib.error
import urllib.request

from .net import NetError
from .system import QUIET, program
from .words import say

HOME = "http://127.0.0.1:11434"  # where Ollama always listens
AFRESH = 0.6  # how freely the model may word another answer
CONTEXT = 6144  # room for the question and the answer, in tokens
ANSWER_WAIT = 900  # seconds; without a graphics card it can take minutes
# Families that write well enough, best first. The number after the colon is
# the size: "qwen3.5:4b" has 4 billion parameters.
_GOOD = ("qwen3.5", "gemma4", "qwen3", "gemma3", "llama3", "phi4", "mistral")


def _open(path, body=None, timeout=3):
    """Send a request to Ollama.

    Arguments:
    path -- for example "/api/tags"
    body -- what to send, or None to only read
    timeout -- seconds to wait

    Returns:
    The answer from its JSON.
    """
    # An empty proxy list: this must stay on the computer.
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(body).encode() if body is not None else None
    kind = {"Content-Type": "application/json"}
    asked = urllib.request.Request(HOME + path, data, kind)
    with direct.open(asked, timeout=timeout) as r:
        return json.load(r)


def models():
    """Return the names of the models in Ollama, or None if it is not on."""
    try:
        return [m["name"] for m in _open("/api/tags").get("models", [])]
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        return None


def wake():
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


def after_thinking(text):
    """Return what a model wrote after it had thought.

    Arguments:
    text -- all that it wrote. Some models put their thoughts before the
        answer and close them with "</think>".
    """
    return text.rsplit("</think>", 1)[-1].strip()


def choose(names):
    """Choose the best model.

    Arguments:
    names -- from models()

    Returns:
    A name, or an empty text if none is fit to explain papers.
    """
    for family in _GOOD:
        mine = [n for n in names if n.split("/")[-1].startswith(family)]
        # "4b" is large enough and still quick; "0.6b" is too small.
        sizes = {
            n: float(m[1])
            for n in mine
            if (m := re.search(r":.*?(\d+(?:\.\d+)?)b", n))
        }
        fit = [n for n in mine if sizes.get(n, 4) >= 2]
        if fit:
            return min(fit, key=lambda n: abs(sizes.get(n, 4) - 4))
    return ""


class Helper:
    """One model in Ollama, ready to answer."""

    def __init__(self, name):
        """Choose the model.

        Arguments:
        name -- for example "qwen3:4b"
        """
        self.name = name

    def ask(self, rules, task, afresh=False):
        """Give the model a task.

        Arguments:
        rules -- how it must behave
        task -- what to do, with the sentences to work from
        afresh -- True for another answer than the last time

        Returns:
        The answer as text.
        """
        body = {
            "model": self.name,
            "messages": [
                {"role": "system", "content": rules},
                {"role": "user", "content": task},
            ],
            "stream": False,
            "think": True,  # apart from the answer, which is poor without
            # At 0 the same question always gets the same answer.
            "options": {
                "temperature": AFRESH if afresh else 0,
                "num_ctx": CONTEXT,
            },
        }
        try:
            return self._send(body)
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise NetError(say("helper.broken", why=str(e))) from None
        except (OSError, ValueError, KeyError) as e:
            raise NetError(say("helper.broken", why=str(e))) from None
        del body["think"]  # some models refuse this setting
        try:
            return self._send(body)
        except (OSError, ValueError, KeyError) as e:
            raise NetError(say("helper.broken", why=str(e))) from None

    @staticmethod
    def _send(body):
        """Send one task and return the answer as text.

        Arguments:
        body -- the task
        """
        got = _open("/api/chat", body, ANSWER_WAIT)["message"]["content"]
        return after_thinking(got)

    def stop(self):
        """Leave Ollama running: it belongs to the person, not to the app."""
