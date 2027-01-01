"""MODEL: a language model that runs on this computer.

Two parts are needed, and the app fetches both:

- The engine: llama-server from the llama.cpp project. Ubuntu 26.04 has it
  as an ordinary package.
- The model: one large file, downloaded once from Hugging Face.

The engine only listens to this computer and only runs while the app needs
it. Nothing about a paper leaves the computer.
"""

from __future__ import annotations

import atexit
import hashlib
import http.client
import json
import os
import secrets
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from threading import Lock
from typing import Any

from . import graphics
from .net import NetError
from .ollama import AFRESH, CONTEXT, LONGEST_ANSWER, Asked, Told, listen
from .system import QUIET, WINDOWS, program
from .words import say

ENGINE = "llama-server"
# The packages with the engine, and with its support for graphics cards
PACKAGES = ("llama.cpp-tools", "libggml0-backend-vulkan")
# Gemma 4 E2B, made for telephones and small graphics cards. Licence: Apache
# 2.0. The address names one fixed version, and the checksum proves that the
# file is that version. In a trial with the tasks of this app it was both the
# quickest and the best of five models of this size.
NAME = "gemma-4-E2B-it-Q4_K_M.gguf"
ADDRESS = (
    "https://huggingface.co/unsloth/gemma-4-E2B-it-GGUF/resolve/"
    "0314792d7f1f7e229411f620751375812bb9faf2/" + NAME
)
SIZE = 3_106_738_272  # bytes
CHECKSUM = "740185b21d22ceb83a11c3aa62ad5842ef32c70f6096d756bbee85a1e4ec34b8"
# The models that this app can use: file -> (size, name for the person). The
# second one was fetched by version 1.17.0 and older, and still does well.
KNOWN = {
    NAME: (SIZE, "Gemma 4 E2B"),
    "Qwen3.5-4B-Q4_K_M.gguf": (2_740_937_888, "Qwen 3.5 4B"),
}
SPARE = 1_000_000_000  # bytes to leave free on the disk
CHUNK = 1 << 20  # bytes read at a time
INSTALL_WAIT = 900  # seconds, with time to type the password
START_WAIT = 180  # seconds; an old disk needs a while for 3 GB
ANSWER_WAIT = 300  # seconds without a single new word

# How the engine must work. An empty text is an option without a value.
OPTIONS = {
    "--ctx-size": str(CONTEXT),
    "--parallel": "1",
    "--ubatch-size": "256",
    # Thinking aloud would take minutes and use up the room.
    "--reasoning": "off",
    "--no-webui": "",
    "--offline": "",
}

# The whole model on the graphics card is twice as quick as a part of it. The
# table of word parts of Gemma 4 (1.4 GB) stays in the ordinary memory: it is
# only looked up, and would fill a small card.
WHOLE = {
    "--gpu-layers": "99",
    "--fit": "off",
    "--override-tensor": "per_layer_token_embd=CPU",
}
# As much as fits goes on the card, with 512 MB to spare. The engine of
# Ubuntu 26.04 crashes if Gemma 4 is divided like this (llama.cpp #21730).
PART = {"--fit": "on", "--fit-target": "512"}
# Only the processor. This works on every computer, but takes longer.
NO_CARD = {"--device": "none"}


def has_engine() -> bool:
    """Return True if the engine is installed."""
    return program(ENGINE) is not None


def install_engine() -> None:
    """Install the engine. The system asks the person for the password."""
    if WINDOWS:  # there it comes with the app, so something is wrong
        raise NetError(say("helper.no_engine_windows"))
    command = ["pkexec", "apt-get", "install", "-y", *PACKAGES]
    try:
        done = subprocess.run(
            command, capture_output=True, check=False, timeout=INSTALL_WAIT
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise NetError(say("helper.no_engine", why=str(e))) from e
    if done.returncode or not has_engine():
        lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
        why = lines[-1] if lines else ""
        raise NetError(say("helper.no_engine", why=why))


def models_in(folder: Path) -> list[Path]:
    """Return the models that were downloaded completely, best first.

    Arguments:
    folder -- where the models are kept
    """
    paths = [(Path(folder) / name, size) for name, (size, _) in KNOWN.items()]
    return [p for p, n in paths if p.exists() and p.stat().st_size == n]


def model_in(folder: Path) -> Path | None:
    """Return the best model of the app, or None if there is none.

    Arguments:
    folder -- where the models are kept
    """
    return next(iter(models_in(folder)), None)


def fetch_model(folder: Path, stopped: Asked) -> Iterator[tuple[int, int]]:
    """Download the model, or go on where the last try stopped.

    Arguments:
    folder -- where to keep it
    stopped -- a function that tells whether the person wants to stop

    Returns:
    A generator of (done, total) in megabytes.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / (NAME + ".part")
    done = part.stat().st_size if part.exists() else 0
    if shutil.disk_usage(folder).free < SIZE - done + SPARE:
        raise NetError(say("helper.disk"))
    seen = hashlib.sha256()
    if done:
        with open(part, "rb") as f:
            while block := f.read(CHUNK):
                seen.update(block)
    if done < SIZE:
        yield done // 1_000_000, SIZE // 1_000_000
        asked = urllib.request.Request(ADDRESS)
        if done:
            asked.add_header("Range", f"bytes={done}-")
        try:
            with urllib.request.urlopen(asked, timeout=60) as r:
                if done and r.status != 206:  # it starts from the beginning
                    done, seen = 0, hashlib.sha256()
                with open(part, "ab" if done else "wb") as f:
                    while block := r.read(CHUNK):
                        f.write(block)
                        seen.update(block)
                        done += len(block)
                        yield done // 1_000_000, SIZE // 1_000_000
                        if stopped():
                            return
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise NetError(say("helper.download", why=str(e))) from None
    if done < SIZE:
        raise NetError(say("helper.download", why=say("helper.cut_off")))
    if seen.hexdigest() != CHECKSUM:
        part.unlink()  # damaged, so the next try must start again
        raise NetError(say("helper.damaged"))
    part.replace(folder / NAME)


def _free_port() -> int:
    """Return a number for a connection that no program uses now."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _pick(line: bytes) -> str | None:
    """Return the new words in one line of the engine, or None at the end.

    Arguments:
    line -- for example b'data: {"choices": [{"delta": ...}]}'
    """
    text = line.decode("utf-8").removeprefix("data:").strip()
    if text == "[DONE]":
        return None
    choices = json.loads(text).get("choices") or [{}]
    return (choices[0].get("delta") or {}).get("content") or ""


class Helper:
    """The engine with the model. It starts when it is first asked."""

    is_slow = False

    def __init__(self, model: Path) -> None:
        """Note where the model is.

        Arguments:
        model -- the file, from model_in(); the engine's log goes there too
        """
        self.model = Path(model)
        self.name = KNOWN.get(self.model.name, (0, self.model.stem))[1]
        self.log = self.model.with_name("engine.log")
        self.process: subprocess.Popen[bytes] | None = None
        self.home = ""
        self.starting = Lock()
        # A new password each time, so no web page or other person on this
        # computer can use the engine.
        self.password = secrets.token_hex(16)
        # The ways to start, best first. One that failed is not tried again.
        is_whole = Path(model).name == NAME
        self.ways = [WHOLE, NO_CARD] if is_whole else [WHOLE, PART, NO_CARD]
        atexit.register(self.stop)

    def _ask(self, path: str, body: Any = None, timeout: float = 5) -> Any:
        """Send a request to the engine.

        Arguments:
        path -- for example "/health"
        body -- what to send, or None to only read
        timeout -- seconds to wait

        Returns:
        The open answer. Closing it stops what the engine is doing for it.
        """
        data = json.dumps(body).encode() if body is not None else None
        kind = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.password}",
        }
        asked = urllib.request.Request(self.home + path, data, kind)
        # An empty proxy list: this must stay on the computer.
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return direct.open(asked, timeout=timeout)

    def start(self) -> None:
        """Start the engine and wait until the model is loaded."""
        with self.starting:  # two tasks can need it at the same moment
            if self.process and self.process.poll() is None:
                return
            while not self._run({**OPTIONS, **self.ways[0]}):
                if not self._next_way():
                    break
            else:
                return
        raise NetError(say("helper.no_start", log=str(self.log)))

    def _next_way(self) -> bool:
        """Give up the way to start that failed, and keep its log.

        Returns:
        False if there is no other way.
        """
        if len(self.ways) < 2:
            return False
        self.ways.pop(0)
        try:
            self.log.replace(self.log.with_name("engine-before.log"))
        except OSError:
            pass  # it only helps to find out why
        return True

    def _run(self, options: dict[str, str]) -> bool:
        """Start the engine with these options.

        Arguments:
        options -- the name and value of each; empty if it has no value

        Returns:
        True once it is ready, or False if it could not load the model.
        """
        port = _free_port()
        self.home = f"http://127.0.0.1:{port}"
        command = [program(ENGINE) or ENGINE, "--model", str(self.model)]
        command += ["--host", "127.0.0.1", "--port", str(port)]
        command += [x for o, v in options.items() for x in (o, v) if x]
        settings = {**os.environ, "LLAMA_API_KEY": self.password}
        try:
            with open(self.log, "wb") as log:
                self.process = subprocess.Popen(
                    command, stdout=log, stderr=log, env=settings, **QUIET
                )
        except OSError as e:
            raise NetError(say("helper.broken", why=str(e))) from None
        end = time.monotonic() + START_WAIT
        while time.monotonic() < end and self.process.poll() is None:
            try:
                with self._ask("/health") as r:
                    if json.load(r).get("status") == "ok":
                        return True
            except (OSError, ValueError, http.client.HTTPException):
                time.sleep(0.5)  # it is still loading
        self.stop()
        return False

    def place(self) -> graphics.Place | None:
        """Return where the model runs, or None if that is not known."""
        if not self.process or self.process.poll() is not None:
            return None
        try:
            text = self.log.read_text("utf-8", "replace")
        except OSError:
            return None
        return graphics.from_log(text, self.ways[0] is NO_CARD)

    def warm(self) -> None:
        """Load the model, so that the first answer does not wait for it."""
        try:
            self.start()
        except NetError:
            pass  # the first question will say what is wrong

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
        body = {
            "messages": [
                {"role": "system", "content": rules},
                {"role": "user", "content": task},
            ],
            "stream": True,
            # At 0 the same question always gets the same answer.
            "temperature": AFRESH if afresh else 0,
            "max_tokens": LONGEST_ANSWER,
        }
        try:
            return self._answer(body, told, stopped)
        except (
            OSError,
            ValueError,
            LookupError,
            http.client.HTTPException,
        ) as e:
            raise NetError(say("helper.broken", why=str(e))) from None

    def _answer(
        self,
        body: dict[str, Any],
        told: Told | None,
        stopped: Asked | None,
    ) -> str:
        """Send a task, and once more if the graphics card gave up.

        Arguments:
        body -- the task
        told, stopped -- as in ask()

        Returns:
        The answer as text.
        """
        while True:
            self.start()
            running = self.process
            try:
                with self._ask("/v1/chat/completions", body, ANSWER_WAIT) as r:
                    return listen(r, _pick, told, stopped)
            except (OSError, http.client.HTTPException):
                # A card can be full only once it has to work.
                if running and running.poll() is None:
                    raise  # the engine still runs: something else is wrong
                if not self._next_way():
                    raise

    def stop(self) -> None:
        """Stop the engine and free the memory of the graphics card."""
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None
