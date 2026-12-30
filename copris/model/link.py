"""MODEL: what an AI assistant may do in the app, and a record of what it did.

An assistant such as Claude or ChatGPT can be connected to the app. The
person decides what it may do. The choice is kept in a file of its own, which
the ordinary library and the test library share, so that switching the
connection off always applies to both.
"""

import json
import os
from datetime import datetime
from pathlib import Path

from .system import link_folder

SEE, READ, WRITE, USE, DELETE = "see", "read", "write", "use", "delete"
PERMISSIONS = (SEE, READ, WRITE, USE, DELETE)
DEFAULTS = {"on": False, "may": [SEE, READ], "full": False}
TOOLS = Path(__file__).parent.parent / "resources" / "link_tools.json"
NAME = "copris"  # how the assistants know the app
LONGEST_LOG = 1_000_000  # bytes; then a new log is started
LONGEST_LINE = 300  # letters of one entry in the log


def write_private(path, text):
    """Write a file that only the person can read.

    Arguments:
    path -- where to
    text -- what to write
    """
    part = path.with_name(f"{path.name}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    with os.fdopen(os.open(part, flags, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    part.replace(path)


def tools():
    """Return the tools that an assistant is offered.

    Returns:
    A list of dictionaries. "needs" is the permission a tool needs, or an
    empty text. The other entries are what the assistant gets to see.
    """
    return json.loads(TOOLS.read_text("utf-8"))


class LinkSettings:
    """What the person allows."""

    def __init__(self, folder=None):
        """Read what was chosen before.

        Arguments:
        folder -- where the files of the connection are, or None for the
            usual place
        """
        self.folder = Path(folder or link_folder())
        self.file = self.folder / "connection.json"
        self.log_file = self.folder / "connection-log.txt"
        self.values = dict(DEFAULTS)
        try:
            self.values.update(json.loads(self.file.read_text("utf-8")))
        except (OSError, ValueError):
            pass  # nothing chosen yet, or damaged: everything stays off

    @property
    def is_on(self):
        """Return True if an assistant may connect."""
        return bool(self.values["on"])

    @property
    def is_full(self):
        """Return True if an assistant may do everything without asking."""
        return self.is_on and bool(self.values["full"])

    def may(self, permission):
        """Return True if something is allowed.

        Arguments:
        permission -- one of PERMISSIONS, or an empty text for what is
            always allowed while the connection is on
        """
        if not self.is_on or not permission:
            return self.is_on
        return self.is_full or permission in self.values["may"]

    def save(self, **changes):
        """Change what is allowed.

        Arguments:
        changes -- "on", "may" or "full" with the new value
        """
        self.values.update(changes)
        write_private(self.file, json.dumps(self.values, indent=2))

    def log(self, who, what, result):
        """Add a line to the record.

        Arguments:
        who -- the name of the assistant
        what -- what it asked for
        result -- what came of it, in one word
        """
        when = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = " ".join(f"{who}  {what}".split())[:LONGEST_LINE]
        try:
            if self.log_file.stat().st_size > LONGEST_LOG:
                old = self.log_file.with_name("connection-log-old.txt")
                self.log_file.replace(old)
        except OSError:
            pass  # there is no log yet
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        with os.fdopen(
            os.open(self.log_file, flags, 0o600), "a", encoding="utf-8"
        ) as f:
            f.write(f"{when}  [{result}]  {line}\n")
