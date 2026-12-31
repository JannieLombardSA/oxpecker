"""Tests of writing: the documents, the citations in them and the page."""

import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from io import BytesIO
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from PyQt6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

from copris.model import manuscript
from copris.model.net import NetError
from copris.model.review import paper_key
from copris.model.sources import Sources
from copris.model.store import Store
from copris.view import theme
from copris.view.main_window import MainWindow
from copris.viewmodel.app_vm import AppViewModel
from copris.viewmodel.write_vm import office

SHOTS = os.environ.get("COPRIS_SHOTS")


def paper(i, title, authors, year):
    """Return a paper dictionary.

    Arguments:
    i -- a number for its DOI
    title, authors, year -- what it is about
    """
    return {
        "id": f"W{i}",
        "doi": f"10.1/{i}",
        "title": title,
        "abstract": "",
        "authors": authors,
        "year": year,
        "journal": "Koedoe",
        "type": "article",
        "status": "",
        "cited": 0,
        "volume": "5",
        "issue": "",
        "first": "1",
        "last": "9",
        "free": False,
        "pdfs": [],
        "page": "",
        "copy": "",
        "sources": [],
    }


PAPERS = [
    paper(1, "Browse of black rhinos", ["Gerhard Smit"], 2014),
    paper(2, "Counting trees", ["Ann Adams", "Bo Brown", "Cy Clark"], 2020),
]


def text_of(data):
    """Return the main part of a document as XML.

    Arguments:
    data -- the content of the .docx file
    """
    with zipfile.ZipFile(BytesIO(data)) as z:
        return z.read("word/document.xml").decode("utf-8")


class Documents(unittest.TestCase):
    """What the app does to a document without the editor."""

    def test_new(self):
        """A new document has its headings and a place for the list."""
        data = manuscript.new("Browse & trees", "article")
        text = text_of(data)
        self.assertIn("Browse &amp; trees", text)
        self.assertIn("Methods", text)
        self.assertEqual(text.count(manuscript.LIST), 1)
        self.assertGreater(manuscript.words_of(data), 5)

    def test_list_added(self):
        """A document of another program gets a place for the list."""
        data = manuscript.new("A", "free")
        text = text_of(data)
        start, end = text.index("<w:sdt>"), text.index("</w:sdt>") + 8
        bare = {"word/document.xml": text[:start] + text[end:]}
        with zipfile.ZipFile(BytesIO(data)) as z:
            files = {n: z.read(n) for n in z.namelist()}
        out = BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for name, content in {**files, **bare}.items():
                z.writestr(name, content)
        made = text_of(manuscript.with_list(out.getvalue()))
        self.assertIn(manuscript.LIST, made)
        self.assertLess(made.index("</w:sdt>"), made.index("<w:sectPr"))

    def test_not_word(self):
        """Another file is refused with a reason."""
        for bad in (b"text", b"PK\x03\x04"):
            with self.assertRaises(ValueError):
                manuscript.check(bad)

    def test_code(self):
        """A citation survives being written in a document."""
        items = [{"key": "k", "page": "4", "facts": {"title": 'A "b" {c}'}}]
        code = manuscript.code(items, "(Smit 2014)", True)
        got = manuscript.decode(code)
        self.assertEqual((got["items"], got["by_name"]), (items, True))
        self.assertEqual(manuscript.decode(" PAGE "), {})
        self.assertEqual(manuscript.decode(" ADDIN COPRIS_ITEM {bad"), {})

    def test_plain(self):
        """A citation loses its tags but keeps its raised numbers."""
        self.assertEqual(
            manuscript.plain("a<sup>1,2</sup>"), "a\u00b9\u02d2\u00b2"
        )
        self.assertEqual(manuscript.plain("<i>Smit</i> &#38; Bo"), "Smit & Bo")

    def test_paragraphs(self):
        """The looks in a reference are kept."""
        made = manuscript.paragraphs(["Smit. <i>Koedoe</i> <b>5</b>."])
        runs = made[0]["content"]
        self.assertEqual(runs[1]["formatting"], {"italic": True})
        self.assertEqual(runs[3]["formatting"], {"bold": True})
        self.assertEqual(len(manuscript.paragraphs([])), 1)
        made = manuscript.paragraphs(
            ['<div class="csl-left-margin">[1]</div><div>Smit</div>']
        )
        texts = [r["content"][0]["text"] for r in made[0]["content"]]
        self.assertEqual("".join(texts), "[1] Smit")


class Page(unittest.TestCase):
    """The page with the real editor."""

    @classmethod
    def setUpClass(cls):
        """Start Qt."""
        share = Qt.ApplicationAttribute.AA_ShareOpenGLContexts
        QApplication.setAttribute(share)
        cls.qt = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self):
        """Open a window with two papers in the library."""
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.problems = []
        for name in ("warning", "information"):
            self.addCleanup(
                setattr, QMessageBox, name, getattr(QMessageBox, name)
            )
            setattr(QMessageBox, name, lambda *a: self.problems.append(a[-1]))
        store = Store(tempfile.mkdtemp(dir=self.dir.name))
        folder = Path(self.dir.name) / "Copris" / "Papers"
        folder.mkdir(parents=True)
        store.save_settings(folder=str(folder), advised=True)
        for p in PAPERS:
            store.keep(p)
        self.app = AppViewModel(store, lambda: Sources(fetch=self._nothing))
        theme.apply(self.qt, "light")
        self.w = MainWindow(self.app)
        self.w.resize(1240, 820)
        self.w.show()
        self.w.go("write")
        self.page = self.w.pages["write"]
        self.page._elsewhere = lambda path: None

    def tearDown(self):
        """Close the window. Nothing may have gone wrong."""
        self.w.close()
        self.rest(100)
        self.assertEqual(self.problems, [])

    @staticmethod
    def _nothing(url, email=""):
        """Stand in for the internet, which is not used here."""
        raise NetError(url)

    @staticmethod
    def rest(ms):
        """Let the app work for a moment."""
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def wait(self, ready, seconds=60):
        """Wait until something is true."""
        end = time.time() + seconds
        while time.time() < end:
            if ready():
                return
            self.rest(50)
        self.fail("waited too long")

    def shot(self, name):
        """Save a picture of the window."""
        self.rest(400)
        if SHOTS:
            self.w.grab().save(f"{SHOTS}/{name}.png")

    def start(self, kind="article"):
        """Make a document and wait until it is shown."""
        self.page.vm.create("Browse on the reserve", kind)
        self.wait(lambda: self.page.vm.pages)
        self.rest(500)

    def click(self, y):
        """Click in the text.

        Arguments:
        y -- how far down
        """
        web = self.page.editor.web.focusProxy()
        QTest.mouseClick(
            web, Qt.MouseButton.LeftButton, pos=QPoint(web.width() // 2, y)
        )
        self.rest(400)
        return web

    def saved(self):
        """Wait until everything is saved, and return the text as XML."""
        vm = self.page.vm
        vm.save()
        self.wait(lambda: not vm.dirty and not vm.saving)
        self.rest(300)
        self.wait(lambda: not vm.dirty and not vm.saving)
        return text_of(vm.path.read_bytes())

    def test_write(self):
        """Typing, citing and changing the style end up in the file."""
        vm = self.page.vm
        self.start()
        self.shot("50-write")
        web = self.click(330)
        QTest.keyClicks(web, "Black rhinos eat woody plants ")
        self.rest(800)
        self.assertTrue(vm.dirty)
        self.page.cite([paper_key(PAPERS[0])], "4", False)
        self.wait(lambda: vm.cited_keys() == [paper_key(PAPERS[0])])
        self.page.cite([paper_key(PAPERS[1])], "", True)
        self.wait(lambda: len(vm.cited_keys()) == 2)
        self.rest(800)
        self.shot("51-cited")
        text = self.saved()
        self.assertIn("Black rhinos eat woody plants", text)
        self.assertIn(manuscript.MARK, text)
        self.assertIn("Smit", text)
        self.assertIn("Adams et al.", text)
        listed = text[text.index(manuscript.LIST) :]
        self.assertIn("Counting trees", listed)
        self.assertIn("Koedoe", listed)
        before = text
        numbered = "ieee"
        vm.set_style(numbered)
        self.rest(1500)
        text = self.saved()
        self.assertNotEqual(before, text)
        self.assertIn("[1", text)
        # The page keeps everything while the person is elsewhere.
        self.w.go("home")
        self.w.go("write")
        self.assertTrue(vm.is_open)
        out = Path(self.dir.name) / "out.pdf"
        self.page.write_pdf(out)
        self.wait(out.is_file)
        self.rest(500)
        self.assertGreater(out.stat().st_size, 5000)
        if SHOTS:
            shutil.copyfile(out, f"{SHOTS}/written.pdf")
        self.page.close_document()
        self.assertFalse(vm.is_open)
        self.assertIsNone(self.page.editor.web)
        self.page.refresh()
        self.shot("52-documents")
        again = vm.documents()
        self.assertEqual(again[0][1], "Browse on the reserve")
        self.page.open(again[0][0])
        self.assertEqual(len(vm.cited_keys()), 2)
        self.assertEqual(vm.style, numbered)
        self.wait(lambda: vm.pages)
        vm.set_style("apa")  # before anything was typed
        self.rest(1500)
        self.assertIn("(Smit, 2014, p. 4)", self.saved())

    def test_note(self):
        """A note of the project goes in the text with its citation."""
        vm, projects = self.page.vm, self.w.projects
        number = projects.create("Chapter 1")
        projects.add_note("paper", "They ate 64 %.", PAPERS[0], 7, number)
        vm.create("With a note", "free", number)
        self.wait(lambda: vm.pages)
        self.rest(500)
        self.click(330)  # in the reference list, where nothing may go
        answers = []
        self.page.editor.cite("x", "y", answers.append)
        self.wait(lambda: answers)
        self.assertEqual(answers, [False])
        self.click(235)
        self.page.panel.tabs.choose("notes")
        (text, page, source), *_ = vm.notes()
        self.page._use_note(text, page, source)
        self.wait(lambda: vm.cited_keys())
        self.rest(800)
        text = self.saved()
        self.assertIn("They ate 64 %.", text)
        self.assertIn(", p. 7)", text)
        self.w.set_look("dark")
        self.shot("53-dark-write")
        self.w.set_look("light")

    def test_other_document(self):
        """A document from Word gets a list with its first citation."""
        vm = self.page.vm
        files = manuscript._opened(manuscript.new("From Word", "free"))
        text = files["word/document.xml"].decode("utf-8")
        start, end = text.index("<w:sdt>"), text.index("</w:sdt>") + 8
        text = text[:start] + "<w:p/>" * 12 + text[end:]
        files["word/document.xml"] = text.encode("utf-8")
        path = Path(self.dir.name) / "word.docx"
        path.write_bytes(manuscript._packed(files))
        yes = QMessageBox.StandardButton.Yes
        self.addCleanup(setattr, QMessageBox, "question", QMessageBox.question)
        QMessageBox.question = lambda *a: yes
        self.page.open(path)
        self.wait(lambda: vm.pages)
        self.rest(500)
        self.click(235)
        self.page.cite([paper_key(PAPERS[0])], "", False)
        self.wait(lambda: manuscript.LIST in text_of(vm.data))
        self.wait(lambda: vm.pages and not vm.fill_list)
        self.rest(1500)
        text = self.saved()
        self.assertIn(manuscript.MARK, text)
        listed = text[text.index(manuscript.LIST) :]
        self.assertIn("Browse of black rhinos", listed)

    def test_last_letters(self):
        """What was typed just before closing is saved."""
        vm = self.page.vm
        self.start("free")
        path = vm.path
        web = self.click(235)
        QTest.keyClicks(web, "Last letters")
        self.page.close_document()
        self.assertIn("Last letters", text_of(path.read_bytes()))

    def test_changed_outside(self):
        """A change by another program is not overwritten."""
        vm = self.page.vm
        self.start("free")
        first = vm.path
        self.saved()
        self.problems.clear()
        first.write_bytes(manuscript.new("From another program", "free"))
        web = self.click(235)
        QTest.keyClicks(web, "Mine ")
        self.rest(600)
        text = self.saved()
        self.assertNotEqual(vm.path, first)
        self.assertIn("Mine", text)
        self.assertIn("From another program", text_of(first.read_bytes()))
        self.assertEqual(len(self.problems), 1)
        self.problems.clear()

    def test_crash(self):
        """After a crash of the engine the last save is shown again."""
        vm = self.page.vm
        self.start("free")
        web = self.click(235)
        QTest.keyClicks(web, "Kept ")
        self.rest(600)
        self.saved()
        vm.pages = 0
        self.page.editor.release()
        self.page._crashed()
        self.wait(lambda: vm.pages)
        self.assertIn("Kept", text_of(vm.data))

    def test_screen(self):
        """The editor can leave the window and come back with its text."""
        vm = self.page.vm
        self.start("free")
        web = self.click(235)
        QTest.keyClicks(web, "Moved ")
        self.rest(600)
        screens = self.page.screens
        screens._go(self.qt.primaryScreen())
        self.rest(500)
        self.assertTrue(screens.is_out)
        self.assertIsNot(self.page.editor.window(), self.w)
        screens.come_back()
        self.rest(500)
        self.assertIs(self.page.editor.window(), self.w)
        self.assertIn("Moved", self.saved())

    @unittest.skipUnless(office(), "LibreOffice is not installed")
    def test_copy(self):
        """LibreOffice can read the document and write a copy."""
        self.start("chapter")
        path = Path(self.dir.name) / "copy.odt"
        self.page.vm.export(path)
        self.wait(path.is_file, 120)
        self.rest(300)
        with zipfile.ZipFile(path) as z:
            text = z.read("content.xml").decode("utf-8")
        self.assertIn("Browse on the reserve", text)
        self.assertIn("Study area", text)


if __name__ == "__main__":
    unittest.main()
