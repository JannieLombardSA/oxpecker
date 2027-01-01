"""Tests of recognising a PDF, undated notices, the queue and the models."""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication

import copris.__main__ as program
from copris.model import (
    assistant,
    checker,
    explain,
    feedback,
    identify,
    ollama,
    review,
    textscan,
)
from copris.model.findings import Level
from copris.model.net import NetError
from copris.viewmodel.jobs import Jobs

OWN = "Environmentally relevant concentrations of particles in fish larvae"
OTHER = "Water splitting system with efficiencies exceeding photosynthesis"


def record(doi, title, surname="Smit"):
    """Return a record of OpenAlex."""
    return {
        "id": doi,
        "doi": f"https://doi.org/{doi}",
        "display_name": title,
        "authorships": [{"author": {"display_name": f"A. {surname}"}}],
    }


class Services:
    """Stand in for the online databases."""

    def __init__(self, works, notices=None, found=()):
        """Keep the records: DOI -> record, and DOI -> what it is about."""
        self.works, self.notices = works, notices or {}
        self.found, self.log = list(found), []

    def work(self, doi):
        """Return a record of OpenAlex."""
        if doi not in self.works:
            raise NetError("unknown")
        return self.works[doi]

    def crossref(self, doi):
        """Return a record of Crossref."""
        if doi not in self.notices:
            raise NetError("unknown")
        return {"update-to": [{"DOI": self.notices[doi]}]}

    def search(self, _title, _limit):
        """Return what a search by title finds."""
        return self.found


class Recognise(unittest.TestCase):
    """One paper's record is never put on another paper."""

    def look(self, services, text, headings=()):
        """Recognise a text."""
        with mock.patch.object(identify, "_headings", lambda _: headings):
            return identify.identify(services, "x.pdf", text)

    def test_end_of_another_article(self):
        """The first DOI is of the article before it, as in Science."""
        text = (
            "The end of another article.\n10.1126/science.aaf5039\n"
            f"{OWN}\nA. Smit\n"
            + "Fish ate them. " * 900
            + "\n10.1126/science.aad8828\n"
        )
        works = {
            "10.1126/science.aaf5039": record(
                "10.1126/science.aaf5039", OTHER
            ),
            "10.1126/science.aad8828": record(
                "10.1126/science.aad8828", "RETRACTED: " + OWN
            ),
        }
        got = self.look(Services(works), text)
        self.assertEqual(got.doi, "10.1126/science.aad8828")

    def test_broken_doi_and_parts(self):
        """A DOI over two lines is joined; a figure is not a paper."""
        got = identify.candidates(
            "https://doi.org/10.1371/journal.\npone.0294289 and "
            "10.1371/journal.pone.0294289.g001"
        )
        self.assertEqual(got, ["10.1371/journal.pone.0294289"])

    def test_notice_in_front(self):
        """A retraction notice leads to the paper that it is about."""
        works = {
            "10.1234/note1": record("10.1234/note1", "Retraction: " + OWN),
            "10.1234/paper1": record("10.1234/paper1", OWN),
        }
        services = Services(works, {"10.1234/note1": "10.1234/paper1"})
        got = self.look(services, f"Retraction: {OWN}\n10.1234/note1\n{OWN}")
        self.assertEqual(got.doi, "10.1234/paper1")

    def test_a_title_alone(self):
        """Without a DOI the author must be named too, or one is asked."""
        hit = record("10.1234/a", OWN)
        services = Services({}, found=[hit])
        got = self.look(services, f"{OWN}\nA. Smit\nText", [OWN])
        self.assertEqual(got.doi, "10.1234/a")
        got = self.look(services, f"{OWN}\nB. Botha\nText", [OWN])
        self.assertEqual((got.doi, len(got.choices)), ("", 1))
        short = record("10.1234/b", "Findings and discussion", "Botha")
        got = self.look(
            Services({}, found=[short]),
            "Findings and discussion\nB. Botha",
            ["Findings and discussion"],
        )
        self.assertEqual(got.doi, "")

    def test_nothing_fits(self):
        """A paper that is only cited is offered, never taken."""
        works = {"10.1234/cited1": record("10.1234/cited1", OTHER)}
        got = self.look(Services(works), "My own report. See 10.1234/cited1.")
        self.assertEqual((got.doi, len(got.choices)), ("", 1))
        self.assertEqual(self.look(Services({}), "Nothing.").choices, [])


def notice(kind, time_, doi):
    """Return a notice of Crossref."""
    stamp = {"timestamp": time_, "date-time": "2020-01-01"} if time_ else {}
    return {"type": kind, "DOI": doi, "updated": stamp}


class Notices(unittest.TestCase):
    """What is not known never counts as well."""

    def levels(self, retracted, back):
        """Return the levels for a retraction and a reinstatement."""
        cross = {
            "updated-by": [
                notice("retraction", retracted, "10.1234/r"),
                notice("reinstatement", back, "10.1234/b"),
            ]
        }
        return [f.level for f in checker._notice_findings(cross)]

    def test_dates(self):
        """Only a later date takes a retraction back."""
        self.assertEqual(self.levels(5, 9), [Level.SERIOUS])
        self.assertEqual(self.levels(9, 5), [Level.STOP])
        self.assertEqual(self.levels(5, 5), [Level.STOP])
        for pair in ((0, 0), (5, 0), (0, 5)):
            self.assertEqual(self.levels(*pair), [Level.STOP, Level.NOTE])

    def test_preprint_of_a_retracted_paper(self):
        """The published version counts for the preprint too."""

        def crossref(doi):
            """Return the preprint, or the paper."""
            if doi == "10.1234/pre":
                other = {"id-type": "doi", "id": "10.1234/r"}
                return {
                    "title": [OWN],
                    "relation": {"is-preprint-of": [other]},
                }
            return {"updated-by": [notice("retraction", 5, "10.1234/n")]}

        services = SimpleNamespace(
            crossref=crossref,
            work=lambda doi: record(doi, OWN),
            log=["https://earlier"],
        )
        report = checker.check(services, "https://doi.org/10.1234/PRE")
        self.assertEqual(
            (report.level, report.doi), (Level.STOP, "10.1234/pre")
        )
        self.assertNotIn("https://earlier", report.requests)

    def test_every_rule_is_told(self):
        """The person can see each rule, also those that found nothing."""
        got = textscan.scan("We used stepwise regression.", False)
        read = next(f for f in got if f.name == "read")
        lines = dict(read.looks[0].answer)
        self.assertIn("Seen, see above", lines.values())
        self.assertIn("Not done: this needs the whole paper", lines.values())


class Doubles(unittest.TestCase):
    """The same paper twice is one; two papers stay two."""

    def test_editorials(self):
        """Many papers are called "Editorial"."""

        def paper(doi, title, author="A. Smit", source="OpenAlex"):
            """Return a paper."""
            out = review.basic_paper(record(doi, title))
            out.update(id=doi or source, year=2020, authors=[author])
            out["doi"] = doi
            return out

        pile = review.Pile()
        self.assertTrue(pile.add(paper("10.1234/a", "Editorial")))
        self.assertTrue(pile.add(paper("10.1234/b", "Editorial")))
        self.assertTrue(pile.add(paper("10.1234/c", OWN)))
        self.assertTrue(pile.add(paper("10.1234/d", OWN, "B. Botha")))
        self.assertFalse(pile.add(paper("", OWN, source="Zenodo")))


class Queue(unittest.TestCase):
    """The jobs in the background."""

    @classmethod
    def setUpClass(cls):
        """Start Qt, if no window did."""
        cls.qt = QApplication.instance() or QApplication([])

    @staticmethod
    def rest(ms):
        """Let the jobs work for a moment."""
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def test_no_flicker(self):
        """A lane stays busy until the last job is done."""
        jobs, seen, got = Jobs(), [], []
        jobs.busy.connect(lambda _lane, on: seen.append(on))
        for i in range(3):
            jobs.start("papers", lambda _job, n=i: iter([n]), got.append)
        for _ in range(40):
            self.rest(25)
            if seen == [True, False]:
                break
        self.assertEqual((seen, got), ([True, False], [0, 1, 2]))

    def test_dropped_jobs_are_told(self):
        """What waits and is dropped still ends, so nothing hangs."""
        jobs, ends = Jobs(), []
        go = threading.Event()
        jobs.start("talk", lambda _j: iter([go.wait(5)]), list, ends.append)
        jobs.start("talk", lambda _j: iter([1]), list, ends.append)
        jobs.stop("talk")
        self.assertEqual(ends, [False])
        go.set()
        self.rest(200)
        self.assertEqual(ends, [False, True])

    def test_closing_does_not_wait_for_the_model(self):
        """The app closes at once, also if the model is still busy."""
        jobs, go = Jobs(), threading.Event()
        jobs.start("talk", lambda _j: iter([go.wait(30)]), lambda _: None)
        self.rest(50)
        start = time.monotonic()
        late = jobs.end_all()
        self.assertLess(time.monotonic() - start, 4)
        self.assertEqual(late, ["talk"])
        self.assertFalse(jobs.start("talk", lambda _j: iter([]), list))
        thread = jobs.running["talk"]
        go.set()
        self.assertTrue(thread.wait(5000))


class Model(BaseHTTPRequestHandler):
    """A stand-in for Ollama on a graphics card that is too small."""

    asked = []

    def log_message(self, *_):
        """Stay quiet."""

    def do_POST(self):
        """Refuse the whole model on the card, and then answer slowly."""
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Model.asked.append(body)
        if "num_gpu" in body["options"]:
            self.send_response(500)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        try:
            for word in ("It ", "compares ", "groups."):
                line = json.dumps({"message": {"content": word}}) + "\n"
                self.wfile.write(line.encode())
                self.wfile.flush()
                time.sleep(0.05)
            self.wfile.write(b'{"done": true}\n')
        except OSError:
            pass  # the app hung up, which is what stopping is


class Quick(unittest.TestCase):
    """The language model answers at once, and can be stopped."""

    def setUp(self):
        """Start the stand-in."""
        Model.asked.clear()
        server = HTTPServer(("127.0.0.1", 0), Model)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        home = f"http://127.0.0.1:{server.server_port}"
        patch = mock.patch.object(ollama, "HOME", home)
        patch.start()
        self.addCleanup(patch.stop)

    def test_word_by_word(self):
        """Each word is passed on, without thinking first."""
        seen, helper = [], ollama.Helper("gemma4:e2b")
        self.assertEqual(
            helper.ask("r", "t", told=seen.append), "It compares groups."
        )
        self.assertEqual(seen[:2], ["It", "It compares"])
        first, second = Model.asked
        self.assertFalse(second["think"])
        self.assertIn("num_gpu", first["options"])
        self.assertFalse(helper.whole)  # it is not tried again every time

    def test_stop(self):
        """Stopping does not wait for the whole answer."""
        helper = ollama.Helper("gemma4:e2b")
        seen = []
        got = helper.ask("r", "t", False, seen.append, lambda: bool(seen))
        self.assertEqual(got, "It")

    def test_which_model(self):
        """A quick model comes before one that always thinks first."""
        for names, best in (
            (["qwen3:4b", "gemma4:e2b"], "gemma4:e2b"),
            (["gemma4:26b", "qwen3.5:4b"], "qwen3.5:4b"),
            (["qwen3:4b"], "qwen3:4b"),
            (["qwen3.5:0.8b"], ""),
        ):
            self.assertEqual(ollama.choose(names), best)
        self.assertTrue(ollama.is_slow("qwen3:4b"))
        self.assertFalse(ollama.is_slow("qwen3.5:4b"))

    def test_no_invented_words_or_numbers(self):
        """Praise for words that were not written does not count."""
        said = (
            '1. YES - "the grass is gone" - it says so\n'
            '2. YES - "many studies agree" - it says so\n'
        )
        teacher = SimpleNamespace(name="t", ask=lambda *_: said)
        # The point that could not be judged is asked once more, by itself.
        turns = iter([said, "1. NO - it does not say so", said, "Hm."])
        twice = SimpleNamespace(name="t", ask=lambda *_: next(turns))
        about = ("Q?", "S", ["A?", "B?"], "Here the grass is gone, I think.")
        got = feedback.judge(twice, about)
        self.assertEqual(got.states, [feedback.YES, feedback.NO])
        got = feedback.judge(twice, about)
        self.assertEqual(got.states, [feedback.YES, feedback.UNSURE])
        self.assertEqual(got.unjudged, 1)
        said = (
            "The p-value is $0.146$. It must be less than zero point five. "
            "Usually 0.05 is the limit. So 37 of the plots were bare."
        )
        got = explain.ask(teacher, "p = 0.146", "", "T")
        self.assertEqual(
            got, "The p-value is 0.146. Usually 0.05 is the limit."
        )


ENGINE = """#!{python}
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
print("way:", *sys.argv)
if "--override-tensor" in sys.argv and {at_once}:
    sys.exit("the card is full")
class Hear(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def give(self, text):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(text.encode())
    def do_GET(self): self.give('{{"status": "ok"}}')
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if "--override-tensor" in sys.argv:
            os._exit(1)
        said = json.dumps({{"choices": [{{"delta": {{"content": "Yes."}}}}]}})
        self.give("data: " + said + "\\n\\ndata: [DONE]\\n\\n")
port = int(sys.argv[sys.argv.index("--port") + 1])
HTTPServer(("127.0.0.1", port), Hear).serve_forever()
"""


@unittest.skipIf(sys.platform == "win32", "the stand-in is a script")
class SmallCard(unittest.TestCase):
    """The model also answers if the graphics card can't hold it."""

    def answer(self, at_once):
        """Ask an engine that fails on the card.

        Arguments:
        at_once -- True if it fails when it starts, False if it fails when
            it has to work

        Returns:
        The Helper and its answer.
        """
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        place = Path(folder.name)
        engine = place / assistant.ENGINE
        engine.write_text(
            ENGINE.format(python=sys.executable, at_once=at_once)
        )
        engine.chmod(0o755)
        helper = assistant.Helper(place / assistant.NAME)
        self.addCleanup(helper.stop)
        with mock.patch.object(
            assistant, "program", lambda _name: str(engine)
        ):
            return helper, helper.ask("rules", "task")

    def test_it_goes_on_without_the_card(self):
        """The processor takes over, and the reason is kept."""
        for at_once in (True, False):
            helper, said = self.answer(at_once)
            self.assertEqual(said, "Yes.")
            self.assertEqual(helper.ways, [assistant.NO_CARD])
            before = helper.log.with_name("engine-before.log")
            self.assertTrue(before.exists())

    def test_dividing_gemma(self):
        """Gemma 4 is never divided: the engine of Ubuntu can't do that."""
        ways = assistant.Helper(Path("x") / assistant.NAME).ways
        self.assertNotIn(assistant.PART, ways)
        ways = assistant.Helper(Path("x") / "Qwen3.5-4B-Q4_K_M.gguf").ways
        self.assertIn(assistant.PART, ways)


class Start(unittest.TestCase):
    """The command line."""

    def test_arguments(self):
        """Every option is read, and a missing file is said so."""
        read = program._arguments
        self.assertEqual(read(["--link", "/x"]).link, "/x")
        self.assertEqual(read(["--link"]).link, "")
        self.assertIsNone(read(["--test"]).link)
        self.assertTrue(read(["--new-test", "-style", "x"]).new_test)
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            read(["--selftest"])


if __name__ == "__main__":
    unittest.main()
