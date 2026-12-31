"""Tests of writing: the documents, the citations in them and the page."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from PyQt6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

from copris.model import (
    criteria,
    documents,
    latin,
    light,
    manuscript,
    similarity,
)
from copris.model.net import NetError
from copris.model.review import paper_key
from copris.model.sources import Sources
from copris.model.store import Store
from copris.model.words import say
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


class Credits(unittest.TestCase):
    """The work of others is named."""

    def test_licences(self):
        """Everything that the editor is made of has its licence with it."""
        root = Path(manuscript.__file__).resolve().parent.parent
        home = root / "resources" / "editor"
        listed = (home / "LICENSES.txt").read_text("utf-8")
        editor = root.parent / "editor" / "package.json"
        if editor.is_file():
            for name in json.loads(editor.read_text("utf-8"))["dependencies"]:
                if name not in ("yjs", "y-protocols"):  # not inside
                    self.assertIn(f"\n{name} ", listed)
        self.assertIn("CHANGED for Copris", (home / "NOTICE.txt").read_text())
        fonts = (home / "FONTS.txt").read_text("utf-8").lower()
        for file in (home / "files").glob("*.woff2"):
            name = file.name.split("-latin")[0].split("-greek")[0]
            name = name.split("-math")[0].split("-symbols")[0]
            self.assertIn(name.replace("-", " ").split()[0], fonts)


SOURCE = (
    "Black rhinos took most of their bites from five woody species during "
    "the dry season, and they avoided trees that were taller than two "
    "metres. The vegeta-\ntion was dominated by mopane on shallow soils."
)


class Finished(unittest.TestCase):
    """The copy in which everything can be changed."""

    def test_saved_by_word(self):
        """Word writes a citation as separate signs, and other fields stay."""

        def run(inside):
            """Return a run.

            Arguments:
            inside -- what is in it
            """
            return f"<w:r>{inside}</w:r>"

        def sign(kind):
            """Return a run with a sign of a field.

            Arguments:
            kind -- begin, separate or end
            """
            return run(f'<w:fldChar w:fldCharType="{kind}"/>')

        def field(code, shown):
            """Return a field the way Word writes it.

            Arguments:
            code, shown -- its code and its text
            """
            return (
                sign("begin")
                + run(f"<w:instrText>{code}</w:instrText>")
                + sign("separate")
                + run(f"<w:t>{shown}</w:t>")
                + sign("end")
            )

        data = manuscript.new("T")
        files = manuscript._opened(data)
        body = files["word/document.xml"].decode()
        body = body.replace(
            "<w:body>",
            "<w:body><w:p>"
            + field(" PAGE ", "7")
            + field(f" {manuscript.MARK} {{}} ", "(Smit 2014)")
            + field(" DATE ", "today")
            + "</w:p>",
            1,
        )
        files["word/document.xml"] = body.encode()
        out = manuscript.finished(manuscript._packed(files))
        text = manuscript._opened(out)["word/document.xml"].decode()
        self.assertNotIn(manuscript.MARK, text)
        self.assertEqual(text.count("w:fldCharType"), 6)
        self.assertIn("7(Smit 2014)today", manuscript.text_of(out))


class Similar(unittest.TestCase):
    """Text that is the same as in a source."""

    def look(self, text, source=SOURCE):
        """Return the passages of a text.

        Arguments:
        text -- the document
        source -- the text to compare with
        """
        return similarity.compare(text, [similarity.Source("A", source)])

    def test_states(self):
        """A copy is found, and quoting and citing are seen."""
        same = "took most of their bites from five woody species"
        for text, state in (
            (f"The animals {same}.", similarity.BARE),
            (f"The animals {same} (Smit 2014).", similarity.NO_MARKS),
            (f"Smit (2014) found that they {same}.", similarity.NO_MARKS),
            (f"The animals \u201c{same}\u201d.", similarity.NO_SOURCE),
            (f'They "{same}" [12].', similarity.FINE),
        ):
            (one,) = self.look(text)
            self.assertEqual(one.state, state, text)
            self.assertEqual(one.text, same)
            self.assertEqual(one.sources[0][1], same)

    def test_changed_words(self):
        """One or two other words do not hide a copy, own words do."""
        (one,) = self.look(
            "Rhinos took most of their bites from six woody species during "
            "the dry season, and they avoided trees."
        )
        self.assertIn("from six woody", one.text)
        self.assertIn("from five woody", one.sources[0][1])
        self.assertEqual(
            self.look(
                "In dry months five kinds of woody plants made up the bulk "
                "of the diet, and tall trees were hardly eaten."
            ),
            [],
        )

    def test_two_places(self):
        """Parts from two places of one source are shown apart."""
        text = (
            "Rhinos avoided trees that were taller than two metres. Took "
            "most of their bites from five woody species."
        )
        first, second = self.look(text)
        self.assertTrue(first.sources[0][1].startswith("avoided trees"))
        self.assertTrue(second.sources[0][1].startswith("took most"))

    def test_broken_word(self):
        """A word that a PDF breaks at the end of a line is still the same."""
        (one,) = self.look(
            "The vegetation was dominated by mopane on shallow soils."
        )
        self.assertEqual(one.same, 9)

    def test_two_sources(self):
        """A passage in two sources is given once."""
        text = "They avoided trees that were taller than two metres."
        both = [similarity.Source(n, SOURCE) for n in "AB"]
        (one,) = similarity.compare(text, both)
        self.assertEqual([s.title for s, _ in one.sources], ["A", "B"])
        self.assertEqual(similarity.share(text, [one]), (9, 9))

    def test_phrases(self):
        """Phrases for a search online leave out what is found or quoted."""
        own = "Our own sentence number {} has many quite ordinary words in it."
        text = " ".join(own.format(i) for i in range(10))
        text += ' He said "this is a rather long sentence that somebody else wrote down".'
        found, whole = similarity.phrases(text, [], 5, 9)
        self.assertEqual((len(found), whole), (5, 10))
        start, end, phrase = found[0]
        self.assertEqual(text[start:end], phrase)
        self.assertEqual(len(phrase.split()), 9)
        known = [similarity.Passage(0, len(text), text, 9, similarity.BARE)]
        self.assertEqual(similarity.phrases(text, known, 5, 9), ([], 0))


class Names(unittest.TestCase):
    """Scientific names are told apart from other words."""

    def test_find(self):
        """Known names are certain, others are asked, English is neither."""
        text = (
            "Black rhinos (Diceros bicornis minor) eat Grewia spp. and "
            "Colophospermum mopane. D. bicornis avoids Acacia trees. The "
            "Acacia species and Panthera leo were seen in Kruger area. "
            "Imaginaria fictitia is not on the list. This basis was good."
        )
        sure, ask = latin.find(text)
        for name in (
            "Diceros bicornis",
            "Diceros bicornis minor",
            "D. bicornis",
            "Grewia spp.",
            "Colophospermum mopane",
            "Panthera leo",
        ):
            self.assertIn(name, sure)
        self.assertEqual(ask, ["Imaginaria fictitia"])
        self.assertEqual(len(sure), 6, sure)
        sure, ask = latin.find(text, {"Imaginaria fictitia": True})
        self.assertIn("Imaginaria fictitia", sure)
        self.assertEqual(ask, [])


class Light(unittest.TestCase):
    """The light editor keeps what it can't show."""

    def test_nothing_lost(self):
        """Tables, comments and colours survive a change beside them."""
        files = manuscript._opened(manuscript.new("A", "free"))
        text = files["word/document.xml"].decode("utf-8")
        extra = (
            '<w:p><w:r><w:rPr><w:color w:val="FF0000"/></w:rPr><w:t>Red'
            '</w:t></w:r><w:r><w:commentReference w:id="1"/></w:r></w:p>'
            "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cell</w:t></w:r></w:p>"
            "</w:tc></w:tr></w:tbl><w:sdt>"
        )
        text = text.replace("<w:sdt>", extra, 1)
        files["word/document.xml"] = text.encode("utf-8")
        document = light.LightDocument(manuscript._packed(files))
        for block in document.blocks:
            if block.style != light.KEPT:
                block.pieces.append(light.Piece(" more", bold=True))
        made = text_of(document.write(document.blocks))
        for part in ("FF0000", "commentReference", "Cell", manuscript.LIST):
            self.assertIn(part, made)
        self.assertGreater(made.count(" more"), 3)


class Criteria(unittest.TestCase):
    """What a journal or university asks."""

    def test_built_in(self):
        """Every set of rules has a source, a day and a number."""
        rules = criteria.built_in()
        names = [r["id"] for r in rules]
        self.assertEqual(len(names), len(set(names)))
        for r in rules:
            self.assertTrue(r["source"].startswith("https://"), r["id"])
            self.assertRegex(r["checked"], r"^\d{4}-\d\d-\d\d$")
            self.assertTrue(r["name"] and r["kind"])

    def test_check(self):
        """A document is measured, given the layout, and passes then."""
        data = manuscript.new("Browse", "article")
        rules = {
            "abstract_max": 200,
            "words_min": 10,
            "spacing": [2],
            "fonts": ["Times New Roman"],
            "sizes": [12],
            "margin_min": 3,
            "line_numbers": True,
            "headings": ["Introduction", "Study area"],
            "notes": ["Look at the tables."],
        }
        facts = criteria.measure(data)
        self.assertEqual((facts.font, facts.size), ("Arial", 11))
        self.assertEqual((facts.spacing, facts.margin), (1.5, 2.5))
        states = [s for s, _ in criteria.check(rules, facts)]
        self.assertEqual(states.count("met"), 1)
        self.assertEqual(states[-1], "self")
        made = criteria.lay_out(data, rules)
        manuscript.check(made)
        facts = criteria.measure(made)
        self.assertEqual((facts.font, facts.size), ("Times New Roman", 12))
        self.assertEqual((facts.spacing, facts.margin), (2, 3))
        self.assertTrue(facts.line_numbers)
        self.assertIn(manuscript.LIST, text_of(made))

    def test_word_names(self):
        """Names that Word may ignore stay explained in the file."""
        names = (
            'xmlns:mc="urn:mc" xmlns:w14="urn:w14" xmlns:w15="urn:w15" '
            'mc:Ignorable="w14 w15" xmlns:w='
        )
        files = manuscript._opened(manuscript.new("A", "free"))
        for name in ("word/document.xml", "word/styles.xml"):
            text = files[name].decode("utf-8").replace("xmlns:w=", names, 1)
            files[name] = text.encode("utf-8")
        rules = {"spacing": [2], "line_numbers": True}
        made = criteria.lay_out(manuscript._packed(files), rules)
        for name in ("word/document.xml", "word/styles.xml"):
            text = manuscript._opened(made)[name].decode("utf-8")
            for short in ("mc", "w14", "w15", "w"):
                self.assertEqual(text.count(f"xmlns:{short}="), 1, short)

    def test_share(self):
        """Rules survive being shared, and other files are refused."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rules.json"
            path.write_text(json.dumps(criteria.built_in()[0]), "utf-8")
            got = criteria.read(path)
            self.assertEqual(got["abstract_max"], 200)
            self.assertEqual(got["group"], "own")
            path.write_text("[1, 2]", "utf-8")
            with self.assertRaises(ValueError):
                criteria.read(path)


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
        # The full editor, whatever this computer has free
        patch = mock.patch.object(light, "free_memory", lambda: None)
        patch.start()
        self.addCleanup(patch.stop)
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

    def _ask(self, script):
        """Return what a script in the editor gives.

        Arguments:
        script -- the JavaScript
        """
        got = []
        self.page.editor.web.page().runJavaScript(script, got.append)
        self.wait(lambda: got)
        return got[0]

    def test_long_citation(self):
        """A long citation breaks over lines, and is still one thing."""
        for i, first in enumerate(("Lagendijk", "Hellgren", "Bardgett"), 3):
            authors = [f"A. {first}", "Willem de Boer", "Sip van Wieren"]
            one = paper(i, f"Paper {i}", authors, 2000 + i)
            self.app.store.keep(one)
        keys = [f"10.1/{i}" for i in (1, 3, 4, 5)]
        vm = self.page.vm
        vm.create("A new text", "free")
        self.wait(lambda: vm.pages)
        self.rest(1200)
        self.assertFalse(vm.dirty)  # the cursor moved, nothing changed
        self.page.cite(keys, "", False)  # nobody clicked anywhere yet
        self.wait(lambda: vm.cited_keys() == keys)
        self.rest(1500)
        web = self.page.editor.web.focusProxy()
        QTest.keyClicks(web, " and so on.")
        self.rest(800)
        self.shot("57-long-citation")
        lines = [n for n in manuscript.text_of(self.data()).split("\n") if n]
        self.assertEqual(lines[0], "A new text")
        self.assertIn("van Wieren", lines[1])
        self.assertTrue(lines[1].endswith(" and so on."), lines[1])
        wide = self._ask(
            "[...document.querySelectorAll('.layout-line')].filter(l =>"
            " [...l.children].some(c => c.getBoundingClientRect().right >"
            " l.getBoundingClientRect().right + 2)).length"
        )
        self.assertEqual(wide, 0)
        out = Path(self.dir.name) / "long.pdf"
        self.page.write_pdf(out)
        self.wait(out.is_file)
        self.rest(500)
        printed = " ".join(documents.read_text(out).split())
        self.assertIn("2014) and so on.", printed)
        # One Backspace takes the citation away, and undo brings it back.
        for _ in " and so on.":
            QTest.keyClick(web, Qt.Key.Key_Backspace)
        self.rest(300)
        QTest.keyClick(web, Qt.Key.Key_Backspace)
        self.rest(900)
        self.data()
        self.assertEqual(vm.cited_keys(), [])
        # Its source leaves the reference list too.
        self.assertNotIn("Koedoe", text_of(self.data()))
        QTest.keyClick(web, "z", Qt.KeyboardModifier.ControlModifier)
        self.rest(900)
        self.assertIn("Koedoe", text_of(self.data()))
        self.assertEqual(vm.cited_keys(), keys)

    def data(self):
        """Wait until everything is saved, and return the document."""
        self.saved()
        return self.page.vm.path.read_bytes()

    def test_cursor(self):
        """No citation comes in the title, and the cursor stays in sight."""
        self.start()
        self.click(105)
        self.page.cite([paper_key(PAPERS[0])], "", False)
        self.wait(lambda: self.w.said.text() == say("write.in_title"))
        self.assertEqual(self.page.vm.cited_keys(), [])
        self.page.panel.sources.find.setFocus()
        self.rest(500)
        look = (
            "getComputedStyle(document.querySelector('[data-testid=caret]'))"
        )
        self.assertGreater(float(self._ask(f"{look}.opacity")), 0.5)
        self.assertEqual(self._ask(f"{look}.width"), "3px")

    def test_finished_copy(self):
        """A finished copy holds the same text, without links to sources."""
        vm = self.page.vm
        self.start()
        self.click(330)
        self.page.cite([paper_key(p) for p in PAPERS], "", False)
        self.wait(lambda: len(vm.cited_keys()) == 2)
        self.rest(1200)
        own = self.data()
        path = vm.finish()
        copy = path.read_bytes()
        self.assertNotEqual(path, vm.path)
        self.assertEqual(manuscript.codes_of(copy), [])
        self.assertEqual(len(manuscript.codes_of(own)), 1)
        text = manuscript.text_of(copy)
        self.assertIn("(Smit, 2014; Adams, Brown and Clark, 2020)", text)
        self.assertIn("Koedoe", text)  # the list is ordinary text now
        self.assertNotIn("w:sdt", text_of(copy))
        self.assertEqual(vm.path.read_bytes(), own)

    def test_similar(self):
        """Copied text is shown with its source, also what the AI wrote."""
        store, key = self.app.store, paper_key(PAPERS[0])
        store.set_pdf(PAPERS[0], "x.pdf", SOURCE)
        said = (
            "This paper says that rhinos like short trees more than tall ones."
        )
        store.save_talk(key, [{"question": "What?", "said": said}])
        panel = self.page.panel
        self.start()
        self.page.show()
        text = (
            f"They avoided trees that were taller than two metres.\n{said}\n"
        )
        text += (
            "And one more sentence of my own that nobody ever wrote before me."
        )
        with mock.patch.object(manuscript, "text_of", lambda _: text):
            panel.tabs.choose("similar")
            panel.similar.go.click()
            vm = panel.similar.vm
            self.wait(lambda: vm.when and not vm.is_busy)
        self.assertEqual(len(vm.passages), 2)
        kinds = [p.sources[0][0].kind for p in vm.passages]
        self.assertEqual(kinds, ["paper", "ai"])
        self.shot("55-similar")
        # Online, one phrase is left. The service knows it.
        asked = []

        def answer(url, _email=""):
            """Stand in for OpenAlex.

            Arguments:
            url -- the question
            """
            asked.append(url)
            one = {"display_name": "Found", "doi": "https://doi.org/10.1/z"}
            return {"results": [one]}

        self.app._make = lambda: Sources(fetch=answer)
        buttons = QMessageBox.StandardButton
        with mock.patch.object(QMessageBox, "question", lambda *_: buttons.No):
            panel.similar.online.click()
        self.assertEqual(asked, [])
        with mock.patch.object(
            QMessageBox, "question", lambda *_: buttons.Yes
        ):
            panel.similar.online.click()
        self.wait(lambda: vm.online)
        self.assertEqual(len(asked), 1)
        self.assertEqual(len(vm.passages), 3)
        self.shot("56-similar-online")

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

    def test_toolbar(self):
        """Undo, Redo, Find and Close work on a document."""
        self.start("free")
        web = self.click(235)
        do = self.w.commands.do
        QTest.keyClicks(web, "Kudu eat leaves")

        def has(words):
            self.page.vm.save()
            self.rest(400)
            path = self.page.vm.path
            return words in text_of(path.read_bytes())

        self.wait(lambda: has("Kudu eat leaves"))
        do("undo")
        self.wait(lambda: not has("Kudu eat leaves"), 20)
        do("redo")
        self.wait(lambda: has("Kudu eat leaves"), 20)
        do("find")
        self.assertIs(self.w.focusWidget(), self.page.find)
        found = []
        self.page.editor.web.page().findTextFinished.connect(
            lambda got: found.append(got.numberOfMatches())
        )
        QTest.keyClicks(self.page.find, "leaves")
        QTest.keyClick(self.page.find, Qt.Key.Key_Return)
        self.rest(500)
        self.assertTrue(found and found[-1])
        self.shot("b-document")
        do("close")
        self.assertFalse(self.page.vm.is_open)
        do("back")
        self.wait(lambda: self.page.vm.is_open)
        self.rest(1500)

    def test_names_and_rules(self):
        """Names become italic by themselves, and the layout can be set."""
        vm, panel = self.page.vm, self.page.panel
        vm.set_latin(True)
        self.start("free")
        web = self.click(235)
        QTest.keyClicks(web, "We saw Diceros bicornis and Newia fictitia. ")
        self.rest(600)
        self.saved()
        self.wait(lambda: vm.sure)
        self.rest(800)
        text = self.saved()
        self.assertRegex(
            text, r"<w:i/>.{0,60}<w:t[^>]*>Diceros bicornis</w:t>"
        )
        self.assertNotRegex(text, r"<w:i/>.{0,60}<w:t[^>]*>Newia")
        panel.tabs.choose("names")
        self.assertEqual(vm.asked, ["Newia fictitia"])
        self.shot("54-names")
        vm.decide("Newia fictitia", True)
        self.rest(800)
        self.assertRegex(
            self.saved(), r"<w:i/>.{0,60}<w:t[^>]*>Newia fictitia</w:t>"
        )
        vm.set_rules("koedoe")
        panel.tabs.choose("rules")
        self.shot("55-rules")
        self.assertIn("not", [s for s, _ in vm.results()])
        self.page._lay_out()
        self.wait(lambda: vm.pages)
        self.rest(1200)
        self.assertTrue(criteria.measure(vm.data).line_numbers)
        self.assertIn("Diceros bicornis", self.saved())

    def test_light(self):
        """The light editor writes and cites, and loses nothing."""
        vm = self.page.vm
        with mock.patch.object(light, "free_memory", lambda: 300):
            vm.create("In the light editor", "article")
        self.assertEqual(len(self.problems), 1)  # it says why
        self.problems.clear()
        editor = self.page.editor
        self.assertIs(editor, self.page.light)
        self.wait(lambda: editor.is_ready)
        box = editor.box
        find = box.document().find("Introduction")
        find.movePosition(find.MoveOperation.NextBlock)
        box.setTextCursor(find)
        QTest.keyClicks(box, "Rhinos browse")
        self.page.cite([paper_key(PAPERS[0])], "4", False)
        QTest.keyClicks(box, " in winter.")
        self.wait(lambda: vm.dirty)
        text = self.saved()
        self.assertIn(manuscript.MARK, text)
        self.assertNotIn("<w:b />", text)
        self.assertIn("Browse of black rhinos", text)
        self.assertRegex(text, r"Rhinos browse <.*Smit, 2014.*> in winter\.")
        self.assertIn("Browse of black", box.toPlainText())
        self.shot("56-light")
        # The list is a closed part: typing in it changes nothing.
        box.moveCursor(find.MoveOperation.End)
        QTest.keyClicks(box, "lost")
        self.assertNotIn("lost", box.toPlainText())
        vm.set_style("ieee")
        self.rest(600)
        self.assertIn("[1, p. 4]", self.saved())
        after = box.document().find(" in winter")
        after.setPosition(after.selectionStart())
        box.setTextCursor(after)
        QTest.keyClick(box, Qt.Key.Key_Backspace)
        self.rest(600)
        self.assertNotIn(manuscript.MARK, self.saved())
        self.page._change_editor()
        self.assertIs(self.page.editor, self.page.full)
        self.wait(lambda: self.page.editor.is_ready and vm.pages)
        self.assertIn("in winter", self.saved())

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
