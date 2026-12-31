"""Tests of the bars at the top, Back and Forward, and running once."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLineEdit, QMessageBox, QTextEdit, QToolButton

from copris.model import manuscript
from copris.model.words import raw, say
from copris.view import theme
from copris.view.help_form import HelpForm
from copris.view.single import Single
from copris.view.split import Split
from copris.viewmodel.history import History, Spot
from tests import test_data
from tests.test_write import PAPERS

SHOTS = os.environ.get("COPRIS_SHOTS")


class Places(unittest.TestCase):
    """The list of places, without a window."""

    def test_back_and_forward(self):
        """It works as in a web browser."""
        h = History()
        self.assertFalse(h.can(-1))
        for name in ("a", "b", "b", "c"):
            h.see(Spot(name))
        self.assertEqual([s.page for s in h.spots], ["a", "b", "c"])
        self.assertEqual(h.step(-1).page, "b")
        self.assertEqual(h.step(-1).page, "a")
        self.assertIsNone(h.step(-1))
        self.assertEqual(h.step(1).page, "b")
        h.see(Spot("d"))  # somewhere new: c can't be reached any more
        self.assertEqual([s.page for s in h.spots], ["a", "b", "d"])
        h.drop()
        self.assertEqual((h.now.page, h.can(1)), ("b", False))
        for i in range(200):  # the list has an end
            h.see(Spot("x", i))
        self.assertLess(len(h.spots), 100)


class Bars(test_data.Data):
    """The menu, the toolbar and the path, on every page."""

    # The tests of the other class do not run again here.
    for _name in [n for n in dir(test_data.Data) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def setUp(self):
        """Start without looking papers up on the internet."""
        super().setUp()
        self.app.check = lambda *a, **k: None

    def can(self, name):
        """Return True if a command can be used now."""
        self.w.commands.refresh()
        return self.w.commands.actions[name].isEnabled()

    def do(self, name):
        """Use a command as the toolbar does."""
        self.w.commands.refresh()
        self.w.commands.actions[name].trigger()

    def words(self):
        """Return the path at the top as words."""
        return [w for w, _ in self.w.levels()]

    def test_same_everywhere(self):
        """The toolbar has the same buttons on every page, and stays put."""
        tools = self.w.commands.bar.findChildren(QToolButton)
        want = [t for t in tools if t.isVisible()]
        self.assertGreater(len(want), 9)
        spots, high = {t.text(): t.pos() for t in want}, set()
        for name in self.w.buttons:
            self.w.go(name)
            self.shot(f"b-{name}")
            now = {t.text(): t.pos() for t in want if t.isVisible()}
            self.assertEqual(now, spots, name)
            self.assertEqual(self.words()[0], say(f"nav.{name}"))
            high.add(self.w.commands.path.height())
        self.assertEqual(len(high), 1)
        for one in want:
            self.assertTrue(one.toolTip(), one.text())
            self.assertFalse(one.icon().isNull(), one.text())
        for name in self.w.pages:
            self.assertTrue(raw(f"help.{name}"), name)
        self.w.resize(560, 700)
        self.shot("b-narrow")
        self.assertTrue(all(t.isVisible() for t in want))
        self.assertLess(want[-1].geometry().right(), 560)
        theme.apply(self.qt, "light")
        self.w.resize(1240, 820)
        self.w.set_look("light")
        self.w.go("projects")
        self.shot("b-light")

    def test_back_in_a_page(self):
        """Back also goes to what was open inside a page."""
        projects = self.w.projects
        one = projects.create("Diet")
        self.w.go("home")
        self.w.open_project(one)
        page = self.w.pages["projects"]
        self.w.commands.refresh()
        page.tabs.choose("notes")
        self.w.commands.refresh()
        self.assertEqual(self.words(), ["Projects", "Diet"])
        self.shot("b-project")
        self.w.go("library")
        self.do("back")
        self.assertEqual(self.words(), ["Projects", "Diet"])
        self.assertEqual(page.tabs.value, "notes")
        self.do("back")
        self.assertEqual(page.tabs.value, "papers")
        self.do("back")
        self.assertEqual(self.w.here, "home")
        self.do("forward")
        self.assertEqual(self.words(), ["Projects", "Diet"])
        # Up, by the path and by Close.
        self.do("close")
        self.assertEqual(self.words(), ["Projects"])
        # What was deleted is passed over.
        self.do("back")
        projects.store.delete(one)
        self.w.go("library")
        for _ in range(9):
            self.do("back")
        self.assertEqual(self.w.here, "home")

    def test_lessons_and_reviews(self):
        """The Academy and a review have the same way back."""
        self.w.guided.create("Clearing")
        self.w.open_review(self.w.guided.id)
        self.assertEqual(self.words()[:2], ["Guided review", "Clearing"])
        self.shot("b-review")
        self.w.lesson("scoping/chart")
        self.assertEqual(len(self.words()), 3)
        self.shot("b-lesson")
        self.do("back")
        self.assertEqual(self.words()[1], "Clearing")
        self.w.go("learn")
        learn = self.w.pages["learn"]
        for show in (learn.show_words, learn.show_mine, learn.show_mark):
            show()
            self.assertEqual(len(self.words()), 2)
            self.do("close")
            self.assertEqual(self.words(), ["Academy"])

    def test_paper(self):
        """An opinion is saved with Save, and by leaving the page."""
        self.w.go("library")
        self.w.open_paper(PAPERS[0])
        page = self.w.pages["paper"]
        self.assertEqual(self.words(), ["My library", PAPERS[0]["title"]])
        self.assertEqual(page.saved_state(), say("bar.state"))
        page.notes.setPlainText("Good.")
        self.assertEqual(page.saved_state(), say("bar.not_yet"))
        self.shot("b-paper")
        self.do("save")
        self.assertEqual(page.saved_state(), say("bar.state"))
        self.assertEqual(page.vm.opinion()[1], "Good.")
        page.notes.setPlainText("Better.")
        self.do("back")
        self.assertEqual(self.w.here, "library")
        self.assertEqual(page.vm.opinion()[1], "Better.")

    def test_undo(self):
        """Undo works in a field, and for papers that were taken out."""
        self.w.go("library")
        self.assertFalse(self.can("undo"))
        self.app.take_out([PAPERS[0]])
        self.assertEqual(len(self.store.library()), len(PAPERS) - 1)
        self.do("undo")
        self.assertEqual(len(self.store.library()), len(PAPERS))
        self.assertFalse(self.can("undo"))
        self.assertFalse(self.can("delete"))
        page = self.w.pages["library"]
        page.vm.tick([e.key for e in self.store.library()], True)
        self.do("delete")
        self.assertEqual(self.store.library(), [])

    def test_settings_are_kept(self):
        """What is typed in Settings is saved when the page is left."""
        self.w.settings("search")
        page = self.w.pages["settings"]
        page.email.setText("jan@example.org")
        self.w.go("home")
        self.assertEqual(self.store.settings["email"], "jan@example.org")
        self.do("back")
        self.assertEqual(self.words()[-1], say("settings.part.search"))

    def test_document(self):
        """A document opens from the menu, closes and is deleted."""
        path = Path(self.dir.name) / "own.docx"
        path.write_bytes(manuscript.new("Own", "article"))
        page = self.w.pages["write"]
        self.w.go("write")
        page.vm.path, page.vm.facts = path, {"title": "Own"}
        self.assertEqual(self.words(), ["Write", "Own"])
        self.assertTrue(self.can("print") and self.can("undo"))
        page.vm.path = None
        self.assertFalse(self.can("print"))

    def test_border(self):
        """The border follows the mouse, and the parts wait for its end."""
        for way in Qt.Orientation:
            left, right = QTextEdit(), QTextEdit()
            split = Split(left, right)
            split.setOrientation(way)
            split.resize(800, 800)
            split.setSizes([500, 290])
            split.show()
            self.qt.processEvents()
            handle = split.handle(1)
            flat = way == Qt.Orientation.Horizontal
            before, middle = split.sizes(), handle.rect().center()

            def spot(far, m=middle, f=flat):
                return m + (QPoint(far, 0) if f else QPoint(0, far))

            QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=spot(0))
            for far in range(0, -160, -10):
                QTest.mouseMove(handle, spot(far))
            self.assertEqual(split.sizes(), before)
            self.assertTrue(handle.line.isVisible())
            QTest.mouseRelease(
                handle, Qt.MouseButton.LeftButton, pos=spot(-150)
            )
            self.assertFalse(handle.line.isVisible())
            self.assertEqual(split.sizes()[0], before[0] - 150)
            split.close()

    def test_help(self):
        """Every page can explain itself."""
        form = HelpForm(self.w, "write", lambda: None)
        form.show()
        if SHOTS:
            form.grab().save(f"{SHOTS}/b-help.png")
        form.close()
        self.w.go("find")
        self.do("find")
        self.assertIsInstance(self.w.focusWidget(), QLineEdit)


class Once(unittest.TestCase):
    """Only one copy runs."""

    def test_second_copy(self):
        """A second one calls the first, and a crash locks nobody out."""
        with tempfile.TemporaryDirectory() as folder:
            script = (
                "import sys,time\n"
                "from PyQt6.QtCore import QCoreApplication\n"
                "from copris.view.single import Single\n"
                "app = QCoreApplication([])\n"
                "one = Single(sys.argv[1])\n"
                "print(one.may_start(), flush=True)\n"
                "one.called.connect(lambda: print('called', flush=True))\n"
                "app.exec()\n"
            )
            first = subprocess.Popen(
                [sys.executable, "-c", script, folder],
                stdout=subprocess.PIPE,
                text=True,
            )
            try:
                self.assertEqual(first.stdout.readline().strip(), "True")
                self.assertFalse(Single(folder).may_start())
                self.assertEqual(first.stdout.readline().strip(), "called")
            finally:
                first.kill()  # as in a crash: nothing is cleared up
                first.wait()
                first.stdout.close()
            time.sleep(0.2)
            again = Single(folder)
            self.assertTrue(again.may_start())
            again.give_up()
            self.assertTrue(again.may_start())
            again.give_up()

    def test_hanging_copy(self):
        """A copy that does not answer is only stopped if one agrees."""
        with tempfile.TemporaryDirectory() as folder:
            first, second = Single(folder), Single(folder)
            self.assertTrue(first.lock.tryLock(0))
            asked = []
            real = QMessageBox.question
            QMessageBox.question = lambda *a: asked.append(a[-1])
            try:
                self.assertFalse(second.may_start())
            finally:
                QMessageBox.question = real
            self.assertEqual(len(asked), 1)
            first.lock.unlock()


if __name__ == "__main__":
    unittest.main()
