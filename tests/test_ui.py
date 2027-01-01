"""Use the real windows from start to end, with stand-ins for the internet.

Set COPRIS_SHOTS to a folder to get a picture of every page.
"""

import json
import os
import re
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    # Without this the invisible screen has no letters at all.
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
# Chromium refuses to run as root without this
if sys.platform != "win32" and os.geteuid() == 0:
    os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"

from PyQt6.QtCore import QEventLoop, QPoint, QPointF, Qt, QTimer
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

from copris.model import (
    assistant,
    cited,
    documents,
    guided,
    layout,
    ollama,
    references,
    update,
)
from copris.model.guided import KEEP
from copris.model.net import NetError
from copris.model.review import paper_key
from copris.model.sources import Sources
from copris.model.store import Store
from copris.model.words import raw, say
from copris.view import printing, theme
from copris.view.check_view import CheckView
from copris.view.main_window import MainWindow
from copris.view.pages.attempt import Attempt
from copris.view.pages.filing_form import FilingForm
from copris.view.pages.lesson import Question
from copris.view.pages.project_notes import NotesView
from copris.view.pages.record_form import PlaceForm, RecordForm
from copris.view.pages.section_form import SectionForm
from copris.view.pages.source_form import SourceForm
from copris.view.pages.steps_chart import ChartForm
from copris.view.pages.string_form import StringForm
from copris.view.paper_card import PaperCard, PaperStrip
from copris.view.widgets import Answer, Card, Fold
from copris.viewmodel import paper_vm
from copris.viewmodel.app_vm import AppViewModel
from copris.viewmodel.attempt_vm import BACK, GOOD
from copris.viewmodel.guided_vm import GuidedViewModel
from copris.viewmodel.summary_vm import SummaryViewModel

CTRL = Qt.KeyboardModifier.ControlModifier
SHOTS = os.environ.get("COPRIS_SHOTS", "")
PAGES = [
    """<h2>Diet selection of black rhinos in a semi-arid reserve</h2>
<p>A. Example, B. Sample and C. Test</p><h3>Abstract</h3>
<p>Black rhinos (Diceros bicornis) are browsers, and their food limits how
many a reserve can carry. We aimed to determine which woody plants black
rhinos select in the dry season. We recorded browsing on 1 204 plants along 36
transects. Black rhinos took 64 % of their bites from five species, and they
avoided tall trees.</p><h3>Methods</h3>
<p>We measured browse availability in 36 transects of 200 m in three habitats
between May and September. We analysed the counts with a generalised linear
mixed model with transect as a random effect. Selection was estimated with
Jacobs' index for every species with more than 20 records.</p>""",
    """<h3>Results</h3>
<p>Black rhinos took 64 % of their bites from five woody species. Browsing was
higher in riverine thicket than in open savanna (F(2, 33) = 6.41, p = 0.004).
There was no effect of distance to water on browsing.</p>
<h3>Discussion</h3>
<p>Our results suggest that riverine thicket is the most important dry-season
habitat for black rhinos in this reserve. The study covered only one dry
season, so the pattern may differ in wetter years. We recommend that managers
monitor browse in riverine thicket before more rhinos are brought in.</p>
<h3>References</h3><p>Nobody (2001) Nothing.</p>""",
]
TITLES = [
    (
        "Diet selection of black rhinos in a semi-arid reserve",
        ["Anna Example", "Ben Sample", "Carol Test"],
    ),
    (
        "Black rhinoceros habitat use and browse availability",
        ["Dan Dummy", "Eve Invented"],
    ),
    ("Home ranges of Diceros bicornis in a fenced park", ["Frank Fictional"]),
    (
        "Population performance of black rhino after translocation",
        ["Grace Pretend", "Hugo Madeup", "Ivy Unreal", "Jack Nobody"],
    ),
    (
        "Elephant impact on woody plants eaten by other browsers",
        ["Kate Imaginary"],
    ),
    ("White rhinos and grazing lawns", ["Leo Standin"]),
]


def make_pdf(path):
    """Write a small paper as a PDF.

    Arguments:
    path -- where to save it
    """
    whole = f"<div>{PAGES[0]}</div><h1 style='page-break-before:always'></h1>"
    printing.write_pdf(path, whole + PAGES[1], "A paper that does not exist")


class Handler(BaseHTTPRequestHandler):
    """The website with the PDF, and the language model."""

    pdf = b""
    ollama = False  # True to act as Ollama too
    asked = []  # what the model was asked
    bad = []  # visits to the bad website; there must be none

    def log_message(self, *_):
        """Stay quiet."""

    def _give(self, data, code=200):
        """Send an answer."""
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        """Give the PDF, or a page that leads to a bad website."""
        port = self.server.server_port
        if self.path == "/good.pdf":
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Length", str(len(self.pdf)))
            self.end_headers()
            self.wfile.write(self.pdf)
        elif self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{port}/bad")
            self.end_headers()
        elif self.path == "/script":
            page = f"<script>location='http://localhost:{port}/bad'</script>"
            self._give(page.encode())
        elif self.path == "/api/tags" and Handler.ollama:
            self._give(b'{"models": [{"name": "qwen3:4b"}]}')
        else:
            if self.path == "/bad":
                Handler.bad.append(self.headers["Host"])
            self._give(b"<html>Sign in</html>")

    def do_POST(self):
        """Answer like Ollama. An older model refuses the setting "think"."""
        size = int(self.headers["Content-Length"])
        body = json.loads(self.rfile.read(size))
        if "think" in body:
            self._give(b"{}", 400)
            return
        if not body.get("messages"):  # only to load the model
            self._give(b"{}")
            return
        Handler.asked.append(body["messages"][-1]["content"])
        Handler.free = body["options"]["temperature"]
        text = body["messages"][-1]["content"].split("\n\n")[1]
        content = text.split(". ")[-1]
        lines = [{"message": {"content": w + " "}} for w in content.split()]
        lines.append({"message": {"content": ""}, "done": True})
        self._give("\n".join(map(json.dumps, lines)).encode())


# A stand-in for the engine with the language model. It is a real program, so
# the app has to start, ask and stop it. It gives one true point and one lie.
ENGINE = """#!{python}
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
port = int(sys.argv[sys.argv.index("--port") + 1])
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def give(self, d):
        d = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)
    def do_GET(self): self.give({{"status": "ok"}})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers["Authorization"] == "Bearer " + os.environ["LLAMA_API_KEY"]
        task = body["messages"][-1]["content"]
        if "highlighted" in task:
            a = "It compares how much of a plant is eaten with how much of it there is."
        else:
            text = task.split("\\n\\n")[1]
            a = "<think>Hm.</think>" + text.split(". ")[-1] + " Lions killed 87 rhinos."
        self.send_response(200)
        self.end_headers()
        for word in a.split(" "):
            part = {{"choices": [{{"delta": {{"content": word + " "}}}}]}}
            self.wfile.write(b"data: " + json.dumps(part).encode() + b"\\n\\n")
        self.wfile.write(b"data: [DONE]\\n\\n")
HTTPServer(("127.0.0.1", port), H).serve_forever()
"""


def make_fetch(home, zenodo):
    """Return a stand-in for the online databases.

    Arguments:
    home -- the address of the test server
    zenodo -- True if Zenodo answers
    """

    def work(i):
        """Return one OpenAlex record."""
        title, names = TITLES[i]
        free = i in (0, 1, 3)
        pdf = (
            f"{home}/good.pdf" if i == 0 else f"{home}/login" if free else None
        )
        words = (
            f"{title}. We studied this in detail over several seasons. "
            + "The animals were followed on foot and all plants were counted "
            "so that what was eaten could be compared with what was there. "
            * 5
        ).split()
        return {
            "id": f"https://openalex.org/W{i + 1}",
            "doi": f"https://doi.org/10.1234/t{i}",
            "display_name": title,
            "type": "article",
            "is_retracted": i == 3,
            "publication_year": 2024 - i,
            "fwci": 1.1,
            "cited_by_count": 7 * i,
            "authorships": [{"author": {"display_name": n}} for n in names],
            "primary_location": {
                "source": {
                    "display_name": "Test Journal of Wildlife",
                    "type": "journal",
                    "is_core": True,
                }
            },
            "open_access": {"is_oa": free},
            "best_oa_location": {"pdf_url": pdf} if free else None,
            "locations": [{"is_oa": free, "pdf_url": pdf}],
            "referenced_works": [],
            "abstract_inverted_index": {
                f"{w}": [n for n, x in enumerate(words) if x == w]
                for w in words
            },
        }

    def fetch(url, email=""):
        """Answer like the database that is asked."""
        if "zenodo" in url:
            if zenodo:
                return {"hits": {"total": 0, "hits": []}}
            raise NetError("down")
        if "query.bibliographic" in url:
            return {"message": {"items": []}}
        if "crossref" in url:
            i = int(url.rsplit("t", 1)[1][0])
            title, names = TITLES[i]
            m = {
                "title": [title],
                "DOI": f"10.1234/t{i}",
                "publisher": "Test",
                "type": "journal-article",
                "container-title": ["Test Journal of Wildlife"],
                "author": [
                    {"given": n.split()[0], "family": n.split()[1]}
                    for n in names
                ],
                "issued": {"date-parts": [[2024 - i]]},
                "reference": [],
            }
            if i == 3:
                m["updated-by"] = [
                    {
                        "type": "retraction",
                        "DOI": "10.1234/r",
                        "source": "publisher",
                        "updated": {
                            "timestamp": 1,
                            "date-parts": [[2023, 1, 1]],
                        },
                    }
                ]
            return {"message": m}
        if "/doi:" in url:
            return work(int(url.rsplit("t", 1)[1][0]))
        return {
            "meta": {"count": len(TITLES)},
            "results": [work(i) for i in range(len(TITLES))],
        }

    return fetch


class Windows(unittest.TestCase):
    """The way a person walks through the app."""

    @classmethod
    def setUpClass(cls):
        """Start the app and the test server."""
        share = Qt.ApplicationAttribute.AA_ShareOpenGLContexts
        QApplication.setAttribute(share)
        cls.qt = QApplication.instance() or QApplication(sys.argv[:1])
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.home = f"http://127.0.0.1:{cls.server.server_port}"
        cls.dir = tempfile.TemporaryDirectory()
        make_pdf(Path(cls.dir.name) / "x.pdf")
        Handler.pdf = (Path(cls.dir.name) / "x.pdf").read_bytes()
        tools = Path(cls.dir.name) / "bin"
        tools.mkdir()
        engine = tools / assistant.ENGINE
        engine.write_text(ENGINE.format(python=sys.executable))
        engine.chmod(0o755)
        if sys.platform == "win32":
            # Windows does not read the first line of a script.
            starter = engine.with_suffix(".cmd")
            starter.write_text(f'@"{sys.executable}" "{engine}" %*\n')
        os.environ["PATH"] = f"{tools}{os.pathsep}{os.environ['PATH']}"
        ollama.HOME = cls.home  # not a real one on this computer
        cls.problems = []
        QMessageBox.warning = lambda *a: cls.problems.append(a[-1])
        QMessageBox.information = lambda *a: cls.problems.append(a[-1])
        sys.excepthook = lambda t, v, tb: cls.problems.append(repr(v))

    @classmethod
    def tearDownClass(cls):
        """Stop the test server."""
        cls.server.shutdown()
        cls.server.server_close()
        cls.dir.cleanup()

    def setUp(self):
        """Open a fresh window."""
        self.problems.clear()
        self.zenodo = False
        store = Store(tempfile.mkdtemp(dir=self.dir.name))
        store.save_settings(
            folder=tempfile.mkdtemp(dir=self.dir.name), trusted="127.0.0.1"
        )
        with_model = "set_up" not in self.id()
        if with_model:
            (store.data / "models").mkdir()
            # A small file that counts as complete: the real one is 3 GB.
            (store.data / "models" / assistant.NAME).write_bytes(b"model")
            size = {assistant.NAME: (5, "Gemma 4 E2B")}
            patch = mock.patch.dict(assistant.KNOWN, size)
            patch.start()
            self.addCleanup(patch.stop)
        self.app = AppViewModel(
            store, lambda: Sources(fetch=make_fetch(self.home, self.zenodo))
        )
        theme.apply(self.qt, "light")
        self.w = MainWindow(self.app)
        self.w.resize(1180, 800)
        self.w.show()
        self.settle()

    def tearDown(self):
        """Close the window. Nothing may have gone wrong on the way."""
        self.w.close()
        self.settle()
        self.assertEqual(self.problems, [])

    def settle(self, ms=60):
        """Let the app work for a moment."""
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def wait(self, ready):
        """Wait until something is true, at most ten seconds."""
        for _ in range(200):
            if ready():
                self.settle()
                return
            self.settle(50)
        self.fail("waited too long")

    def shot(self, name):
        """Save a picture of the window."""
        self.settle(120)
        if SHOTS:
            self.w.grab().save(f"{SHOTS}/{name}.png")

    def search(self):
        """Search for black rhinos and return the cards."""
        find = self.w.pages["find"]
        self.w.go("find")
        find.topic.setText("Black Rhino ecology")
        find.search()
        self.wait(lambda: "search" not in self.app.jobs.running)
        return find.findChildren(PaperCard)

    def test_find_download_read(self):
        """Search, download, read, summarise and explain."""
        for name in ("home", "find", "library", "learn", "settings"):
            self.w.go(name)
            self.shot(f"01-{name}")
        cards = self.search()
        self.shot("02-results")
        self.assertEqual(len(cards), len(TITLES))
        self.assertEqual(self.app.store.library(), [])  # nothing by itself
        paper = next(
            c.paper for c in cards if c.paper["title"] == TITLES[0][0]
        )
        self.assertEqual(paper["authors"], TITLES[0][1])
        blocked = next(
            c.paper for c in cards if c.paper["title"] == TITLES[1][0]
        )
        for p in (paper, blocked):
            self.app.fetcher.download(p)
        self.wait(
            lambda: self.app.state(paper).pdf
            and self.app.state(blocked).message
        )
        self.assertEqual(self.app.state(blocked).pdf, "")
        self.shot("03-downloaded")
        self.w.go("library")
        self.shot("04-library")
        self.w.open_paper(
            next(c.paper for c in cards if c.paper["title"] == TITLES[3][0])
        )
        self.settle(400)
        self.assertIn(
            "danger",
            [
                x.property("role")
                for x in self.w.pages["paper"].findChildren(Card)
            ],
        )
        self.shot("05-paper-retracted")
        self.w.open_paper(paper)
        self.settle(400)
        self.shot("06-paper")
        self.w.read(paper)
        self.assertEqual(self.w.here, "reader")
        self.settle(300)
        self.shot("07-reader")
        reader = self.w.pages["reader"]
        reader._toggle_summary()
        self.shot("08-summary-quick")
        panel = reader.panel.summary
        panel.kind.choose("plain")
        self.wait(lambda: len(panel.vm.plain) == 4)
        self.assertEqual(panel.vm.dropped, 4)
        self.assertNotIn(
            "87", " ".join(p.text for v in panel.vm.plain.values() for p in v)
        )
        self.shot("09-summary-plain")
        reader.explain(
            "generalised linear mixed model",
            "We analysed the counts with a generalised linear mixed model.",
        )
        self.wait(lambda: len(reader.panel.talk.vm.entries) == 1)
        self.shot("10-explain")
        reader.explain(
            "Jacobs' index", "Selection was estimated with Jacobs' index."
        )
        self.wait(lambda: len(reader.panel.talk.vm.entries) == 2)
        self.shot("11-explain-unknown")
        self.w.resize(640, 760)
        self.shot("12-narrow-reader")
        self.w.go("find")
        self.shot("13-narrow-find")
        self.w.set_look("dark")
        self.w.resize(1180, 800)
        self.shot("14-dark-find")
        self.w.read(paper)
        self.shot("15-dark-reader")

    def test_library_many_at_once(self):
        """Take out one, several and all papers without cards jumping."""
        papers = [c.paper for c in self.search()]
        for p in papers:
            self.app.keep(p)
        self.w.resize(1911, 1000)
        self.w.go("library")
        self.shot("16-library-wide")
        page = self.w.pages["library"]

        def cards():
            """Return the cards that are shown, with where they are."""
            found = page.findChildren(PaperStrip)
            return {c.key: c for c in found if c.isVisible()}

        before = {k: (c.pos(), c.size()) for k, c in cards().items()}
        self.app.take_out([papers[0]])
        self.settle()
        after = {k: (c.pos(), c.size()) for k, c in cards().items()}
        self.assertEqual(before, after)
        self.assertEqual(len(self.app.store.library()), 5)
        self.shot("17-library-one-out")
        self.w.put_back()
        self.assertEqual(len(self.app.store.library()), 6)
        for c in list(cards().values())[:2]:
            c.tick.click()
        self.assertEqual(len(page.vm.ticked), 2)
        self.shot("18-library-ticked")
        page.remove.click()
        self.settle()
        self.assertEqual((len(cards()), page.remove.isEnabled()), (4, False))
        self.shot("19-library-two-out")
        page.all.click()
        page.remove.click()
        self.assertEqual(self.app.store.library(), [])
        self.w.put_back()
        self.settle()
        self.assertEqual((len(cards()), len(page.vm.ticked)), (4, 0))
        self.w.resize(600, 800)
        self.shot("19b-library-narrow")
        self.w.resize(1911, 1000)
        for name in ("home", "find", "learn", "settings"):
            self.w.go(name)
            self.shot(f"19c-wide-{name}")
        self.w.open_paper(papers[1])
        self.settle(400)
        self.shot("19d-wide-paper")

    def test_library_groups(self):
        """The library is in groups, and the person's own ones win."""
        cards = self.search()
        for c in cards:
            self.app.keep(c.paper)
        self.w.resize(1300, 900)
        self.w.go("library")
        page = self.w.pages["library"]
        self.shot("60-library-groups")
        names = [name for name, _ in page.vm.groups()]
        self.assertIn("Black rhino", names)
        keys = [c.key for c in cards[:2]]
        page.vm.tick(keys, True)
        page.vm.move("My chapter 2")
        groups = dict(page.vm.groups())
        self.assertEqual({e.key for e in groups["My chapter 2"]}, set(keys))
        page._close_all()
        self.shot("61-library-closed")
        self.assertEqual(page.findChildren(PaperStrip), [])
        page.vm.set_way("year")
        self.assertTrue(all(n.isdigit() for n, _ in page.vm.groups()))
        page.vm.move("", keys)
        page.vm.set_way("subject")
        self.assertNotIn("My chapter 2", dict(page.vm.groups()))

    def test_download_in_the_browser(self):
        """A paper saved by the browser is found, and others are not."""
        cards = self.search()
        paper = next(
            c.paper for c in cards if c.paper["title"] == TITLES[0][0]
        )
        other = next(
            c.paper for c in cards if c.paper["title"] == TITLES[1][0]
        )
        other["copy"] = "https://content.openalex.org/works/W2.pdf"
        self.app.fetcher.download(other)
        self.wait(lambda: self.app.state(other).message)
        self.assertTrue(self.app.state(other).need_key)
        self.assertIn("127.0.0.1", self.app.state(other).message)
        folder = Path(tempfile.mkdtemp(dir=self.dir.name))
        self.app.fetcher.browser_folder = lambda: folder
        self.app.fetcher.wait_for(paper)
        self.app.fetcher.wait_for(other)
        self.shot("33-waiting")
        (folder / "10220119.pdf").write_bytes(Handler.pdf)
        self.wait(lambda: self.app.state(paper).pdf)
        self.assertEqual(self.app.state(other).pdf, "")
        self.assertTrue((folder / "10220119.pdf").exists())
        self.assertNotIn(str(folder), self.app.state(paper).pdf)
        self.shot("34-found")

    def test_browser_blocks_unknown_websites(self):
        """Nothing is asked from a website that the app does not know."""
        page = self.w.pages["browser"]
        Handler.bad.clear()
        paper = {"title": "x", "doi": "", "pdfs": [], "free": False}
        for way in ("moved", "script"):
            self.w.browse({**paper, "page": f"{self.home}/{way}"})
            self.assertEqual(self.w.here, "browser")
            self.wait(lambda: "localhost" in page.message.text())
            self.shot(f"35-blocked-{way}")
            page.message.setText("")
        self.assertEqual(Handler.bad, [])
        self.w.go("home")
        self.w.browse({**paper, "page": "https://profiles.eewoww.com/x"})
        self.assertEqual(self.w.here, "home")
        self.assertIn("no address", self.problems.pop())

    def test_browser_adds_the_paper(self):
        """A PDF from the browser goes to the library, another one not."""
        cards = self.search()
        paper = next(
            c.paper for c in cards if c.paper["title"] == TITLES[0][0]
        )
        page = self.w.pages["browser"]
        self.w.browse({**paper, "title": "Another paper on something else"})
        self.wait(lambda: page.message.text() == say("browser.other"))
        self.w.browse(paper)
        self.wait(lambda: self.app.state(paper).pdf)
        self.settle(200)
        self.assertTrue(page.read.isVisible())
        self.shot("36-browser-added")
        page.read.click()
        self.assertEqual(self.w.here, "reader")

    def test_set_up_card(self):
        """Without the model there is one button, and the paper's words."""
        cards = self.search()
        paper = next(
            c.paper for c in cards if c.paper["title"] == TITLES[0][0]
        )
        self.app.fetcher.download(paper)
        self.wait(lambda: self.app.state(paper).pdf)
        self.w.read(paper)
        reader = self.w.pages["reader"]
        reader._toggle_summary()
        self.shot("37-set-up")
        self.assertIsNone(reader.panel.summary.vm.helper)
        self.app.helper_news.emit((700, 2740))
        self.shot("38-set-up-going")

    def test_guided_review(self):
        """Walk through all nine steps."""
        self.zenodo = True
        self.w.go("guided")
        self.shot("20-guided-empty")
        page = self.w.pages["guided"]
        page.start.name.setText("Black rhino browsing")
        page.start._create()
        vm, review = page.vm, page.review
        self.shot("21-question")
        vm.save(
            question={
                "who": "black rhinos",
                "what": "riverine thicket",
                "versus": "open savanna",
                "measure": "browsing",
            }
        )
        review.go("question")
        self.shot("22-question-done")
        vm.save(include="Field studies of free-living black rhinos")
        review.go("rules")
        self.shot("23-rules")
        vm.fix_plan()
        review.go("known")
        vm.add_known(TITLES[0][0], "10.1234/t0", "I knew it")
        self.shot("24-known")
        review.go("search")
        vm.try_search("black rhino", "")
        self.wait(lambda: vm.data["tries"])
        self.settle(200)
        self.shot("25-search")
        step = review.view
        step.must.setText("black rhino")
        step.side.clear()
        self.assertTrue(step.use.isEnabled())
        step.must.setText("black rhino; fire")
        self.assertFalse(step.use.isEnabled())  # that was not searched
        step.must.setText("black rhino")
        self.assertTrue(step.use.isEnabled())
        self.assertTrue(vm.use_search(), vm.data["tries"])
        review.go("sort")
        self.shot("26-sort")
        while vm.next_unsorted():
            r = vm.next_unsorted()
            white = "White" in r["paper"]["title"]
            vm.sort(r["key"], guided.OUT if white else guided.KEEP)
        self.shot("27-sorted")
        review.go("double")
        self.shot("28-double")
        vm.start_second_look("self")
        while vm.next_unchecked():
            r = vm.next_unchecked()
            vm.second_look(
                r["key"],
                guided.OUT if "White" in r["paper"]["title"] else guided.KEEP,
            )
        self.shot("29-double-done")
        for r in guided.unsettled(vm.data, vm.records):
            vm.settle(r["key"], guided.KEEP)
        review.go("read")
        self.shot("30-read")
        self._decide_in_place(review)
        for i, r in enumerate(guided.kept(vm.records)):
            how = (
                guided.INCLUDE
                if i < 2
                else guided.NO_COPY if i == 2 else guided.OUT
            )
            vm.finish(
                r["key"],
                how,
                "Not about the question" if how == guided.OUT else "",
            )
        review.go("judge")
        self.shot("31-judge")
        points = {i["key"]: "good" for i in raw("judge.items")}
        self.app.hand = ("Claude", time.monotonic())
        first = guided.included(vm.records)[0]["key"]
        vm.judge(first, {"overall": "strong"}, {"result": "more browsing"})
        self.assertFalse(guided.judged(guided.included(vm.records)[0]))
        self.app.hand = ("Claude", time.monotonic() - 60)  # a person again
        vm.judge(first, {"overall": "strong"}, {"result": "more browsing"})
        self.assertIn("(Claude) worked in this review", vm.report_html())
        self.assertIn("changed it once", vm.report_html())
        for r in guided.included(vm.records):
            vm.judge(
                r["key"],
                {**points, "overall": "strong"},
                {"result": "more browsing"},
            )
        for r, way in zip(guided.included(vm.records), ("more", "less")):
            vm.judge(
                r["key"],
                {**points, "overall": "strong", "direction": way},
                {"result": "more browsing", "place": "Tuli"},
            )
        # Closed halfway, and opened again from Home.
        review.go("together")
        self.shot("31b-together")
        self.assertTrue(vm.disagree())
        self.assertIn("1 paper found less", vm.together_html())
        review.view.fields["agree"].setPlainText("Both used thicket.")
        self.assertFalse(vm.reachable("report"))
        self.w.commands.do("close")
        self.w.go("home")
        self.shot("31c-home")
        again = GuidedViewModel(self.app)
        number, name, step = again.busy_with()
        self.assertEqual((name, step), ("Black rhino browsing", "together"))
        self.w.open_review(number)
        fields = review.view.fields
        self.assertEqual(fields["agree"].toPlainText(), "Both used thicket.")
        fields["answer"].setPlainText("Rhinos prefer thicket.")
        self.assertTrue(vm.reachable("report"))
        review.go("report")
        self.shot("32-report")
        self.assertIn("Black rhino browsing", vm.report_html())

    def _decide_in_place(self, review):
        """The page stays where it is, and Home does not light up."""
        self.w.resize(900, 520)
        self.settle(200)
        step, bar = review.view, review.page.verticalScrollBar()
        lit = []
        QApplication.instance().focusChanged.connect(
            lambda _, new: lit.append(new) if new in home else None
        )
        home = list(self.w.buttons.values())
        first, second = step.order[:2]
        words = say("guided.read.in")

        def press(key):
            """Click on "It stays" on the card of a paper."""
            card = step.cards[key][1]
            review.page.ensureWidgetVisible(card, 0, 0)
            one = next(
                b for b in card.findChildren(QPushButton) if b.text() == words
            )
            review.page.ensureWidgetVisible(one)
            QTest.mouseClick(one, Qt.MouseButton.LeftButton)
            self.settle(150)

        for key, after in ((first, second), (second, step.order[2])):
            others = {k: c for k, (_, c) in step.cards.items() if k != key}
            press(key)
            # Only this card was made again, and it kept its place.
            for k, card in others.items():
                self.assertIs(step.cards[k][1], card)
            place = step.cards[after][1].mapTo(
                review.page.viewport(), QPoint(0, 0)
            )
            self.assertTrue(0 <= place.y() < 260, place)
        self.assertGreater(bar.value(), 0)
        self.assertEqual(lit, [])
        self.shot("30c-decided")
        for key in (first, second):
            step._finish(key, "")
        self.w.resize(1180, 800)
        self.settle()

    def test_reference_list(self):
        """A list from Zotero goes into the library, with its PDFs."""
        folder = Path(self.dir.name) / "zotero"
        (folder / "files").mkdir(parents=True)
        (folder / "files" / "Smit.pdf").write_bytes(Handler.pdf)
        (folder / "mine.bib").write_text(
            "@article{a,\n title = {Tree thinning},\n"
            " author = {Smit, G. N.},\n year = {2005},\n"
            " file = {Full Text:files/Smit.pdf:application/pdf},\n}\n"
            "@article{b,\n title = {Mopane},\n year = {1994},\n}\n"
        )
        vm = self.w.library
        text, well = vm.bring_in(folder / "mine.bib")
        self.assertTrue(well, text)
        self.assertEqual(vm.total(), 2)
        paper = next(e for e in vm.entries() if e.pdf)
        self.assertEqual(paper.paper["title"], "Tree thinning")
        vm.bring_in(folder / "mine.bib")  # twice makes no doubles
        self.assertEqual(vm.total(), 2)
        self.assertFalse(vm.bring_in(folder / "files" / "Smit.pdf")[1])
        self.w.go("library")
        self.shot("72-imported")
        self.w.go("settings")
        self.shot("73-places")

    def test_search_string(self):
        """A search string from Scopus fills in the search."""
        self.w.go("find")
        find = self.w.pages["find"]
        form = StringForm(find, self.app, "lion", "diet")
        self.assertIn('"lion"', form.box.toPlainText())
        form.box.setPlainText("(lion OR")
        form._use()
        self.assertFalse(form.news.isHidden())
        form.box.setPlainText(
            'TITLE-ABS-KEY(("black rhino*" OR "Diceros bicornis") AND diet) '
            "AND PUBYEAR > 1999"
        )
        form.show()
        form._copy("wos")
        self.settle()
        form.grab().save(f"{SHOTS}/74-string.png") if SHOTS else None
        self.assertTrue(QApplication.clipboard().text().startswith("TS=("))
        form._use()
        self.assertEqual(
            form.words, ("black rhino, Diceros bicornis; diet", "")
        )
        self.assertEqual(form.vm.year, 2000)

    def in_library(self):
        """Put the first paper with its PDF in the library.

        Returns:
        The paper.
        """
        cards = self.search()
        paper = next(
            c.paper for c in cards if c.paper["title"] == TITLES[0][0]
        )
        self.app.keep(paper)
        path = Path(self.app.folder) / "paper.pdf"
        path.write_bytes(Handler.pdf)
        self.app.fetcher.attach(paper, str(path))
        self.settle()
        return paper

    def test_set_up_ollama(self):
        """A model in Ollama is used, and nothing has to be downloaded."""
        Handler.ollama = True
        self.addCleanup(setattr, Handler, "ollama", False)
        paper = self.in_library()
        self.w.read(paper)
        reader = self.w.pages["reader"]
        reader._toggle_summary()
        self.wait(lambda: reader.panel.summary.vm.helper)
        self.assertIsInstance(reader.panel.summary.vm.helper, ollama.Helper)
        self.wait(lambda: len(reader.panel.summary.vm.plain) == 4)
        talk = reader.panel.talk
        reader.panel.tabs.choose("ask")
        self.shot("32-ask-start")
        talk.question.setText("Can I use this or not?")
        talk._send()
        self.assertEqual(talk.question.text(), "")  # ready for the next one
        self.shot("33-ask-waiting")
        self.wait(lambda: len(talk.vm.entries) == 1)
        self.assertIn("qwen3:4b", self.words(talk))
        talk.vm.ask("And why is that?")
        self.wait(lambda: len(talk.vm.entries) == 2)
        # It is all recorded, and the person was told so.
        self.assertTrue(reader.panel.told.isVisible())
        talk._copy(talk.vm.entries[0])
        reader.panel.summary._copy()
        what = [u[2] for u in self.app.store.ai.uses()]
        self.assertEqual(what.count(say("ai.what.summary")), 1)
        self.assertEqual(what.count(say("ai.what.question")), 2)
        self.assertEqual(what.count(say("ai.what.copied")), 2)
        self.assertEqual(self.w.said.text(), say("ai.copied"))
        self.assertEqual(
            {u[3] for u in self.app.store.ai.uses()}, {"qwen3:4b"}
        )
        self.assertIn("Can I use this or not?", Handler.asked[-1])
        self.shot("34-ask-answers")
        self.w.resize(640, 800)
        self.shot("35-ask-narrow")
        # The conversation is still there when the paper is opened again.
        self.w.go("library")
        self.w.read(paper)
        self.assertEqual(len(talk.vm.entries), 2)

    def test_summary_is_kept(self):
        """A summary is made once, unless the person wants another."""
        Handler.ollama = True
        self.addCleanup(setattr, Handler, "ollama", False)
        # Without the quick model of the app
        (self.app.store.data / "models" / assistant.NAME).unlink()
        paper = self.in_library()
        self.w.read(paper)
        reader = self.w.pages["reader"]
        reader._toggle_summary()
        self.wait(lambda: len(reader.panel.summary.vm.plain) == 4)
        self.assertEqual(Handler.free, 0)
        made, before = len(Handler.asked), reader.panel.summary.vm.as_text()
        # The app is closed and opened again.
        app = AppViewModel(Store(self.app.store.data), lambda: None)
        again = SummaryViewModel(app, self.w.projects)
        again.open(paper, reader.vm.path)
        again.start()
        self.settle(200)
        self.assertEqual(again.as_text(), before)
        self.assertEqual(len(Handler.asked), made)  # the model was not asked
        self.assertTrue(again.can_repeat)
        self.assertIn("qwen3:4b", again.notes()[0])
        # Closed too early: the old one is still there.
        again.again()
        self.assertFalse(again.can_repeat)
        again._part_ready(again.path, "about", [], 0)
        kept = app.store.summary(paper_vm.key_of(paper))
        self.assertTrue(kept["parts"]["about"])
        self.wait(lambda: again.can_repeat)
        self.assertGreater(Handler.free, 0)  # other words this time
        app.close()
        self.w.read(paper)
        self.shot("36-summary-kept")

    @staticmethod
    def words(widget):
        """Return all words in a part of the window as one text."""
        return " ".join(x.text() for x in widget.findChildren(QLabel))

    def test_reading(self):
        """Both ways of reading work, and a quote goes into a project."""
        paper = self.in_library()
        self.w.read(paper)
        reader = self.w.pages["reader"]
        self.wait(lambda: reader.vm.blocks)
        self.assertEqual(reader.mode.value, "pages")
        self.shot("30-as-printed")
        n = self.w.projects.create("Chapter 2: diet")
        self._highlight(reader.view)
        reader.vm.quote(n, "Black rhinos took 64 %", 1)
        reader.mode.choose("book")
        self.assertIn("Methods", reader.book.toPlainText())
        self.shot("31-easy-reading")
        reader.show_sentence("There was no effect of distance to water", 2)
        self.assertTrue(reader.book.textCursor().hasSelection())
        self.settle(300)
        note = self.w.projects.store.load(n)["notes"][0]
        self.assertEqual((note["kind"], note["page"]), ("paper", 1))

    def test_references(self):
        """References are looked up after a question, and can be added."""
        paper = self.in_library()
        key = paper_vm.key_of(paper)
        lines = [f"Author A. {2024 - i}. {TITLES[i][0]}. J 1." for i in (1, 3)]
        lines.append("Nobody N. 1950. A report that is nowhere. Nairobi.")
        kept = [cited.Cited(t, f"10.1234/t{i}") for t, i in zip(lines, (1, 3))]
        kept.append(cited.Cited(lines[2]))
        self.app.store.save_cited(key, [c.packed() for c in kept])
        self.w.read(paper)
        reader = self.w.pages["reader"]
        panel = reader.panel.cited
        asked = []
        panel.vm.ask.disconnect()
        panel.vm.ask.connect(asked.append)
        reader._toggle_summary()
        reader.panel.tabs.choose("cited")
        self.assertEqual(asked, [3])
        self.assertIn(lines[2], self.words(panel))
        panel.vm.answer(True, False)
        self.wait(lambda: not panel.vm.busy)
        self.shot("37-references")
        self.assertIn(TITLES[3][0], self.words(panel))
        self.assertIn(say("cited.match.missing"), self.words(panel))
        for place in (0, 1):
            if panel.vm.doubtful(panel.vm.items[place]):
                panel.vm.settle(place, True)
        found = panel.vm.items[0].paper
        n = self.w.projects.create("Chapter 1")
        panel.vm.add_to_project(n, found)
        self.assertIn(paper_vm.key_of(found), self.w.projects.store.papers(n))
        self.w.guided.create("Black rhino and fire")
        review = self.w.guided.id
        panel.vm.add_to_review(review, found)
        record = self.w.guided.store.records(review)[0]
        self.assertEqual(record["paper"]["group"], "other")
        self.assertEqual(self.w.guided.data["others"][0]["kind"], "references")

    def _reopen(self):
        """Close the app, start it again and press "Go on reading".

        Returns:
        The new window. It is another size than the one before.
        """
        self.w.close()
        app = AppViewModel(Store(self.app.store.data), lambda: self.sources)
        window = MainWindow(app)
        self.addCleanup(window.close)
        window.resize(1000, 700)
        window.show()
        self.settle(200)
        home = window.pages["home"]
        words = say("card.read")
        next(
            b for b in home.findChildren(QPushButton) if b.text() == words
        ).click()
        self.settle(600)
        return window

    def test_goes_on_where_the_person_stopped(self):
        """The place in a paper is kept when the app is closed."""
        self.w.read(self.in_library())
        reader = self.w.pages["reader"]
        self.wait(lambda: reader.vm.blocks)
        self.settle(400)
        for mode in ("pages", "book"):
            reader.mode.choose(mode)
            self.settle(400)
            width = reader.book.viewport().width
            if mode == "book":  # on a busy computer it takes longer
                self.wait(lambda r=reader, w=width: r.wide == w())
            view = reader.view if mode == "pages" else reader.book
            bar = view.verticalScrollBar()
            self.assertGreater(bar.maximum(), 100)
            bar.setValue(round(bar.maximum() * 0.6))
            self.settle(100)
            page, spot = reader.vm.page, reader.vm.spot
            window = self._reopen()
            reader = window.pages["reader"]
            self.wait(lambda r=reader: r.vm.blocks)
            self.settle(500)
            self.assertAlmostEqual(reader.vm.page, page, delta=0.02)
            self.assertAlmostEqual(reader.vm.spot, spot, delta=0.03)
            view = reader.view if mode == "pages" else reader.book
            self.assertGreater(view.verticalScrollBar().value(), 60)
            if mode == "pages":
                self.assertAlmostEqual(reader.view.at, page, delta=0.02)
            # The place also stays when the window gets another size.
            window.resize(1300, 640)
            self.settle(500)
            self.assertAlmostEqual(reader.vm.page, page, delta=0.02)
            self.assertAlmostEqual(reader.vm.spot, spot, delta=0.03)
            # Left at once, before easy reading was ready: nothing is lost.
            window.close()
            window = self._reopen()
            window.go("home")
            kept = window.app.store.spot(window.pages["reader"].vm.path)
            self.assertAlmostEqual(kept[0], page, delta=0.02)
            self.assertAlmostEqual(kept[1], spot, delta=0.03)
            self.w, self.app = window, window.app
            window.read(window.app.last_read())
            reader = window.pages["reader"]
            self.wait(lambda r=reader: r.vm.blocks)

    def test_pages_fit_beside_the_summary(self):
        """No line is cut off when the summary opens beside the pages."""
        self.w.resize(1500, 800)
        self.w.read(self.in_library())
        reader = self.w.pages["reader"]
        reader.mode.choose("pages")
        self.wait(lambda: reader.vm.blocks)
        self.settle(300)
        view = reader.view
        across = view.horizontalScrollBar()
        reader._resize(1)
        self.settle(100)
        wide = view.places[0].width()
        reader._toggle_summary()
        self.settle(400)
        self.assertLess(view.places[0].width(), wide)
        self.assertGreater(reader.stack.width(), reader.panel.width())
        self.assertEqual(across.maximum(), 0)
        # Larger than the view is possible, if the person asks for it.
        reader._resize(1)
        reader._resize(1)
        self.assertGreater(across.maximum(), 0)
        self.assertAlmostEqual(across.value(), across.maximum() / 2, delta=1)
        reader._toggle_summary()
        self.settle(400)
        self.assertEqual(across.maximum(), 0)

    def _highlight(self, view):
        """Highlight from the first page to the second with the mouse."""
        self.wait(lambda: view.marking.pages)
        view.go_to(0)
        self.wait(lambda: view.drawn and not view.asked)
        words = view.marking.pages

        def place(page, i):
            w, box = words[page][i], view.places[page]
            scale = box.width() / view.doc.pagePointSize(page).width()
            spot = QPointF(w.x0 + 1, (w.y0 + w.y1) / 2) * scale
            return (box.topLeft() + spot - view._shift()).toPoint()

        press, move = QTest.mousePress, QTest.mouseMove
        left, pane = Qt.MouseButton.LeftButton, view.viewport()
        n = next(i for i, w in enumerate(words[0]) if w.text == "Methods")
        press(pane, left, pos=place(0, n))
        started = time.perf_counter()
        for i in range(n, len(words[0])):
            move(pane, place(0, i))
        each = (time.perf_counter() - started) / (len(words[0]) - n)
        self.assertLess(each, 0.03)  # seconds; slower than that is felt
        # Held below the window, the pages scroll along to the next one.
        move(pane, QPoint(200, pane.height() + 40))
        self.wait(lambda: view.marking.end[0] == 1)
        self.shot("30b-highlighted")
        QTest.mouseRelease(pane, left, pos=QPoint(200, 200))
        self.assertTrue(view.text().startswith("Methods We measured"))
        self.assertIn("Results", view.text())
        self.assertEqual(view.page_of_text(), 1)
        self.assertIn("Abstract", view.around())
        # The page number between them is not copied, and not coloured either.
        self.assertEqual(words[0][-1].text, "1")
        self.assertNotIn(" 1 Results", view.text())
        foot = words[0][-1].y0
        self.assertTrue(all(b[3] <= foot for b in view.marking.boxes(0)))
        QTest.mouseDClick(pane, left, pos=place(1, 0))
        self.assertEqual(view.text(), words[1][0].text)
        QTest.keyClick(view, "c", Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(QApplication.clipboard().text(), view.text())
        QTest.mouseClick(pane, left, pos=place(1, 0))
        self.assertEqual(view.text(), "")

    def test_figure(self):
        """A graph becomes a picture, with its caption as text below it."""
        graph = QImage(500, 260, QImage.Format.Format_RGB32)
        graph.fill(Qt.GlobalColor.white)
        painter = QPainter(graph)
        for i in range(8):
            painter.fillRect(20 + 60 * i, 250 - 30 * i, 40, 30 * i, 0x226644)
        painter.end()
        folder = Path(self.dir.name)
        graph.save(str(folder / "graph.png"))
        words = "Grass cover was higher after the bush was cleared. " * 12
        printing.write_pdf(
            folder / "graph.pdf",
            f"<h2>Bush and grass</h2><p>{words}</p>"
            f"<p><img src='{(folder / 'graph.png').as_uri()}'></p>"
            f"<p>Figure 1. Grass cover on eight plots.</p><p>{words}</p>",
            "A graph",
        )
        blocks = layout.analyse(folder / "graph.pdf")
        kinds = [b.kind for b in blocks]
        self.assertEqual(kinds.count("picture"), 1)
        after = blocks[kinds.index("picture") + 1]
        self.assertEqual(after.kind, "caption")
        self.assertIn("eight plots", after.text)

    def test_project(self):
        """Papers, notes, statements and references live in a project."""
        paper = self.in_library()
        vm = self.w.projects
        n = vm.create("Chapter 2: diet of black rhinos")
        self.w.go("projects")
        self.shot("40-projects")
        page = self.w.pages["projects"]
        page.open(n)
        vm.add_papers(n, [paper])
        self.wait(lambda: not self.app.jobs.running)
        self.shot("41-project-papers")
        vm.add_note("mine", "Ask about the wet season too.")
        vm.add_note("ai", "They eat mostly five plants.", paper)
        vm.add_note(
            "paper", "Black rhinos took 64 % of their bites.", paper, 1
        )
        self.wait(lambda: not self.app.jobs.running)
        page.tabs.choose("notes")
        self.shot("42-project-notes")
        vm.add_statement("Black rhinos prefer riverine thicket")
        page.tabs.choose("statements")
        one = vm.data["statements"][0]
        vm.look(one)
        self.wait(lambda: vm.offered(one))
        self.shot("43-project-offers")
        vm.judge(one, vm.offered(one)[0], "for")
        self.assertEqual(len(vm.data["statements"][0]["evidence"]), 1)
        self.shot("44-project-statement")
        self.w.resize(560, 800)
        self.shot("45-project-narrow")
        self.w.resize(1180, 800)
        page.tabs.choose("refs")
        self.shot("46-project-references")
        if references.installed():
            self.assertIn("Example", vm.references_html())
            for name, kind in (("a.odt", "odt"), ("a.docx", "docx")):
                out = self._saved(page._export, name, kind)
                self.assertGreater(out.stat().st_size, 1000)
        vm.add_source({"type": "book", "title": "A book"})
        self.assertEqual(len(vm.papers), 2)

    def _saved(self, action, name, kind):
        """Save a document the way a person does.

        Returns its Path.
        """
        out = Path(self.dir.name) / name
        old = QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = lambda *_: (
            str(out),
            say(f"project.{kind}"),
        )
        action()
        QFileDialog.getSaveFileName = old
        return out

    def test_notes_in_sections(self):
        """Notes of an older version are cited, divided, moved and saved."""
        paper = self.in_library()
        vm, page = self.w.projects, self.w.pages["projects"]
        n = vm.create("Insects")
        # As the versions before 1.7 saved them: no section, no citation.
        text = "Clark et al. (2005) showed that small mammals deposit N."
        old = {"kind": "paper", "text": text, "key": paper_key(paper)}
        data = vm.store.load(n)
        data["notes"] = [
            {**old, "id": "a", "page": 1},
            {"id": "b", "kind": "mine", "text": "Mine", "key": "", "page": 0},
        ]
        for name in ("sections", "paper_sections", "kept"):
            data.pop(name)
        vm.store.save(n, data)
        self.w.go("projects")
        page.open(n)
        vm.add_papers(n, [paper])
        self.wait(lambda: not self.app.jobs.running)
        page.tabs.choose("notes")
        self.shot("90-notes")
        name = vm.name_of(paper_key(paper)).split()[0]
        cited, reference = vm.cites.for_notes(vm.data["notes"])["a"]
        self.assertIn(name, cited)
        self.assertIn(paper["title"][:20], reference)
        self.assertEqual(
            vm.cites.second_hand(vm.data["notes"][0]), ["Clark et al. 2005"]
        )
        vm.cites.set_page("a", "xiv")
        self.assertIn("xiv", vm.cites.for_notes(vm.data["notes"])["a"][0])
        form = SectionForm(page, [])
        form._typed(0, "Effects on graze and browse")
        form._add()
        form._typed(1, "Taxonomy")
        form._add()
        form._typed(2, "Distribution")
        form.show()
        self._picture(form, "91-sections")
        form._move(1)
        vm.sections.arrange(form.wanted())
        names = [name for _, name in vm.sections.list]
        self.assertEqual(names[0], "Taxonomy")
        effects = vm.sections.list[1][0]
        vm.sections.tick_all()
        self.shot("92-notes-ticked")
        vm.sections.move(["a"], effects)
        vm.sections.switch_paper(paper_key(paper), effects)
        self.shot("93-notes-in-sections")
        vm.sections.choose(effects)
        self.shot("94-one-section")
        view = page.findChildren(NotesView)[-1]
        view.new.setPlainText("A thought")
        view._add()
        self.assertEqual(vm.sections.how_many("notes", effects), 2)
        for name, kind in (("n.odt", "odt"), ("n.docx", "docx")):
            view = page.findChildren(NotesView)[-1]
            out = self._saved(lambda v=view: v._export(effects), name, kind)
            written = documents.read_text(out)
            self.assertIn("A thought", written)
            self.assertIn("xiv", written)
            self.assertIn(paper["title"][:20], written)
            self.assertNotIn("Mine", written)
        page.tabs.choose("papers")
        self.shot("95-papers-in-sections")
        # The source of a quote is not lost with the paper.
        vm.remove_paper(paper_key(paper))
        self.assertIn("a", vm.cites.for_notes(vm.data["notes"]))
        vm.sections.arrange([])
        self.assertEqual(len(vm.sections.shown("notes")), 1)
        self.assertEqual(vm.choices()[0][2], [])

    def test_files_in_order(self):
        """Files of an older version get their place, and can go back."""
        paper = self.in_library()
        key = paper_key(paper)
        store, page = self.app.store, self.w.pages["settings"]
        self.app.filer.put_in_order(self.app.filer.out_of_place())
        self.assertEqual(self.app.filer.out_of_place(), [])
        self.assertTrue((self.app.folder / "00_README.txt").exists())
        now = Path(store.entry(key).pdf)
        messy = (
            self.app.folder / "Plant Number scale" / "Example 2024 Diet.pdf"
        )
        messy.parent.mkdir()
        now.rename(messy)
        store.move_pdf(key, str(now), str(messy))
        store.save_spot(str(messy), 1.5, 0.4)
        self.w.go("settings")
        moves = page.vm.out_of_place()
        form = FilingForm(page, page.vm.as_lines(moves))
        form.show()
        self._picture(form, "96-filing")
        FilingForm.exec, real = lambda _: True, FilingForm.exec
        page._order()
        self.assertEqual(Path(store.entry(key).pdf), now)
        self.assertEqual(store.spot(str(now)), (1.5, 0.4))
        self.assertFalse(messy.parent.exists())
        page.ensureWidgetVisible(page.undo)
        self.shot("97-settings-filing")
        page._undo_order()
        FilingForm.exec = real
        self.assertEqual(Path(store.entry(key).pdf), messy)
        self.assertTrue(messy.exists() and page.undo.isHidden())
        # A PDF from elsewhere is copied in, and stays where it was.
        own = Path(self.dir.name) / "x.pdf"
        self.assertEqual(self.app.fetcher.attach(paper, str(own)), "")
        self.assertIn(self.app.folder, Path(store.entry(key).pdf).parents)
        self.assertTrue(own.exists())

    def test_settings_and_opinion_are_kept(self):
        """What is typed on a page comes back when it is opened again."""
        page = self.w.pages["settings"]
        page.email.setText(" jan@example.org ")
        page.trusted.setPlainText("example.org")
        page._save()
        page.auto.setChecked(False)
        settings = self.app.store.settings
        self.assertEqual(settings["email"], "jan@example.org")
        self.assertFalse(settings["may_look"])
        paper = self.in_library()
        self.w.open_paper(paper)
        self.wait(lambda: self.w.pages["paper"].vm.verdict())
        self.settle(200)
        page = self.w.pages["paper"]
        page.choice.setCurrentIndex(1)
        page.notes.setPlainText("Good methods.")
        page._save_opinion()
        self.w.open_paper(paper)
        self.assertEqual(page.notes.toPlainText(), "Good methods.")
        self.assertEqual(page.choice.currentIndex(), 1)
        self.assertIn("pubpeer.com", page.vm.comments_address())
        self.assertTrue(page.vm.report_html())
        self.shot("71-paper")

    def test_source_form(self):
        """A source can be typed in, and corrected without losing a field."""
        form = SourceForm(self.w)
        form.authors.setPlainText("Smit, G.N.\nvan der Waal, C.")
        form.year.setText("2005")
        form._save()  # there is no title yet
        self.assertFalse(form.wrong.isHidden())
        form.fields["title"].setText("Tree thinning")
        form.kind.setCurrentIndex(form.kind.currentIndex() - 1)
        self.assertEqual(form.fields["title"].text(), "Tree thinning")
        form._save()
        self.assertEqual(form.result(), form.DialogCode.Accepted)
        facts = form.vm.facts
        self.assertEqual(facts["author"][0]["family"], "Smit")
        again = SourceForm(self.w, facts)
        self.assertEqual(again.year.text(), "2005")
        self.assertIn("van der Waal", again.authors.toPlainText())

    def test_academy(self):
        """Read a lesson, answer, and be asked again later."""
        self.w.go("learn")
        page = self.w.pages["learn"]
        self.shot("60-academy")
        page.show_course("scoping")
        self.shot("61-course")
        for one in page.vm.courses:
            for key, lesson in page.vm.lessons(one):
                page.open(key)
                self.assertTrue(page.vm.sources(lesson))
                self.settle(1)
        self._nothing_is_cut(page)
        page.open("scoping/gaps")
        self.shot("62-lesson")
        page.verticalScrollBar().setValue(900)
        self.shot("63-lesson-middle")
        page.lesson.findChildren(Attempt)[1].note.setPlainText(
            "No study from fenced mopane."
        )
        self._answer_all(page)
        page.verticalScrollBar().setValue(9999)
        self.shot("64-lesson-end")
        self.assertTrue(page.vm.done("scoping/gaps"))
        self.assertFalse(page.lesson.next.isHidden())
        self.assertEqual(page.vm.due(), [])
        course = next(c for c in page.vm.courses if c["key"] == "scoping")
        self.assertFalse(page.vm.is_finished(course))
        for key, _ in page.vm.lessons(course):
            page.vm.finish(key)
        self.assertTrue(page.vm.is_finished(course))
        self.assertEqual(page.vm.altogether()[0], 1)
        page.show_course("scoping")
        said = [w.text() for w in page.findChildren(QLabel)]
        self.assertIn(say("learn.finished_title"), said)
        self.shot("61b-course-finished")
        page.refresh()
        self.settle()
        said = [w.text() for w in page.findChildren(QLabel)]
        self.assertEqual(said.count(say("learn.finished")), 1)
        progress = page.vm.progress
        old = {k: [0, "2020-01-01"] for k in progress["questions"]}
        page.vm._save(questions=old)
        page.refresh()
        self.shot("65-practice-ready")
        page.practise()
        self.shot("66-practice")
        self._answer_all(page)
        self.assertEqual(len(page.vm.due()), len(old) - 1)
        page.show_words()
        self.shot("67-words")
        page.show_mine()
        self.assertEqual(page.vm.mine()[0][1], "No study from fenced mopane.")
        self.shot("68-mine")
        page.show_mark()
        self.shot("69-mark")
        self.w.go("home")
        self.assertEqual(
            self.w.pages["home"].learn_button.text(), say("home.learn_go_on")
        )

    def test_feedback(self):
        """An exercise is judged, by the model or by the person."""
        self.w.go("learn")
        page = self.w.pages["learn"]
        page.open("question/why")
        one, own = page.lesson.findChildren(Attempt)
        one.note.setPlainText("grass")
        one.go.click()
        self.assertEqual(one.vm.wrong, say("feedback.short"))
        text = "The veld at the waterholes is bare and erodes. How bare?"
        one.note.setPlainText(text)
        said = "1. YES - bare veld\n2. YES - it erodes\n3. PARTLY - how\n"
        teacher = types.SimpleNamespace(
            name="test",
            ask=lambda *_: said + "NEXT: Say how you measure.",
            is_slow=False,
            place=lambda: None,
            stop=lambda: None,
            warm=lambda: None,
        )
        real, self.app.model.helper = self.app.model.helper, lambda: teacher
        one.go.click()
        self.assertTrue(one.vm.waiting)
        self.wait(lambda: not one.vm.waiting)
        self.assertEqual(one.vm.result.verdict, GOOD)
        said = "1. NO - no\n2. NO - no\n3. PARTLY - how\n4. NO - no\n"
        own.note.setPlainText("Something with goats on a farm.")
        own.go.click()
        self.wait(lambda: not own.vm.waiting)
        self.assertEqual(own.vm.result.verdict, BACK)
        self.w.resize(1918, 1000)
        self.shot("64b-feedback")
        self.w.resize(1180, 800)
        # What was said is still there when the lesson is opened again.
        page.open("question/why")
        one, own = page.lesson.findChildren(Attempt)
        self.assertEqual(own.vm.result.verdict, BACK)
        one.note.setPlainText(text + " And where?")
        self.assertTrue(one.vm.is_old)
        weak = page.vm.standing(page.vm.find("question/why")[0])[2]
        self.assertEqual([key for key, _ in weak], ["question/why"])
        page.show_course("question")
        self.shot("61c-look-again")
        # A model that says nothing useful, and no model at all.
        page.open("question/why")
        one, own = page.lesson.findChildren(Attempt)
        said = "Well done!"
        one.go.click()
        self.wait(lambda: not one.vm.waiting)
        self.assertTrue(one.vm.by_hand)
        self.app.model.helper = lambda: None
        own.go.click()
        self.assertTrue(own.vm.by_hand)
        page.verticalScrollBar().setValue(500)
        self.shot("64c-by-hand")
        own.vm.judge_by_hand([True, True, True, True])
        self.assertEqual(own.vm.result.verdict, GOOD)
        self.app.model.helper = real

    def test_answer_colours(self):
        """Green only ever means right, and red only ever means wrong."""
        self.w.go("learn")
        page = self.w.pages["learn"]
        page.open("basics/start")
        one = page.lesson.findChildren(Question)[0]
        wrong, right = (
            next(t for t, ok in one.question["answers"] if ok is is_right)
            for is_right in (False, True)
        )
        one.choose(wrong, False)
        roles = {t: b.property("role") for t, b in one.buttons.items()}
        self.assertEqual(roles.pop(wrong), "answer_wrong")
        self.assertEqual(roles.pop(right), "answer_right")
        self.assertEqual(set(roles.values()), {"answer"})

    # Buttons of which the words say everything
    CLEAR = {
        *("", "Add", "Add note", "All", "All my reviews", "All projects"),
        *("Back", "Cancel", "Choose…", "Copy the whole list", "Dark"),
        *("Correct the details", "Go to my library", "Light", "My library"),
        *("Next step", "Open", "Open the Academy", "Save", "Search", "Start"),
        *("I will, after two weeks", "Someone else", "Stop"),
        *("General", "Files", "Searching", "AI assistant", "About", "Privacy"),
        *("Papers", "Notes", "Go on", "Save and continue later"),
    }

    def _nothing_unexplained(self):
        """Check that buttons and fields say what they are for."""
        bare = {"answer", "title", "group", "step"}
        for one in self.w.findChildren(QPushButton):
            words = re.sub(r" \(\d+\)$", "", one.text())
            idea = (
                one.property("role") in {*bare, "chip"} and words[-1:] != "…"
            )
            if one.isVisible() and not one.toolTip() and not idea:
                known = words in self.CLEAR or words.startswith(
                    ("Copy (", "Model: ")
                )
                self.assertTrue(known, words)
        kinds = (QLineEdit, QComboBox, QSpinBox, QPlainTextEdit)
        for one in self.w.findChildren(kinds):
            if one.isVisible() and not isinstance(one.parentWidget(), kinds):
                self.assertTrue(one.accessibleName(), one)

    def _starts_at_the_left(self, page):
        """Return where the title of a page starts, in pixels."""
        title = next(
            x
            for x in page.findChildren(QLabel)
            if x.property("role") == "title" and x.isVisible()
        )
        return title.mapTo(self.w, title.rect().topLeft()).x()

    def test_every_page_is_alike(self):
        """Pages start at one place, and explain what is on them."""
        self.w.resize(1700, 900)
        starts = set()
        for name in self.w.buttons:
            self.w.go(name)
            self.settle()
            self._nothing_unexplained()
            starts.add(self._starts_at_the_left(self.w.pages[name]))
        self.assertEqual(len(starts), 1, starts)
        for part in ("general", "files", "search", "assistant", "about"):
            self.w.settings(part)
            self.settle()
            self._nothing_unexplained()

    def test_a_row_is_even(self):
        """Buttons, fields and lists in a row stand on one middle."""
        find, (shut, *_) = self.w.pages["find"], self.search()
        find.findChildren(Fold)[0].toggle()
        self.settle()
        for a, b in ((find.topic, find.go), (find.year, find.depth)):
            tops = [x.mapTo(find, x.rect().topLeft()).y() for x in (a, b)]
            self.assertEqual((tops[0], a.height()), (tops[1], b.height()))
        self.app.keep(shut.paper)
        self.w.go("library")
        self.settle()
        library = self.w.pages["library"]
        middles = {
            x.geometry().center().y()
            for x in library.sorting.findChildren(QWidget)
            if x.parentWidget() is library.sorting
        }
        self.assertLessEqual(max(middles) - min(middles), 1)

    def test_keys(self):
        """The keyboard goes to the pages, and back."""
        QTest.keyClick(self.w, Qt.Key.Key_5, CTRL)
        self.assertEqual(self.w.here, "projects")
        QTest.keyClick(self.w, Qt.Key.Key_2, CTRL)
        self.assertEqual(self.w.here, "find")
        self.w.open_paper(self.search()[0].paper)
        self.assertTrue(self.w.buttons["find"].isChecked())
        alt = Qt.KeyboardModifier.AltModifier
        QTest.keyClick(self.w, Qt.Key.Key_Left, alt)
        self.assertEqual(self.w.here, "find")

    def test_a_fault_does_not_close_the_app(self):
        """What goes wrong is written down without the words of a paper."""
        try:
            raise ValueError(" ".join(["the", "title", "of", "a", "paper"]))
        except ValueError:
            self.w.fault(*sys.exc_info())
        self.assertIn("goes on", self.w.said.text())
        text = (self.app.store.data / "faults.txt").read_text("utf-8")
        self.assertIn("test_a_fault_does_not_close_the_app", text)
        self.assertNotIn("the title of a paper", text)
        self.w.settings("about")
        self.assertTrue(self.w.pages["settings"].record.isVisible())

    def test_full_text_is_checked_after_a_download(self):
        """The check is done again once the PDF is there."""
        paper = next(
            c.paper for c in self.search() if c.paper["title"] == TITLES[0][0]
        )
        self.w.open_paper(paper)
        state = self.app.state
        self.wait(lambda: state(paper).report)
        self.assertNotEqual(state(paper).report.text_scope, "full text")
        page = self.w.pages["paper"]
        page.trust.itemAt(page.trust.count() - 1).widget().switch.click()
        opened = page.trust.itemAt(page.trust.count() - 1).widget()
        title = opened.finding.title
        self.app.fetcher.download(paper)
        self.wait(lambda: state(paper).report.text_scope == "full text")
        same = [
            c
            for c in page.findChildren(CheckView)
            if c.finding.title == title and c.inside
        ]
        # As it was left, or gone because the PDF is there now
        self.assertTrue(same or title == say("found.no_full_text.title"))

    def test_a_tried_search_is_kept(self):
        """A search can be used after the app was closed, and sorted."""
        self.zenodo = True
        vm = self.w.guided
        vm.create("Rhino food")
        vm.answer({**vm.answers, "who": "black rhino"})
        vm.save(known=[{"title": "Fire in grassland", "doi": ""}])
        self.assertTrue(vm.try_search("black rhino, Diceros bicornis", ""))
        self.wait(lambda: vm.data["tries"])
        self.assertIn("step 3", vm.latest()[0])  # it is about something else
        again = GuidedViewModel(self.app)
        again.open(vm.id)
        self.assertTrue(again.latest()[2])
        self.assertTrue(again.use_search())
        self.assertEqual(again.store.tried(vm.id), [])
        shown = []
        again.changed.connect(lambda: shown.append(bool(again.undo_keys)))
        again.sort(again.records[0]["key"], KEEP)
        self.assertEqual(shown, [True])  # Undo works from the first one

    def _until_laid_out(self, page):
        """Wait until every answer has its final height, at most a second."""
        for _ in range(20):
            words = [a.words for a in page.lesson.findChildren(Answer)]
            if all(w.height() >= w.heightForWidth(w.width()) for w in words):
                return
            self.settle(50)

    def _nothing_is_cut(self, page):
        """Every answer can be read as a whole, at any width."""
        for width in (560, 900, 1920):
            self.w.resize(width, 1000)
            for one in page.vm.courses:
                for key, _ in page.vm.lessons(one):
                    page.open(key)
                    self.settle(10)
                    self._until_laid_out(page)
                    for answer in page.lesson.findChildren(Answer):
                        words = answer.words
                        need = words.heightForWidth(words.width())
                        self.assertGreaterEqual(words.height(), need, key)
                        edge = answer.parentWidget().width()
                        self.assertLess(answer.geometry().right(), edge)
            page.open("basics/together")
            self.shot(f"63-lesson-{width}")
        self.w.resize(1180, 800)

    @staticmethod
    def _answer_all(page):
        """Give the right answer to every question on the page."""
        for one in page.findChildren(Question):
            for text, right in one.question["answers"]:
                if right:
                    one.choose(text, right)

    def test_scoping_review(self):
        """Walk through a scoping review, with a report added by hand."""
        self.zenodo = True
        self.w.go("guided")
        page = self.w.pages["guided"]
        page.start.kinds.choose(guided.MAP)
        page.start.name.setText("Habitat for black rhino")
        self.shot("70-kind")
        page.start._create()
        vm, review = page.vm, page.review
        self.assertTrue(vm.is_map)
        parts = ("black rhino", "suitable habitat", "on private reserves")
        for box, text in zip(review.view.fields.values(), parts):
            box.setText(text)
        review.view._typed()
        self.shot("71-pcc")
        review.head.itemAt(1).widget()._follow("term:pcc")
        self.settle(100)
        box = review.head.itemAt(1).widget().box
        self.assertTrue(box.isVisible())
        for part in box.findChildren(QLabel):
            # No line is cut off.
            need = part.heightForWidth(part.width())
            self.assertGreaterEqual(part.height(), need, part.text())
        if SHOTS:
            box.grab().save(f"{SHOTS}/72-explained.png")
        box.close()
        review.go("rules")
        review.view.include.setPlainText("Wild black rhino in Africa")
        vm.save(chart="Country\nVeld", chart_text="Criteria")
        review.go("rules")
        self.shot("73-rules")
        review.page.verticalScrollBar().setValue(9999)
        self.shot("73b-fields")
        self.assertTrue(vm.fix_plan())
        vm.skip("known_skip", "First look")
        review.go("search")
        vm.try_search("black rhino", "")
        self.wait(lambda: vm.data["tries"])
        self.settle(200)
        self.assertTrue(vm.use_search())
        form = PlaceForm(review, vm)
        form.show()
        form._save()
        self.assertEqual(form.wrong.text(), say("place.need"))
        self._picture(form, "74-place")
        form.name.setText("Rhino Resource Center")
        form.how.setPlainText("All issues of Pachyderm from 2000")
        form._save()
        self._by_hand(review, vm)
        review.page.verticalScrollBar().setValue(9999)
        self.shot("76-search-others")
        self._choose_all(vm)
        review.go("chart")
        self.shot("77-chart")
        for i, r in enumerate(guided.included(vm.records)):
            form = ChartForm(r, vm, review)
            form.show()
            if not i:
                form._save()
                self.assertIn("Country", form.wrong.text())
            form.fields[0].value.setCurrentIndex(1 + i % 3)
            form.fields[1].value.setText("South Africa" if i else "Kenya")
            form.fields[2].none.setChecked(True)
            form.fields[3].value.setText("browse")
            if not i:
                self._picture(form, "78-chart-form")
            form._save()
            vm.fill_in(r["key"], form.answers())
        self.assertFalse(vm.missing("chart"))
        review.go("together")
        self.shot("79-map")
        review.view.fields["gaps"].setPlainText("No study in mopane.")
        review.view.fields["answer"].setPlainText("Browse is used most.")
        self.assertTrue(vm.reachable("report"))
        review.go("report")
        self.shot("80-report")
        html = vm.report_html()
        self.assertIn("Rhino Resource Center", html)
        self.assertIn("PRISMA-ScR", html)
        review.page.verticalScrollBar().setValue(700)
        self.shot("81-report-flow")
        self.w.lesson(vm.lesson_of("chart"))
        self.assertEqual(self.w.pages["learn"].lesson.key, "scoping/chart")
        self.w.go_back()
        self.assertIs(self.w.stack.currentWidget(), page)

    def _picture(self, form, name):
        """Save a picture of a form."""
        self.settle(100)
        if SHOTS:
            form.grab().save(f"{SHOTS}/{name}.png")

    def _by_hand(self, review, vm):
        """Type in a report, and then the same one again."""
        for answer in (None, True, False):
            form = RecordForm(review, vm, self.app)
            form.name.setText("Guidelines for range expansion")
            form.authors.setPlainText("Anderson, J")
            form.year.setText("2018")
            form.kind.choose("guideline")
            form._is_same = lambda other, a=answer: a
            if answer is None:
                self.assertFalse(vm.namesake(form._facts()))
                self._picture(form, "75-record")
            else:
                self.assertIn("Anderson", vm.namesake(form._facts()))
            before = len(vm.records)
            form._save()
            added = len(vm.records) - before
            self.assertEqual(added, 0 if answer else 1)
        other = guided.flow(vm.data, vm.records)["groups"][guided.OTHER]
        self.assertEqual((other["found"], other["doubles"]), (3, 1))

    def _choose_all(self, vm):
        """Keep everything that is not about white rhino, and use it."""
        while vm.next_unsorted():
            r = vm.next_unsorted()
            white = "White" in r["paper"]["title"]
            vm.sort(r["key"], guided.OUT if white else guided.KEEP)
        vm.start_second_look("self")
        while vm.next_unchecked():
            r = vm.next_unchecked()
            vm.second_look(r["key"], r["first"])
        for r in guided.kept(vm.records):
            vm.finish(r["key"], guided.INCLUDE)

    def test_setting_up_a_model(self):
        """The card shows how far the download is."""
        paper = self.in_library()
        self.app.model.helper = lambda: None
        self.w.read(paper)
        reader = self.w.pages["reader"]
        reader._toggle_summary()
        panel, card = reader.panel.summary, reader.panel.card
        self.wait(lambda: panel.vm.found)
        self.assertTrue(card.isVisible())
        self.shot("36a-offer")
        seen = []

        def shut():
            """Look at the window that explains the model, and close it."""
            form = QApplication.activeModalWidget()
            if SHOTS:
                form.grab().save(f"{SHOTS}/36b-offer-window.png")
            seen.extend(b.text() for b in form.findChildren(QPushButton))
            form.accept()

        QTimer.singleShot(600, shut)
        card.get.click()
        self.assertIn(say("helper.get"), seen)
        self.app.helper_news.emit("Installing")
        self.assertEqual(card.progress.text(), "Installing")
        self.app.helper_news.emit((700, 2700))
        self.assertEqual((card.bar.value(), card.bar.maximum()), (700, 2700))
        self.app.helper_news.emit(False)
        self.assertTrue(card.get.isEnabled())
        self.assertEqual(card.progress.text(), say("helper.not_got"))
        self.assertTrue(panel.vm.as_text())
        panel.vm.add_to_notes()
        self.w.open_paper(paper)
        self.assertTrue(self.w.pages["paper"].notes.toPlainText())

    def test_update_card(self):
        """Settings shows a newer version, with a button to get it."""
        self.w.go("settings")
        page = self.w.pages["settings"]
        page.vm._found(None, True)
        self.assertEqual(page.notes.text(), say("update.newest"))
        self.assertTrue(page.far.isHidden())
        page.vm._found(
            update.Release(
                "9.0.0",
                "### In short\n\n- See your papers on a map.\n\n"
                "### Added\n\n- A *map*.\n",
                "",
                "",
                5_236_314,
            ),
            True,
        )
        self.assertEqual(page.get.text(), "Update now (5.2 MB)")
        self.assertTrue(page.get.toolTip())
        self.assertNotIn("In short", page.notes.text())
        self.assertIn("### Added", page.all.text())
        page.vm._busy("update", True)
        for step, done, of in (
            ("download", 0, 0),
            ("download", 3_100_000, 5_236_314),
            ("download", 5_236_314, 5_236_314),
            ("password", 0, 0),
            ("install", 40, 100),
        ):
            page.vm._step(step, done, of)
            self.assertFalse(page.far.isHidden())
            self.assertNotIn("{", page.notes.text())
            if done == 3_100_000:
                self.assertIn("3.1 of 5.2", page.notes.text())
                self.shot("50b-update-download")
        page.vm._busy("update", False)
        page.vm._problem()
        self.assertFalse(page.get.isHidden())
        self.shot("50-update")


if __name__ == "__main__":
    unittest.main()
