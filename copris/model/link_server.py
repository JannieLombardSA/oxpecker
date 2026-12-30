"""MODEL: lets the connection program talk to the running app.

An assistant starts a small program of its own (see link_relay.py), and that
program passes every request on to the app. They meet at a local socket, or
at a named pipe on Windows. It cannot be reached from another computer, and
only a program that can read the key in the person's own folder gets in.
"""

import json
import os
import secrets
import sys
import tempfile
import threading
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Listener
from pathlib import Path

from .link import write_private
from .system import WINDOWS

LONGEST_SOCKET = 100  # letters; Linux refuses a longer path
MEETING = "connection-address.json"


def meeting_file(folder):
    """Return the file that says where the app listens.

    Arguments:
    folder -- the folder with the files of the connection
    """
    return Path(folder) / MEETING


def ask(folder, request):
    """Send a request to the running app.

    Arguments:
    folder -- the folder with the files of the connection
    request -- a dictionary

    Returns:
    The answer as a dictionary. OSError or EOFError is raised if the app is
    not open or the connection is off.
    """
    try:
        place = json.loads(meeting_file(folder).read_text("utf-8"))
        key = bytes.fromhex(place["key"])
        with Client(place["address"], authkey=key) as line:
            line.send_bytes(json.dumps(request).encode())
            return json.loads(line.recv_bytes())
    except (ValueError, KeyError, AuthenticationError) as e:
        raise OSError(str(e)) from e


class LinkServer:
    """Listens for requests while the app is open and the link is on."""

    def __init__(self, folder, answer):
        """Prepare, without listening yet.

        Arguments:
        folder -- the folder with the files of the connection
        answer -- called in the background with a request, returns the answer
        """
        self.folder, self.answer = Path(folder), answer
        self.listener = None
        self.address, self.key = "", b""

    @property
    def is_running(self):
        """Return True while it listens."""
        return self.listener is not None

    def _new_address(self):
        """Return an address that nobody else uses."""
        name = f"copris-{secrets.token_hex(6)}"
        if WINDOWS:
            return rf"\\.\pipe\{name}"
        path = self.folder / f"{name}.sock"
        if len(str(path)) > LONGEST_SOCKET:
            path = Path(tempfile.gettempdir()) / f"{name}.sock"
        return str(path)

    def start(self):
        """Start to listen."""
        if self.listener:
            return
        for old in self.folder.glob("copris-*.sock"):
            old.unlink(missing_ok=True)  # left behind after a crash
        self.address, self.key = self._new_address(), secrets.token_bytes(32)
        self.listener = Listener(self.address, authkey=self.key)
        place = {
            "address": self.address,
            "key": self.key.hex(),
            "process": os.getpid(),
        }
        write_private(meeting_file(self.folder), json.dumps(place))
        threading.Thread(
            target=self._listen, args=(self.listener,), daemon=True
        ).start()

    def _listen(self, listener):
        """Let every caller in (runs in the background).

        Arguments:
        listener -- what to listen to, until it is no longer the current one
        """
        while self.listener is listener:
            try:
                line = listener.accept()
            except (AuthenticationError, EOFError, ConnectionError):
                continue  # somebody without the key, or who hung up
            except OSError:
                break  # it was closed
            if self.listener is not listener:
                line.close()
                break
            threading.Thread(
                target=self._serve, args=(line,), daemon=True
            ).start()

    def _serve(self, line):
        """Answer one caller (runs in the background).

        Arguments:
        line -- the connection with the caller
        """
        with line:
            try:
                while True:
                    request = json.loads(line.recv_bytes())
                    reply = self.answer(request)
                    line.send_bytes(json.dumps(reply).encode())
            except (EOFError, OSError, ValueError):
                pass  # the caller is done, or does not speak our language

    def stop(self):
        """Stop to listen, and forget the key."""
        listener, self.listener = self.listener, None
        if not listener:
            return
        meeting_file(self.folder).unlink(missing_ok=True)
        try:
            # The background thread only wakes up for a caller.
            Client(self.address, authkey=self.key).close()
        except (OSError, EOFError, AuthenticationError) as e:
            print(f"Closing the connection: {e}", file=sys.stderr)
        listener.close()
