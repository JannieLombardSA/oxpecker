"""MODEL: a language model that runs on this computer.

Two parts are needed, and the app fetches both:

- The engine: llama-server from the llama.cpp project. Ubuntu 26.04 has it
  as an ordinary package.
- The model: one large file, downloaded once from Hugging Face.

The engine only listens to this computer and only runs while the app needs
it. Nothing about a paper leaves the computer.
"""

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
from pathlib import Path

from .net import NetError
from .system import QUIET, WINDOWS, program
from .words import say

ENGINE = "llama-server"
# The packages with the engine, and with its support for graphics cards
PACKAGES = ("llama.cpp-tools", "libggml0-backend-vulkan")
# Qwen 3.5 with 4 billion parameters. Licence: Apache 2.0. The address names
# one fixed version, and the checksum proves that the file is that version.
NAME = "Qwen3.5-4B-Q4_K_M.gguf"
ADDRESS = (
    "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/"
    "e87f176479d0855a907a41277aca2f8ee7a09523/" + NAME
)
SIZE = 2_740_937_888  # bytes
CHECKSUM = "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"
SPARE = 1_000_000_000  # bytes to leave free on the disk
CHUNK = 1 << 20  # bytes read at a time
# Room for the question and the answer, in tokens (about 3/4 of a word)
CONTEXT = 5120
LONGEST_ANSWER = 1200  # tokens; stops a model that repeats itself
START_WAIT = 180  # seconds; an old disk needs a while for 3 GB
ANSWER_WAIT = 900  # seconds; without a graphics card it can take minutes

# How the engine must work. An empty text is an option without a value.
OPTIONS = {
    "--ctx-size": str(CONTEXT),
    "--parallel": "1",
    # As much as fits goes to the graphics card, with 512 MB to spare.
    "--fit": "on",
    "--fit-target": "512",
    # Thinking aloud would take minutes and use up the room.
    "--reasoning": "off",
    "--no-webui": "",
    "--offline": "",
}


def has_engine():
    """Return True if the engine is installed."""
    return program(ENGINE) is not None


def install_engine():
    """Install the engine. The system asks the person for the password."""
    if WINDOWS:  # there it comes with the app, so something is wrong
        raise NetError(say("helper.no_engine_windows"))
    command = ["pkexec", "apt-get", "install", "-y", *PACKAGES]
    try:
        done = subprocess.run(command, capture_output=True, check=False)
    except OSError as e:
        raise NetError(say("helper.no_engine", why=str(e))) from None
    if done.returncode or not has_engine():
        lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
        why = lines[-1] if lines else ""
        raise NetError(say("helper.no_engine", why=why))


def has_model(folder):
    """Return True if the model was downloaded completely.

    Arguments:
    folder -- where the model is kept
    """
    path = Path(folder) / NAME
    return path.exists() and path.stat().st_size == SIZE


def fetch_model(folder, stopped):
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


def _free_port():
    """Return a number for a connection that no program uses now."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Helper:
    """The engine with the model. It starts when it is first asked."""

    name = "Qwen 3.5 4B"  # for the person

    def __init__(self, folder):
        """Note where the model is.

        Arguments:
        folder -- the folder with the model; the engine's log goes there too
        """
        self.model = Path(folder) / NAME
        self.log = Path(folder) / "engine.log"
        self.process, self.home = None, ""
        # A new password each time, so no web page or other person on this
        # computer can use the engine.
        self.password = secrets.token_hex(16)
        atexit.register(self.stop)

    def _open(self, path, body=None, timeout=5):
        """Send a request to the engine.

        Arguments:
        path -- for example "/health"
        body -- what to send, or None to only read
        timeout -- seconds to wait

        Returns:
        The answer from its JSON.
        """
        data = json.dumps(body).encode() if body is not None else None
        kind = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.password}",
        }
        asked = urllib.request.Request(self.home + path, data, kind)
        # An empty proxy list: this must stay on the computer.
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(asked, timeout=timeout) as r:
            return json.load(r)

    def start(self):
        """Start the engine and wait until the model is loaded."""
        if self.process and self.process.poll() is None:
            return
        port = _free_port()
        self.home = f"http://127.0.0.1:{port}"
        command = [program(ENGINE) or ENGINE, "--model", str(self.model)]
        command += ["--host", "127.0.0.1", "--port", str(port)]
        command += [x for o, v in OPTIONS.items() for x in (o, v) if x]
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
                if self._open("/health").get("status") == "ok":
                    return
            except (OSError, ValueError, http.client.HTTPException):
                time.sleep(0.5)  # it is still loading
        self.stop()
        raise NetError(say("helper.no_start", log=str(self.log)))

    def ask(self, rules, task, shape=None):
        """Give the model a task.

        Arguments:
        rules -- how it must behave
        task -- what to do, with the sentences to work from
        shape -- the JSON schema its answer must follow, or None for
            ordinary text

        Returns:
        The answer as text.
        """
        self.start()
        body = {
            "messages": [
                {"role": "system", "content": rules},
                {"role": "user", "content": task},
            ],
            "temperature": 0,  # the same paper gives the same summary
            "max_tokens": LONGEST_ANSWER,
        }
        if shape:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": shape},
            }
        try:
            got = self._open("/v1/chat/completions", body, ANSWER_WAIT)
            return got["choices"][0]["message"]["content"] or ""
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise NetError(say("helper.broken", why=str(e))) from None

    def stop(self):
        """Stop the engine and free the memory of the graphics card."""
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None
