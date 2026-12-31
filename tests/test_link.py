"""Connect to the app the way an assistant does, and check every permission.

The connection program is started as a real, separate program. Nothing of the
person who runs the tests is touched: all files are in a temporary folder.
"""

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEventLoop, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
)

from copris.model import (
    link,
    link_relay,
    link_setup,
    moving,
    test_library,
)
from copris.model.link_server import ask, meeting_file
from copris.model.net import NetError
from copris.model.review import basic_paper
from copris.model.sources import Sources
from copris.model.store import Store
from copris.model.words import raw, say
from copris.view import theme
from copris.view.main_window import MainWindow
from copris.view.widgets import button
from copris.viewmodel.app_vm import AppViewModel

ROOT = Path(__file__).resolve().parent.parent
SHOTS = os.environ.get("COPRIS_SHOTS", "")
PAPER = {
    "title": "Browse and black rhinos",
    "authors": ["Anna Example", "Ben Sample"],
    "year": 2020,
    "journal": "Test Journal",
    "doi": "10.1234/t0",
    "abstract": "Rhinos eat woody plants.",
}
PAPER = basic_paper({"display_name": PAPER["title"]}) | PAPER


def no_internet(url, email=""):
    """Stand in for the online services: none can be reached."""
    raise NetError("no internet")


class Setup(unittest.TestCase):
    """Adding the app to the files of Claude and ChatGPT."""

    def setUp(self):
        """Make a home folder with both assistants in it."""
        self.dir = tempfile.TemporaryDirectory()
        home = Path(self.dir.name)
        self.claude = home / "Claude" / "claude_desktop_config.json"
        self.codex = home / "codex" / "config.toml"
        names = {
            "XDG_CONFIG_HOME": str(home),
            "APPDATA": str(home),
            "LOCALAPPDATA": str(home),
            "CODEX_HOME": str(home / "codex"),
        }
        patch = mock.patch.dict(os.environ, names)
        patch.start()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(patch.stop)

    def test_missing(self):
        """An assistant that is not there is reported as missing."""
        for one in link_setup.ASSISTANTS:
            self.assertEqual(link_setup.standing(one), link_setup.MISSING)

    def test_claude_keeps_the_rest(self):
        """Other entries and settings of Claude stay as they are."""
        self.claude.parent.mkdir()
        before = {
            "preferences": {"menu": True},
            "mcpServers": {"other": {"command": "x", "args": ["\u00e9"]}},
        }
        self.claude.write_text(json.dumps(before), "utf-8")
        link_setup.add(link_setup.CLAUDE)
        self.assertEqual(link_setup.standing("claude"), link_setup.ON)
        now = json.loads(self.claude.read_text("utf-8"))
        self.assertIn("--link", now["mcpServers"]["copris"]["args"])
        copy = self.claude.with_name(f"{self.claude.name}.before-copris")
        self.assertEqual(json.loads(copy.read_text("utf-8")), before)
        link_setup.take_out(link_setup.CLAUDE)
        self.assertEqual(json.loads(self.claude.read_text("utf-8")), before)

    def test_damaged_file_is_left_alone(self):
        """A file that cannot be read is not changed."""
        self.claude.parent.mkdir()
        self.claude.write_text("{ not json")
        with self.assertRaises(link_setup.SetupError):
            link_setup.add(link_setup.CLAUDE)
        self.assertEqual(self.claude.read_text(), "{ not json")

    def test_chatgpt_keeps_the_rest(self):
        """Other tables and comments of ChatGPT stay as they are."""
        self.codex.parent.mkdir()
        before = (
            'model = "x"  # mine\n\n[mcp_servers.other]\ncommand = "y"\n'
            '\n[tui]\ntheme = "dark"\n'
        )
        self.codex.write_text(before)
        link_setup.add(link_setup.CHATGPT)
        link_setup.add(link_setup.CHATGPT)  # twice must not double it
        text = self.codex.read_text()
        self.assertEqual(text.count("[mcp_servers.copris]"), 1)
        self.assertIn("# mine", text)
        self.assertEqual(link_setup.standing("chatgpt"), link_setup.ON)
        link_setup.take_out(link_setup.CHATGPT)
        self.assertEqual(self.codex.read_text(), before)

    def test_test_library(self):
        """The test library is a copy, with a folder of its own for PDFs."""
        home = Path(self.dir.name)
        store = Store(home)
        store.keep(PAPER)
        store.save_settings(folder="/real", email="a@b.c")
        copy = Store(test_library.make(home, home))
        self.assertEqual(len(copy.library()), 1)
        self.assertNotEqual(copy.settings["folder"], "/real")
        self.assertEqual(copy.settings["email"], "a@b.c")
        copy.take_out(copy.library()[0].key)
        self.assertEqual(len(store.library()), 1)

    def test_every_removing_word_is_known(self):
        """A button with "Remove" in its words needs permission to remove."""
        known = {say(k) for k in raw("link.removing")}
        # These words appear on a button or a menu entry that removes
        word = re.compile(
            r"^(?:remove|delete|clear|take out|take them)\b", re.I
        )
        permission = say("link.permission.delete")
        found = []

        def look(value):
            """Look through the language file.

            Arguments:
            value -- a text, list or group
            """
            if isinstance(value, dict):
                for one in value.values():
                    look(one)
            elif isinstance(value, str) and word.search(value):
                if len(value) < 40 and not value.endswith((".", "?")):
                    found.append(value)

        look(json.loads((ROOT / "copris/lang/en-GB.json").read_text("utf-8")))
        self.assertTrue(found)
        self.assertEqual(set(found) - known - {permission}, set())


class Moving(unittest.TestCase):
    """The library comes along from the time of the old name."""

    def setUp(self):
        """Make the folders as version 1.7.0 left them."""
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        home = self.home = Path(self.dir.name)
        names = {
            "XDG_DATA_HOME": str(home / "data"),
            "XDG_CONFIG_HOME": str(home / "config"),
            "LOCALAPPDATA": str(home / "data"),
        }
        patch = mock.patch.dict(os.environ, names)
        patch.start()
        self.addCleanup(patch.stop)
        self.papers = home / "Documents" / "Oxpecker" / "01_Literature"
        self.papers.mkdir(parents=True)
        self.pdf = self.papers / "2020_Example.pdf"
        self.pdf.write_bytes(b"%PDF")
        self.elsewhere = home / "other.pdf"
        self.elsewhere.write_bytes(b"%PDF")
        inner = "library" if sys.platform == "win32" else ""
        old = home / "data" / "oxpecker" / inner
        old.mkdir(parents=True)
        self.config = home / "config" / "oxpecker"
        if sys.platform == "win32":
            self.config = old
        self.config.mkdir(parents=True, exist_ok=True)
        store = Store(old)
        store.keep(PAPER)
        store.set_pdf(PAPER, self.pdf, "words")
        other = PAPER | {"doi": "10.1234/t1"}
        store.keep(other)
        store.set_pdf(other, self.elsewhere)
        store.save_spot(str(self.pdf), 4, 4.5)
        store.save_settings(
            email="a@b.c", filed=[["k", "/old/x.pdf", str(self.pdf), False]]
        )
        store.db.close()
        if self.config != old:
            (old / "settings.json").rename(self.config / "settings.json")

    def test_all_comes_along(self):
        """Library, settings, PDFs and reading positions are all there."""
        documents = self.home / "Documents"
        moving.bring_over(documents)
        moving.bring_over(documents)  # a second time changes nothing
        self.assertFalse((documents / "Oxpecker").exists())
        store = Store()
        self.assertIn("copris", str(store.data))
        self.assertEqual(store.settings["email"], "a@b.c")
        new = documents / "Copris" / "01_Literature" / self.pdf.name
        self.assertTrue(new.exists())
        self.assertEqual(store.entry(PAPER["doi"]).pdf, str(new))
        self.assertEqual(store.spot(str(new)), (4, 4.5))
        self.assertEqual(store.entry("10.1234/t1").pdf, str(self.elsewhere))
        self.assertEqual(
            store.settings["filed"], [["k", "/old/x.pdf", str(new), False]]
        )
        store.db.close()

    def test_old_folder_is_used_if_it_must(self):
        """Nothing goes missing if a folder cannot be renamed."""
        with mock.patch.object(Path, "rename", side_effect=OSError):
            moving.bring_over(self.home / "Documents")
        store = Store()
        self.assertEqual(len(store.library()), 2)
        self.assertEqual(store.entry(PAPER["doi"]).pdf, str(self.pdf))
        store.db.close()

    def test_new_folder_is_never_replaced(self):
        """A library with the new name stays as it is."""
        inner = "library" if sys.platform == "win32" else ""
        new = self.home / "data" / "copris" / inner
        new.mkdir(parents=True)
        (new / "mine.txt").write_text("mine")
        moving.bring_over(self.home / "Documents")
        self.assertEqual((new / "mine.txt").read_text(), "mine")
        self.assertTrue((self.home / "data" / "oxpecker").is_dir())


class Assistant:
    """A stand-in for Claude: it starts the connection program and talks."""

    def __init__(self, folder):
        """Start the program.

        Arguments:
        folder -- the folder with the files of the connection
        """
        self.number = 0
        self.program = subprocess.Popen(
            [sys.executable, "-m", "copris", "--link", str(folder)],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )

    def send(self, method, **params):
        """Send a request and wait for the answer.

        Arguments:
        method -- what to ask
        params -- the details
        """
        self.number += 1
        message = {
            "jsonrpc": "2.0",
            "id": self.number,
            "method": method,
            "params": params,
        }
        self.program.stdin.write(json.dumps(message).encode() + b"\n")
        self.program.stdin.flush()
        return json.loads(self.program.stdout.readline())

    def close(self):
        """Hang up. The program must end by itself."""
        self.program.stdin.close()
        self.program.wait(10)
        self.program.stdout.close()


class Connected(unittest.TestCase):
    """An assistant at work in the window."""

    @classmethod
    def setUpClass(cls):
        """Start Qt."""
        share = Qt.ApplicationAttribute.AA_ShareOpenGLContexts
        QApplication.setAttribute(share)
        cls.qt = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self):
        """Open the window with one paper, and connect."""
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        home = Path(self.dir.name)
        self.links = home / "links"
        self.links.mkdir()
        store = Store(home)
        store.save_settings(
            folder=str(home / "pdf"), openalex_key="top-secret-key"
        )
        store.keep(PAPER)
        self.app = AppViewModel(store, lambda: Sources(fetch=no_internet))
        self.app.link_folder = self.links
        theme.apply(self.qt, "light")
        self.w = MainWindow(self.app)
        self.w.first_look.stop()
        self.w.resize(1180, 800)
        self.w.show()
        self.vm = self.w.link
        self.claude = Assistant(self.links)

    def tearDown(self):
        """Close everything."""
        self.claude.close()
        self.w.close()
        self.settle()
        self.dir.cleanup()

    def settle(self, ms=60):
        """Let the app work for a moment."""
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def send(self, method, **params):
        """Send a request while the window goes on working."""
        got = []
        work = threading.Thread(
            target=lambda: got.append(self.claude.send(method, **params))
        )
        work.start()
        for _ in range(400):
            if not work.is_alive():
                break
            self.settle(25)
        self.assertTrue(got, "no answer")
        return got[0]

    def use(self, tool, **args):
        """Use a tool.

        Returns:
        (its text, True if it was refused or failed).
        """
        got = self.send("tools/call", name=tool, arguments=args)["result"]
        text = "".join(c.get("text", "") for c in got["content"])
        return text, got["isError"]

    def allow(self, *names):
        """Switch the connection on with these permissions."""
        self.vm.settings.save(may=list(names), full=False)
        self.vm.switch(True)

    def item(self, words):
        """Return the number of an item on the window."""
        text, _ = self.use("look", picture=False)
        # "12. button: Save (cannot be used now)"
        for number, line in re.findall(r"(?m)^(\d+)\. (.*)$", text):
            if words in line:
                return int(number)
        self.fail(f"{words} is not in:\n{text}")

    def test_handshake(self):
        """Old and new versions of the protocol are understood."""
        got = self.send(
            "initialize",
            protocolVersion="2025-06-18",
            clientInfo={"name": "local-agent-mode-copris"},
        )["result"]
        self.assertEqual(got["protocolVersion"], "2025-06-18")
        self.allow("see")
        self.use("copris_status")
        self.assertIn("Claude copris_status", self.vm.log_file.read_text())
        meta = {
            f"{link_relay.META}/protocolVersion": link_relay.STATELESS,
            f"{link_relay.META}/clientInfo": {"name": "new"},
        }
        got = self.send("server/discover", _meta=meta)["result"]
        self.assertIn(link_relay.STATELESS, got["supportedVersions"])
        self.assertEqual(got["resultType"], "complete")
        tools = self.send("tools/list")["result"]["tools"]
        self.assertNotIn("needs", tools[0])
        self.assertEqual(len(tools), len(link.tools()))
        self.assertIn("error", self.send("nonsense"))
        meta = {f"{link_relay.META}/protocolVersion": "1999-01-01"}
        wrong = self.send("tools/list", _meta=meta)["error"]
        self.assertEqual(wrong["code"], link_relay.BAD_VERSION)

    def test_off_is_off(self):
        """Nothing gets in while the connection is off, or after Stop."""
        self.assertFalse(self.vm.is_on)  # as it is for everybody at first
        self.assertTrue(self.use("copris_status")[1])
        self.assertFalse(meeting_file(self.links).exists())
        self.allow("see")
        self.assertFalse(self.use("copris_status")[1])
        self.vm.switch(False)
        self.assertTrue(self.use("copris_status")[1])

    def test_key_is_needed(self):
        """A program without the key is sent away, and others still get in."""
        self.allow("see")
        file = meeting_file(self.links)
        good = file.read_text()
        file.write_text(json.dumps(json.loads(good) | {"key": "00" * 32}))
        with self.assertRaises(OSError):
            ask(self.links, {"tool": "copris_status"})
        file.write_text(good)
        self.assertFalse(self.use("copris_status")[1])
        if sys.platform != "win32":
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)

    def test_each_permission(self):
        """Every tool is refused without its permission."""
        self.allow()
        for tool in link.tools():
            if tool["needs"]:
                text, wrong = self.use(tool["name"])
                self.assertTrue(wrong, tool["name"])
                self.assertIn("Not allowed", text)
        log = self.vm.log_file.read_text("utf-8")
        self.assertIn("[refused]", log)
        self.allow("read")
        self.assertFalse(self.use("list_papers")[1])
        self.assertTrue(self.use("look")[1])

    def test_read_and_write(self):
        """The library is read, and a note says who wrote it."""
        self.allow("read", "write")
        text, _ = self.use("list_papers", words="rhinos woody")
        self.assertIn(PAPER["doi"], text)
        self.assertIn("0 papers", self.use("list_papers", words="lion")[0])
        text, _ = self.use("read_paper", key=PAPER["doi"])
        self.assertIn("Anna Example", text)
        self.assertTrue(self.use("read_paper", key="nothing")[1])
        self.assertTrue(self.use("add_note", project=99, text="x")[1])
        number = self.w.projects.create("Insects")
        text, wrong = self.use(
            "add_note", project=number, text="A thought", key=PAPER["doi"]
        )
        self.assertFalse(wrong, text)
        text, _ = self.use("read_project", project=number)
        self.assertIn("[ai, about 10.1234/t0] A thought", text)
        self.assertTrue(self.use("add_note", project=number, text=" ")[1])

    def test_look_and_use(self):
        """An assistant sees the window, goes to a page, types and presses."""
        self.allow("see", "use")
        got = self.send("tools/call", name="look", arguments={})["result"]
        picture = base64.b64decode(got["content"][0]["data"])
        self.assertEqual(picture[1:4], b"PNG")
        self.assertFalse(self.use("go_to_page", page="settings")[1])
        self.assertEqual(self.w.here, "settings")
        self.w.settings("assistant")
        text, _ = self.use("look", picture=False)
        self.assertNotIn("top-secret-key", text)
        self.assertNotIn(say("link.on"), text)  # its own permissions
        self.assertNotIn(say("link.stop"), text)
        if SHOTS:
            self.w.pages["settings"].ensureWidgetVisible(
                self.w.pages["settings"].link.full
            )
            self.settle(200)
            self.w.grab().save(f"{SHOTS}/60-link.png")
        words = say("settings.part.search")
        self.assertFalse(self.use("press", item=self.item(words))[1])
        text, _ = self.use("look", picture=False)
        self.assertNotIn("top-secret-key", text)
        email = next(
            i
            for i, (one, _) in enumerate(self.w.hands.items, 1)
            if one is self.w.pages["settings"].email
        )
        self.assertFalse(self.use("type_text", item=email, text="a@b.c")[1])
        self.assertEqual(self.w.pages["settings"].email.text(), "a@b.c")
        for _ in range(40):  # it is saved a moment after the last letter
            if self.app.store.settings["email"]:
                break
            self.settle(150)
        self.assertEqual(self.app.store.settings["email"], "a@b.c")
        self.assertFalse(self.use("resize_window", width=600, height=700)[1])
        self.assertEqual(self.w.width(), 600)
        self.assertFalse(self.use("scroll", screens=1)[1])
        self.assertFalse(self.use("press_key", key="PageDown")[1])
        self.assertTrue(self.use("press_key", key="NoSuchKey")[1])
        pressed = []
        keys = QShortcut(QKeySequence("K"), self.w)
        keys.activated.connect(lambda: pressed.append(1))
        self.w.setFocus()
        self.assertFalse(self.use("press_key", key="K")[1])
        self.assertEqual(pressed, [1])
        keys.setEnabled(False)
        self.use("look", picture=False)
        title = next(
            i
            for i, (one, _) in enumerate(self.w.hands.items, 1)
            if isinstance(one, QLabel)
        )
        self.assertTrue(self.use("type_text", item=title, text="a")[1])
        self.assertTrue(self.use("press", item=9999)[1])

    def test_press_at(self):
        """A place in the picture is pressed, but never the bar with Stop."""
        self.allow("see", "use")
        self.use("look")
        one = self.w.buttons["library"]
        place = one.mapTo(self.w, one.rect().center())
        scale = self.w.hands.scale
        x, y = round(place.x() / scale), round(place.y() / scale)
        self.assertFalse(self.use("press_at", x=x, y=y)[1])
        self.assertEqual(self.w.here, "library")
        self.use("look")
        bar = next(
            w
            for w in self.w.findChildren(QPushButton)
            if w.text() == say("link.stop")
        )
        place = bar.mapTo(self.w, bar.rect().center())
        x, y = round(place.x() / scale), round(place.y() / scale)
        self.assertTrue(self.use("press_at", x=x, y=y)[1])
        self.assertTrue(self.vm.is_on)

    def test_dialog(self):
        """A dialog that a button opens can be seen, filled in and closed."""
        self.allow("see", "use")
        given = []

        def open_it():
            """Open a dialog that waits, as the app does in many places."""
            given.append(QInputDialog.getText(self.w, "A dialog", "Name"))

        one = button("Open a dialog", open_it)
        self.w.pages["home"].box.insertWidget(0, one)
        self.settle()
        number = self.item("button: Open a dialog")
        got = []

        def talk():
            """Press, look, type and close (in the background)."""

            def use(name, **args):
                """Use a tool and return its text."""
                found = self.claude.send(
                    "tools/call", name=name, arguments=args
                )["result"]
                got.append(found["content"][-1]["text"])
                return got[-1]

            def find(words):
                """Return the number of an item in the last list."""
                # "3. button: Cancel"
                line = re.search(rf"(?m)^(\d+)\. {words}", got[-1])
                return int(line.group(1))

            use("press", item=number)
            use("look")
            use("type_text", item=find("field"), text="Insects")
            use("press", item=find("button: OK"))

        work = threading.Thread(target=talk)
        work.start()
        while work.is_alive():
            self.settle(50)
        self.assertIn("In front: A dialog", got[1])
        self.assertEqual(given, [("Insects", True)])

    def remove_button(self):
        """Put a button that removes something on the page."""
        self.pressed = []
        one = button(say("project.remove"), lambda: self.pressed.append(1))
        self.w.pages["home"].box.insertWidget(0, one)
        self.settle()
        return self.item(f"button: {say('project.remove')}")

    def answer(self, choice):
        """Answer the question to the person as soon as it is there."""

        def look():
            """Press the button, or look again a little later."""
            box = self.w.hands.question
            if box:
                self.w.grab()
                if SHOTS:
                    box.grab().save(f"{SHOTS}/61-link-question.png")
                box.button(choice).click()
            else:
                QTimer.singleShot(50, look)

        QTimer.singleShot(50, look)

    def test_removing(self):
        """Removing is refused, asked, or done, as the person chose."""
        buttons = QMessageBox.StandardButton
        self.allow("see", "use")
        text, wrong = self.use("press", item=self.remove_button())
        self.assertTrue(wrong)
        self.assertEqual(self.pressed, [])
        self.allow("see", "use", "delete")
        one = self.item(f"button: {say('project.remove')}")
        self.answer(buttons.No)
        self.assertTrue(self.use("press", item=one)[1])
        self.assertEqual(self.pressed, [])
        one = self.item(f"button: {say('project.remove')}")
        self.answer(buttons.Yes)
        self.assertFalse(self.use("press", item=one)[1])
        self.assertEqual(self.pressed, [1])
        self.vm.allow_all(True)
        one = self.item(f"button: {say('project.remove')}")
        self.assertFalse(self.use("press", item=one)[1])
        self.assertEqual(self.pressed, [1, 1])

    def test_open_needs_permission(self):
        """A closed app is only opened if the person allows its use."""
        self.allow("see")
        self.vm.server.stop()
        text, wrong = self.use("open_copris")
        self.assertTrue(wrong)
        self.assertIn("not allowed", text)


if __name__ == "__main__":
    unittest.main()
