"""Tests of the bars at the top, Back and Forward, and running once."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QToolButton,
)

from copris.model import assistant, checker, manuscript, ollama
from copris.model.graphics import Place
from copris.model.sources import Sources
from copris.model.words import raw, say
from copris.view.check_view import CheckView
from copris.view.help_form import HelpForm
from copris.view.model_picker import ModelForm
from copris.view.privacy import SentForm
from copris.view.removing import DeleteForm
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
        self.app.checks.check = lambda *a, **k: None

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

    def test_only_where_one_works(self):
        """The toolbar is there in a document, and only Back elsewhere."""
        bars, line = (
            self.w.menuBar(),
            self.w.commands.bar,
        ), self.w.commands.path
        for name in self.w.buttons:
            self.w.go(name)
            self.shot(f"b-{name}")
            self.assertFalse(any(b.isVisible() for b in bars), name)
            self.assertTrue(line.back.isVisible(), name)
            self.assertTrue(raw(f"help.{name}"), name)
        line.back.click()
        self.assertEqual(self.w.here, list(self.w.buttons)[-2])
        self.w.resize(560, 700)
        self.shot("b-narrow")
        self.w.go("write")
        page = self.w.pages["write"]
        page.vm.path, page.vm.facts = Path("Own.docx"), {"title": "Own"}
        self.w.commands.refresh()
        self.assertTrue(all(b.isVisible() for b in bars))
        self.assertFalse(line.back.isVisible())
        want = self.w.commands.bar.findChildren(QToolButton)
        want = [t for t in want if t.isVisible()]
        self.assertGreater(len(want), 9)
        self.assertLess(want[-1].geometry().right(), 560)
        for one in want:
            self.assertTrue(one.toolTip(), one.text())
            self.assertFalse(one.icon().isNull(), one.text())
        page.vm.path = None
        self.w.commands.refresh()
        self.assertFalse(any(b.isVisible() for b in bars))
        self.w.resize(1240, 820)
        self.w.set_look("light")
        self.w.go("projects")
        self.shot("b-light")

    def test_menu_goes_to_the_start(self):
        """A page in the menu starts again if one is inside it already."""
        self.w.guided.create("Clearing")
        self.w.open_review(self.w.guided.id)
        self.w.go("guided")
        self.assertEqual(self.words(), ["Guided review"])

    def test_saved_by_itself(self):
        """An opinion is saved a moment after someone stops typing."""
        self.w.open_paper(PAPERS[0])
        page = self.w.pages["paper"]
        page.notes.setPlainText("Good.")
        for _ in range(9):
            self.w.commands.refresh()
        self.assertEqual(page.vm.opinion()[1], "Good.")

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

    def test_checks_open(self):
        """Every check shows where it looked and what was answered."""
        notice = {
            "type": "retraction",
            "DOI": "10.1/n",
            "source": "retraction-watch",
            "updated": {
                "timestamp": 5,
                "date-time": "2017-05-26T00:00:00Z",
            },
        }
        cross = {
            "title": ["Browse of black rhinos"],
            "issued": {"date-parts": [[2014, 3]]},
            "updated-by": [notice],
        }
        work = {
            "id": "W2",
            "display_name": "Browse of black rhinos",
            "referenced_works": ["W1"],
        }

        def answer(url, email=""):
            """Stand in for both databases."""
            if "crossref" in url:
                return {"message": cross}
            return {"results": []} if "filter" in url else work

        report = checker.check(
            Sources(fetch=answer), PAPERS[0]["doi"], None, "Rhinos ate. " * 40
        )
        self.w.open_paper(PAPERS[0])
        self.app.checks._checked(PAPERS[0], report)
        page = self.w.pages["paper"]
        self.qt.processEvents()
        checks = page.findChildren(CheckView)
        self.assertGreater(len(checks), 3)
        first, last = checks[0], checks[-1]
        self.assertTrue(first.inside.isVisible())  # a problem is open
        words = " ".join(w.text() for w in first.findChildren(QLabel))
        for part in ("Crossref", "2017-05-26", "10.1/n", "OpenAlex"):
            self.assertIn(part, words)
        self.assertIsNone(last.inside)
        for one in checks[1:]:
            one.switch.click()
            self.assertTrue(one.inside.isVisible())
        self.shot("b-checks")
        page.verticalScrollBar().setValue(700)
        self.shot("b-checks-low")
        # It stays open when the page is drawn again, and also after closing.
        page._news()
        self.qt.processEvents()
        checks = page.findChildren(CheckView)
        self.assertTrue(checks[-1].inside.isVisible())
        checks[-1].switch.click()
        self.assertFalse(checks[-1].inside.isVisible())
        self.w.resize(560, 800)
        self.shot("b-checks-narrow")
        # The report that is kept has it too.
        kept = self.store.entry(PAPERS[0]["doi"]).report
        self.assertEqual(kept.findings[0].looks[0].service, "Crossref")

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


class Consent(test_data.Data):
    """What the app asks, and what it says before something is sent."""

    # The tests of the other class do not run again here.
    for _name in [n for n in dir(test_data.Data) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    @staticmethod
    def settle(ms=150):
        """Let the window work for a moment.

        Arguments:
        ms -- how long, in milliseconds
        """
        QTest.qWait(ms)

    def wait(self, is_ready):
        """Wait until something is so.

        Arguments:
        is_ready -- the function that looks
        """
        for _ in range(160):
            if is_ready():
                return
            QTest.qWait(50)
        self.fail("it took too long")

    def setUp(self):
        """Act as a computer with two models in Ollama."""
        two = {"gemma4:e2b": 7_200_000_000, "qwen3:4b": 2_500_000_000}
        for where, name, value in (
            (ollama, "wake", lambda: True),
            (ollama, "models", lambda: two),
            (ollama.Helper, "warm", lambda _: None),
            (ollama.Helper, "stop", lambda _: None),
            (assistant, "has_engine", lambda: False),
            (
                ollama.Helper,
                "place",
                lambda h: (
                    Place("card", "NVIDIA GeForce GTX 1650")
                    if h.name == "gemma4:e2b"
                    else Place("processor", why="restart")
                ),
            ),
        ):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        super().setUp()

    def button(self, part, key):
        """Return the button with these words.

        Arguments:
        part -- the part of the window to look in
        key -- its words, as a key of the language file
        """
        return next(
            b
            for b in part.findChildren(QPushButton)
            if b.text() == say(key) and not b.isHidden()
        )

    def shots(self, name):
        """Save a picture of the window, in both looks and narrow.

        Arguments:
        name -- the name of the file
        """
        if not SHOTS:
            return
        for look, width in (("light", 1400), ("dark", 1400), ("dark", 560)):
            self.w.set_look(look)
            self.w.resize(width, 1000)
            self.settle(250)
            kind = "narrow" if width < 600 else look
            self.w.grab().save(f"{SHOTS}/c-{name}-{kind}.png")
        self.w.resize(1400, 1000)

    def test_asked_at_home(self):
        """The question stands on Home until there is an answer."""
        home = self.w.pages["home"]
        self.w.go("home")
        self.settle()
        self.assertTrue(home.asked.isVisible())
        self.assertTrue(home.asked.property("person_only"))
        self.shots("ask")
        self.button(home.asked, "privacy.ask_no").click()
        self.settle()
        self.assertFalse(home.asked.isVisible())
        self.assertIs(self.app.store.settings["may_look"], False)

    def test_what_is_sent(self):
        """Each place says it, and leads to the page about privacy."""
        home = self.w.pages["home"]
        self.w.go("home")
        form = SentForm(self.w, "check")
        form.show()
        self.settle()
        if SHOTS:
            form.grab().save(f"{SHOTS}/c-sent.png")
        self.button(form, "privacy.all").click()
        self.settle()
        page = self.w.pages["settings"]
        self.assertEqual(self.w.here, "settings")
        self.assertEqual(page.tabs.value, "privacy")
        self.assertTrue(self.button(home, "privacy.more"))
        self.shots("privacy")
        page.verticalScrollBar().setValue(900)
        self.shots("privacy-lower")
        self.w.go("find")
        self.assertTrue(self.button(self.w.pages["find"], "privacy.more"))
        self.shots("find")

    def test_choose_a_model(self):
        """The menu shows what is used, where it runs, and changes it."""
        page = self.w.pages["settings"]
        self.w.go("settings")
        page.open("assistant")
        self.app.model.warm()
        self.wait(lambda: "GTX 1650" in page.picker.where.text())
        self.assertIn("gemma4:e2b", page.picker.button.text())
        self.shots("model")
        menu = page.picker.menu
        menu.aboutToShow.emit()
        slow = next(a for a in menu.actions() if a.text() == "qwen3:4b")
        self.assertIn("minutes", slow.toolTip())
        slow.trigger()
        self.wait(lambda: "Restart" in page.picker.where.text())
        self.assertIn("qwen3:4b", page.picker.button.text())
        self.assertFalse(page.no_model.isVisible())  # it was a free choice
        self.shots("model-slow")

    def test_asked_which_model(self):
        """Explain this lets the person choose, with a few words on each."""
        form = ModelForm(self.w, self.app.picker, "model.go")
        form.show()
        self.settle()
        if SHOTS:
            form.grab().save(f"{SHOTS}/c-which.png")
        form.choices["ollama:qwen3:4b"].setChecked(True)
        form.ask.setChecked(False)
        form.go.click()
        self.assertEqual(self.app.picker.name, "qwen3:4b")
        self.wait(lambda: self.app.picker.can_change)
        # The next time nothing is asked, so this does not wait.
        self.assertTrue(ModelForm.agrees(self.w, self.app.picker))

    def test_delete_the_record(self):
        """After a no nothing changed; after a yes it is in the bin."""
        page, log = self.w.pages["settings"], self.app.store.ai
        log.add("k", "Browse", "question", "Gemma", "What?")
        self.w.go("settings")
        page.open("assistant")
        files = lambda: list(self.app.store.data.glob("Use*.csv"))  # noqa
        with mock.patch.object(DeleteForm, "agrees", lambda *_: False):
            page.ai_delete.click()
        self.assertEqual((log.size, files()), (1, []))
        with mock.patch.object(DeleteForm, "agrees", lambda *_: True):
            page.ai_delete.click()
        self.assertEqual((log.size, files()), (0, []))
        self.assertFalse(page.ai_delete.isEnabled())


if __name__ == "__main__":
    unittest.main()
