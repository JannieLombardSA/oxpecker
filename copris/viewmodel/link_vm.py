"""VIEW-MODEL: the connection to an AI assistant.

Requests arrive in the background. Each becomes a Ticket that is dealt with
in the thread of the window, one after the other: first it is checked against
what the person allows, then it is carried out, and it is always recorded.
"""

import threading
import time
from dataclasses import dataclass, field

from PyQt6.QtCore import QObject, pyqtSignal

from .. import __version__
from ..model import link, link_setup, test_library
from ..model.link import DELETE, PERMISSIONS
from ..model.link_relay import words
from ..model.link_server import LinkServer
from ..model.words import raw, say
from .link_desk import Desk

WAIT = 100  # seconds until a request is given up
SHORT = 160  # letters of an argument that are recorded
REFUSED = (
    "Not allowed. The person has not given the permission \u201c{name}\u201d "
    "in Settings, Connect an AI assistant. Do not try another way. Tell them "
    "what you need it for."
)


@dataclass
class Ticket:
    """One request of an assistant."""

    who: str
    tool: str
    args: dict
    reply: dict = None
    done: threading.Event = field(default_factory=threading.Event)

    def answer(self, reply):
        """Hand in the answer. Only the first one counts.

        Arguments:
        reply -- a text, or an answer with "content"
        """
        if not self.done.is_set():
            self.reply = words(reply) if isinstance(reply, str) else reply
            self.done.set()

    def refuse(self, why):
        """Answer that it did not work.

        Arguments:
        why -- the reason, in words
        """
        self.answer(words(why, wrong=True))


def _name_of(who):
    """Return the name under which people know an assistant.

    Arguments:
    who -- what it calls itself, for example "claude-ai"
    """
    for part, name in raw("link.known").items():
        if part in who.lower():
            return name
    return who or say("link.unknown")


class LinkViewModel(QObject):
    """Lets an assistant in, as far as the person allows."""

    changed = pyqtSignal()  # what is allowed, or whether it is on
    wanted = pyqtSignal(object)  # a Ticket for the window
    used = pyqtSignal(str)  # the name of the assistant that is at work
    _arrived = pyqtSignal(object)  # from the background to the window

    def __init__(self, app, projects, folder=None):
        """Start the connection if the person switched it on before.

        Arguments:
        app -- the AppViewModel
        projects -- the ProjectsViewModel
        folder -- where the files of the connection are, or None for the
            usual place
        """
        super().__init__()
        self.app = app
        self.settings = link.LinkSettings(folder)
        self.needs = {t["name"]: t["needs"] for t in link.tools()}
        self.desk = Desk(app, projects)
        self.here = ""  # the page that is open, told by the window
        self.server = LinkServer(self.settings.folder, self._ask)
        self._arrived.connect(self._take)
        if self.is_on:
            self._listen()

    # ---- what is allowed ----
    @property
    def is_on(self):
        """Return True if an assistant may connect."""
        return self.settings.is_on

    @property
    def is_full(self):
        """Return True if an assistant may do everything without asking."""
        return self.settings.is_full

    @property
    def is_test(self):
        """Return True if the test library is open."""
        return self.app.store.data.name == test_library.NAME

    @property
    def full_chosen(self):
        """Return True if full control is ticked, also while it is off."""
        return bool(self.settings.values["full"])

    def is_chosen(self, permission):
        """Return True if a permission is ticked.

        Arguments:
        permission -- one of PERMISSIONS
        """
        return permission in self.settings.values["may"]

    def switch(self, on):
        """Switch the connection on or off.

        Arguments:
        on -- True for on
        """
        self.settings.save(on=on)
        if on:
            self._listen()
        else:
            self.server.stop()
        self.settings.log("Person", "connection", "on" if on else "off")
        self.changed.emit()

    def _listen(self):
        """Start to listen, or switch off if that is not possible."""
        try:
            self.server.start()
        except OSError as e:
            self.settings.save(on=False)
            self.app.jobs.failed.emit(say("link.no_listen", why=str(e)))

    def allow(self, permission, on):
        """Give or take back a permission.

        Arguments:
        permission -- one of PERMISSIONS
        on -- True to give it
        """
        have = set(self.settings.values["may"])
        have = have | {permission} if on else have - {permission}
        self.settings.save(may=[p for p in PERMISSIONS if p in have])
        self.changed.emit()

    def allow_all(self, on):
        """Give full control, or go back to the separate permissions.

        Arguments:
        on -- True for full control
        """
        self.settings.save(full=on)
        self.changed.emit()

    def summary(self):
        """Return in one line what an assistant may do now."""
        if self.is_full:
            return say("link.bar_full")
        names = [
            say(f"link.permission.{p}").lower()
            for p in PERMISSIONS
            if self.settings.may(p)
        ]
        may = ", ".join(names) or say("link.nothing")
        return say("link.bar", what=may)

    # ---- the assistants on this computer ----
    def assistants(self):
        """Return how the assistants stand.

        Returns:
        A list of (assistant, "missing", "off" or "on").
        """
        return [(a, link_setup.standing(a)) for a in link_setup.ASSISTANTS]

    def set_up(self, assistant, on):
        """Add the app to an assistant, or take it out.

        Arguments:
        assistant -- one of link_setup.ASSISTANTS
        on -- True to add it

        Returns:
        An empty text, or what went wrong.
        """
        change = link_setup.add if on else link_setup.take_out
        try:
            change(assistant)
        except link_setup.SetupError as e:
            return say("link.damaged", file=str(e))
        except (OSError, ValueError) as e:
            return say("link.not_set_up", why=str(e))
        self.changed.emit()
        return ""

    @property
    def log_file(self):
        """Return the file with the record."""
        return self.settings.log_file

    # ---- requests ----
    def _ask(self, request):
        """Have a request carried out (runs in the background).

        Arguments:
        request -- "who", "tool" and "args"

        Returns:
        The answer.
        """
        ticket = Ticket(
            _name_of(str(request.get("who") or "")),
            str(request.get("tool")),
            dict(request.get("args") or {}),
        )
        self._arrived.emit(ticket)
        if not ticket.done.wait(WAIT):
            ticket.refuse("Copris did not answer in time.")
        return ticket.reply

    def _take(self, ticket):
        """Check a request and carry it out.

        Arguments:
        ticket -- the Ticket
        """
        need = self.needs.get(ticket.tool)
        if need is None or not self.settings.may(need):
            self.record(ticket, "refused")
            name = say(f"link.permission.{need or 'use'}")
            ticket.refuse(REFUSED.format(name=name))
            return
        self.used.emit(ticket.who)
        if need in ("write", "use"):
            # What changes now is the work of the assistant.
            self.app.hand = (ticket.who, time.monotonic())
        self.record(ticket, "allowed")
        try:
            if ticket.tool == "copris_status":
                ticket.answer(self._status())
            elif ticket.tool == "read_log":
                ticket.answer(self._log(int(ticket.args.get("lines", 40))))
            elif ticket.tool in self.desk.tools:
                ticket.answer(self.desk.tools[ticket.tool](**ticket.args))
            else:
                self.wanted.emit(ticket)
        except Exception as e:  # an assistant must always get an answer
            ticket.refuse(f"{type(e).__name__}: {e}")

    def record(self, ticket, result):
        """Write a request in the record.

        Arguments:
        ticket -- the Ticket
        result -- what came of it, in one word
        """
        args = ", ".join(
            f"{k}={str(v)[:SHORT]}" for k, v in ticket.args.items()
        )
        try:
            self.settings.log(ticket.who, f"{ticket.tool} {args}", result)
        except OSError as e:
            self.app.jobs.failed.emit(say("link.no_log", why=str(e)))

    def may_delete(self):
        """Return "yes", "ask" or "no" for something that removes."""
        if self.is_full:
            return "yes"
        return "ask" if self.settings.may(DELETE) else "no"

    def _status(self):
        """Return how things stand, as text for the assistant."""
        may = [p for p in PERMISSIONS if self.settings.may(p)]
        place = (
            "the test library (a copy)"
            if self.is_test
            else ("the person's own library: be careful")
        )
        return "\n".join(
            [
                f"Copris {__version__}",
                f"Open: {place}",
                f"Page: {self.here}",
                f"Allowed: {', '.join(may) or 'nothing'}",
                f"Full control: {'yes' if self.is_full else 'no'}",
                "Removing: "
                + {
                    "yes": "allowed without asking",
                    "ask": "the person is asked every time",
                    "no": "not allowed",
                }[self.may_delete()],
                f"Papers: {len(self.app.store.library())}",
            ]
        )

    def _log(self, lines):
        """Return the end of the record.

        Arguments:
        lines -- how many lines
        """
        text = self.log_file.read_text("utf-8")
        return "\n".join(text.splitlines()[-max(1, min(lines, 200)) :])

    def close(self):
        """Stop to listen, because the app closes."""
        self.server.stop()
