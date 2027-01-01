"""Tests of the choice of a model, where it runs, and what is kept or sent."""

import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from copris.model import assistant, choice, graphics, old_icon, ollama
from copris.model.graphics import Place
from copris.model.sources import Sources
from copris.model.store import Store
from copris.model.words import raw, say
from copris.view.privacy import STEPS
from copris.viewmodel.app_vm import AppViewModel

LOG = (
    "using device Vulkan0 (NVIDIA GeForce GTX 1650) (0000:01:00.0) - 3549 MiB"
)
NEWER = "using device Vulkan0 (Radeon RX 6600 (RADV NAVI23)) - 7000 MiB free"
WITHOUT = "ggml_vulkan: No devices found.\nwarning: no usable GPU found"
DRIVER = (
    "NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  620.73.04"
    "  Release Build\nGCC version:  gcc version 15.2.0 (Ubuntu)\n"
)


class Card(unittest.TestCase):
    """Where the model runs is read, and never guessed."""

    def setUp(self):
        """Make a computer with a driver."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.place = Path(folder.name)
        running = self.place / "version"
        running.write_text(DRIVER)
        for name, value in (("RUNNING", running), ("INSTALLED", self.place)):
            patch = mock.patch.object(graphics, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def install(self, version):
        """Install the files of a version of the driver.

        Arguments:
        version -- its number
        """
        for file in self.place.glob("libnvidia*"):
            file.unlink()
        (self.place / f"libnvidia-glcore.so.{version}").touch()

    def test_log(self):
        """The log says which card it is, or that there is none."""
        self.install("620.73.04")
        got = graphics.from_log(LOG, False)
        self.assertEqual(got, Place("card", "NVIDIA GeForce GTX 1650"))
        self.assertEqual(
            graphics.from_log(NEWER, False).card,
            "Radeon RX 6600 (RADV NAVI23)",
        )
        self.assertEqual(graphics.from_log(WITHOUT, False).why, "none")
        self.assertEqual(graphics.from_log(LOG, True).why, "failed")
        self.assertIsNone(graphics.from_log("other words", False))

    def test_after_an_update_of_the_driver(self):
        """The person is told to start the computer again."""
        self.install("620.85.02")
        self.assertTrue(graphics.driver_waits())
        self.assertEqual(graphics.from_log(WITHOUT, False).why, "restart")
        self.install("620.73.04")
        self.assertFalse(graphics.driver_waits())
        (self.place / "version").unlink()  # no such card, or Windows
        self.assertFalse(graphics.driver_waits())


class Names(unittest.TestCase):
    """What the person is told about a model."""

    def test_kinds(self):
        """A slow, large or small model is called that."""
        theirs = {
            "gemma4:e2b": 7,
            "qwen3:4b": 2,
            "qwen3.5:27b": 17,
            "qwen3.5:0.8b": 1,
            "strange:3b": 2,
        }
        with mock.patch.object(assistant, "has_engine", lambda: False):
            got = choice.available(Path("/none"), theirs)
        kinds = {c.name: c.kind for c in got}
        self.assertEqual(
            list(kinds.values()), ["good", "small", "large", "slow", "unknown"]
        )
        for one in got:
            self.assertNotEqual(say(f"model.about.{one.kind}", gb=1), "")

    def test_nothing_from_someone_elses_computer(self):
        """A model in the cloud would send the paper away, so it is no choice."""
        answer = {
            "models": [
                {"name": "gemma4:e2b", "size": 7},
                {"name": "gemma4:31b-cloud", "size": 1},
                {"name": "gemma4:latest", "size": 1, "remote_host": "x"},
                {"name": "nomic-embed-text:latest", "size": 1},
            ]
        }
        with mock.patch.object(ollama, "_open", lambda _path: answer):
            self.assertEqual(ollama.models(), {"gemma4:e2b": 7})


class Chosen(unittest.TestCase):
    """The choice of the person, and what is kept."""

    @classmethod
    def setUpClass(cls):
        """Start Qt, if no window did."""
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        """Open an empty library on a computer with two models in Ollama."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.app = AppViewModel(Store(self.folder), Sources)
        self.addCleanup(self.app.store.db.close)
        self.addCleanup(self.app.close)
        self.stopped = []
        for where, name, value in (
            (ollama, "wake", lambda: True),
            (ollama, "models", lambda: {"gemma4:e2b": 7, "qwen3:4b": 2}),
            (ollama.Helper, "warm", lambda _: None),
            (ollama.Helper, "place", lambda _: Place("card")),
            (ollama.Helper, "stop", lambda h: self.stopped.append(h.name)),
            (assistant, "has_engine", lambda: False),
        ):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def rest(self, is_ready):
        """Let the app work until something is so.

        Arguments:
        is_ready -- the function that looks
        """
        for _ in range(200):
            self.qt.processEvents()
            if is_ready():
                return
            self.qt.thread().msleep(10)
        self.fail("it took too long")

    def test_only_one_is_loaded(self):
        """Another model takes the place of the first one."""
        pick, model = self.app.picker, self.app.model
        self.assertEqual((pick.name, pick.is_automatic), ("gemma4:e2b", True))
        model.warm()
        self.rest(lambda: pick.can_change and model.placed)
        self.assertEqual(pick.where(), ("Runs on the graphics card.", False))
        pick.choose("ollama:qwen3:4b")
        self.rest(lambda: pick.can_change and model.placed)
        self.assertEqual(self.stopped, ["gemma4:e2b"])
        self.assertEqual((pick.name, pick.is_automatic), ("qwen3:4b", False))
        # The person knows that it is slow, so no card says so again.
        self.assertEqual(self.app.setup.need, "")
        pick.choose("")
        self.assertEqual(pick.name, "gemma4:e2b")
        self.rest(lambda: pick.can_change)

    def test_a_model_that_is_gone(self):
        """The app chooses again if the chosen model was deleted."""
        self.app.store.save_settings(model="ollama:gone:7b")
        self.assertEqual(self.app.picker.name, "gemma4:e2b")
        self.app.store.save_settings(model="own:gone.gguf")
        self.assertEqual(self.app.picker.key, "ollama:gemma4:e2b")

    def test_asking_each_time(self):
        """Explain this only asks if there is something to choose."""
        pick = self.app.picker
        self.assertTrue(pick.must_ask)
        pick.set_ask(False)
        self.assertFalse(pick.must_ask)
        pick.set_ask(True)
        self.app.model.names = {"gemma4:e2b": 7}
        self.assertFalse(pick.must_ask)

    def test_updates_need_a_yes(self):
        """Nothing is asked of GitHub before the person agreed."""
        asked = []
        updates = self.app.updates
        with mock.patch(
            "copris.viewmodel.update_vm.update.look",
            lambda: asked.append(1),
        ):
            updates.look_for_update(False)
            self.assertTrue(updates.must_ask)
            self.assertFalse(self.app.jobs.running)
            updates.may_look(False)
            updates.look_for_update(False)
            self.assertEqual((asked, updates.must_ask), ([], False))
            updates.may_look(True)
            self.rest(lambda: asked and not self.app.jobs.running)
        today = date.today().isoformat()
        self.assertEqual(self.app.store.settings["looked_for_update"], today)

    def test_an_earlier_no_still_counts(self):
        """Who turned it off before is not asked again; the others are."""
        for before, now in ((False, False), (True, None)):
            file = self.app.store.settings_file
            file.write_text(json.dumps({"look_for_updates": before}))
            store = Store(self.folder)
            self.assertIs(store.settings["may_look"], now)
            self.assertNotIn("look_for_updates", store.settings)
            store.db.close()

    def test_deleting_the_record(self):
        """It goes to a file for the bin, and one line says so."""
        log = self.app.store.ai
        log.add("k", "Browse", "question", "Gemma", "What?")
        log.add("k", "Browse", "copied", "Gemma", "")
        self.assertEqual(log.size, 2)
        log.clear()
        self.assertEqual(log.size, 0)
        (line,) = log.uses({"other": "Another paper"})
        self.assertEqual(line[2], "Record deleted")
        self.assertIn("2 lines", line[4])
        log.add("k", "Browse", "question", "Gemma", "Again?")
        log.clear()
        self.assertEqual(len(log.uses()), 2)  # an earlier line stays


class Icon(unittest.TestCase):
    """The icon from before the app was called Copris."""

    def test_replace(self):
        """A dead icon is found, and replaced by one that works."""
        with tempfile.TemporaryDirectory() as name:
            desktop = Path(name)
            menu = desktop / "menu"
            menu.mkdir()
            old = desktop / "oxpecker.desktop"
            with mock.patch.object(old_icon, "MENUS", (menu,)):
                self.assertIsNone(old_icon.find(desktop))
                try:
                    old.symlink_to(desktop / "gone")
                except OSError:
                    self.skipTest("no links on this system")
                self.assertIsNone(old_icon.find(desktop))  # nothing better
                (menu / "copris.desktop").write_text("[Desktop Entry]")
                self.assertEqual(old_icon.find(desktop), old)
                old_icon.replace(old)
                self.assertFalse(old.is_symlink())
                new = desktop / "copris.desktop"
                self.assertEqual(new.read_text(), "[Desktop Entry]")


class Told(unittest.TestCase):
    """What is sent is said in words, for every step."""

    def test_every_step(self):
        """Each step names who gets something, and what."""
        self.assertEqual(set(STEPS), set(raw("privacy.sent")))
        self.assertEqual(set(STEPS), set(raw("privacy.name")))
        for name in STEPS:
            for who, what in raw(f"privacy.sent.{name}"):
                self.assertTrue(who and what.endswith("."))


if __name__ == "__main__":
    unittest.main()
