"""Tests of the logic: searching, checking, summarising and reviewing."""

import sqlite3
import tempfile
import types
import unittest
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

from copris.model import (
    ai_log,
    author,
    checker,
    course,
    documents,
    download,
    evidence,
    explain,
    feedback,
    filing,
    guided,
    guided_chart,
    guided_report,
    imports,
    ollama,
    page_numbers,
    passages,
    practice,
    projects,
    references,
    review,
    search_string,
    sections,
    stats,
    summary,
    textscan,
    update,
    websites,
    word_file,
    words,
    writing,
    zenodo,
)
from copris.model import topic as tp
from copris.model.findings import Level
from copris.model.guided_store import GuidedStore
from copris.model.net import NetError, NotFound
from copris.model.sources import Sources
from copris.model.store import Store
from copris.model.system import WINDOWS
from copris.model.words import say
from tools import check_standard, newest

DOI = "10.1177/1758835920922055"
# Shapes and values as returned by the live services.
RETRACTED = {
    "DOI": DOI,
    "title": ["RETRACTED: Myc is a biomarker"],
    "type": "journal-article",
    "updated-by": [
        {
            "DOI": "10.1177/17588359231172420",
            "type": "retraction",
            "source": s,
            "updated": {
                "date-time": "2023-04-22T00:00:00Z",
                "timestamp": 1682121600000,
            },
        }
        for s in ("retraction-watch", "publisher")
    ],
}
CLEAN = {"DOI": "10.1/x", "title": ["A lion paper"], "type": "journal-article"}
WORK = {
    "id": "https://openalex.org/W1",
    "doi": "https://doi.org/10.1/x",
    "display_name": "A lion paper",
    "type": "article",
    "is_retracted": False,
    "publication_year": 2017,
    "fwci": 1.2,
    "cited_by_count": 9,
    "primary_location": {
        "source": {
            "display_name": "Wildlife Research",
            "type": "journal",
            "is_core": True,
            "is_in_doaj": False,
            "is_suspected_hijacked": False,
        }
    },
    "referenced_works": [f"https://openalex.org/W{i}" for i in range(150)],
    "abstract_inverted_index": {"Lions": [0], "ate": [1], "buffalo": [2]},
}


def fake(cross=CLEAN, work=WORK, bad=()):
    calls = []

    def fetch(url, email=""):
        calls.append(url)
        item = (
            {"message": cross}
            if "crossref" in url
            else {"results": list(bad)} if "filter=" in url else work
        )
        value = item["message"] if "crossref" in url else item
        if isinstance(value, Exception):
            raise value
        return item

    return Sources(fetch=fetch), calls


def up(*kinds):
    return {
        **CLEAN,
        "updated-by": [
            {
                "type": k,
                "DOI": f"10.1/{i}",
                "source": "publisher",
                "updated": {"timestamp": i + 1},
            }
            for i, k in enumerate(kinds)
        ],
    }


class Stats(unittest.TestCase):
    def test_against_scipy(self):
        try:
            from scipy import stats as s
        except ImportError:
            self.skipTest("scipy not installed")
        for x in (0.01, 0.5, 1.96, 4.2, 30):
            for a in (1, 2.5, 7, 40, 900):
                self.assertAlmostEqual(
                    stats.p_value("t", x, a), 2 * s.t.sf(x, a), 9
                )
                self.assertAlmostEqual(
                    stats.p_value("chi2", x, a), s.chi2.sf(x, a), 9
                )
                for b in (1, 12, 500):
                    self.assertAlmostEqual(
                        stats.p_value("F", x, a, b), s.f.sf(x, a, b), 9
                    )

    def test_correct_results_pass(self):
        t = (
            "t(28) = 2.20, p = 0.036; F1,23 = 4.50, P = 0.045; F(2, 40) = 0.50, p > 0.05; \u03c72 = 5.99, df = 2, P = 0.05; "
            "\u03c72(1, N = 90) = 3.84, p = .05; z = \u22121.96, p = 0.05; t = 2.05, df = 28, P = 0.05; F = 4.5, df = 1, 23, P < 0.05"
        )
        r = stats.check_text(t)
        self.assertEqual(len(r), 8)
        self.assertTrue(all(x.ok for x in r), [x for x in r if not x.ok])

    def test_wrong_and_flipped(self):
        r = stats.check_text(
            "t(28) = 1.20, p = 0.03 and F(1, 100) = 9.0, p = 0.20 and t(28) = 5.0, p = 0.01"
        )
        self.assertEqual(
            [(x.ok, x.flips) for x in r],
            [(False, True), (False, True), (False, False)],
        )

    def test_one_tailed(self):
        self.assertTrue(
            stats.check_text("t(28) = 1.75, p = 0.045")[0].one_tailed
        )


def up(*kinds):
    return {
        **CLEAN,
        "updated-by": [
            {
                "type": k,
                "DOI": f"10.1/{i}",
                "source": "publisher",
                "updated": {"timestamp": i + 1},
            }
            for i, k in enumerate(kinds)
        ],
    }


class Check(unittest.TestCase):
    def test_retracted_once_with_both_sources(self):
        r = checker.check(
            fake(RETRACTED, {**WORK, "is_retracted": True})[0], DOI
        )
        self.assertEqual(
            (r.verdict, [f.title for f in r.findings].count("Retracted")),
            ("Retracted", 1),
        )
        self.assertIn(
            "Retraction Watch and the publisher", r.findings[0].source
        )
        self.assertIn("honest", r.findings[0].fair)

    def test_openalex_alone_is_enough(self):
        self.assertEqual(
            checker.check(
                fake(NetError("down"), {**WORK, "is_retracted": True})[0], DOI
            ).level,
            Level.STOP,
        )

    def test_clean_and_batches(self):
        s, calls = fake()
        r = checker.check(s, "10.1/x")
        self.assertEqual(r.verdict, say("verdict.clean"))
        self.assertEqual(sum("is_retracted:true" in c for c in calls), 2)
        self.assertEqual(
            (r.year, r.journal, r.text_scope),
            ("2017", "Wildlife Research", "abstract"),
        )

    def test_failure_is_never_clean(self):
        for cross, work in (
            (NetError("down"), WORK),
            (CLEAN, NetError("down")),
            (NotFound("x"), NotFound("x")),
        ):
            self.assertEqual(
                checker.check(fake(cross, work)[0], "10.1/x").verdict,
                say("verdict.unknown"),
            )
        self.assertEqual(
            checker.check(fake()[0], "", None, "text " * 100).verdict,
            say("verdict.unknown"),
        )

    def test_text_and_watch_list_never_set_the_headline(self):
        awful = "As an AI language model. Colossal information. t(28) = 1.20, p = 0.03. Stepwise regression. n = 3. My term."
        r = checker.check(
            fake()[0], "10.1/x", None, awful, [("my term", "mine")]
        )
        self.assertGreater(len(r.points), 4)
        self.assertEqual(r.verdict, say("verdict.clean"))

    def test_every_claim_is_backed(self):
        awful = (
            "As an AI language model. Colossal information. t(28) = 1.20, p = 0.03. t(28) = 1.75, p = 0.045. Stepwise regression. "
            "n = 3. A relative abundance index. Marginally significant. "
            + "p = 0.045 " * 25
        )
        bad = [{"display_name": "Bad", "publication_year": 2010}]
        for cross in (
            CLEAN,
            RETRACTED,
            up("expression_of_concern"),
            up("retraction", "reinstatement"),
        ):
            for f in checker.check(
                fake(cross, bad=bad)[0], "10.1/x", None, awful
            ).findings:
                if f.level >= Level.CAUTION:
                    self.assertTrue(
                        f.source
                        and f.fair
                        and (f.evidence or f.link or f.source),
                        f,
                    )

    def test_record_levels(self):
        hij = {
            **WORK,
            "primary_location": {
                "source": {"type": "journal", "is_suspected_hijacked": True}
            },
        }
        for s, want in (
            (fake(up("expression_of_concern")), Level.SERIOUS),
            (fake(up("retraction", "reinstatement")), Level.SERIOUS),
            (fake(up("reinstatement", "retraction")), Level.STOP),
            (fake(up("correction")), Level.PASS),
            (fake(work=hij), Level.SERIOUS),
            (fake(work={**WORK, "type": "preprint"}), Level.CAUTION),
            (fake(bad=[{"display_name": "Bad"}]), Level.CAUTION),
        ):
            self.assertEqual(checker.check(s[0], "10.1/x").level, want)

    def test_evidence_report(self):
        s, _ = fake(RETRACTED)
        s.key = "SECRET"
        page = evidence.build(
            checker.check(
                s,
                DOI,
                None,
                "<b>my term</b> stepwise regression",
                [("my term", "my view")],
            )
        )
        self.assertNotIn("SECRET", page)
        self.assertNotIn("my view", page)
        self.assertNotIn("<b>my term</b>", page)
        self.assertIn("Retracted", page)
        self.assertIn("api.crossref.org", page)


class Text(unittest.TestCase):
    def test_good_text_is_quiet(self):
        t = (
            "In a randomised experiment (n = 60) mean mass was 4.2 \u00b1 0.3 kg (95% CI 3.6-4.8), t(58) = 3.10, p = 0.003. "
            "Signal to noise was high. A large amount of information was used."
        )
        self.assertEqual(
            [f for f in textscan.scan(t, True) if f.level > Level.PASS], []
        )


RHINO = tp.parse("Black Rhino ecology")


class Docs(unittest.TestCase):
    """Reading documents."""

    def test_dois(self):
        t = (
            "See https://doi.org/10.1071/WR16090. (10.1016/S1016-8478(23)17427-9), doi:10.3957/056.042.0211; "
            "10.1002/(SICI)1099-1646(199903)15:1<3::AID-RRR>3.0.CO;2-X and 10.1111/abc.123/full "
            "https://x.org/?u=10.1002%2Fece3.5236 doi = {10.1071/wr16090},"
        )
        self.assertEqual(
            documents.find_dois(t),
            [
                "10.1071/wr16090",
                "10.1016/s1016-8478(23)17427-9",
                "10.3957/056.042.0211",
                "10.1002/(sici)1099-1646(199903)15:1<3::aid-rrr>3.0.co;2-x",
                "10.1111/abc.123",
                "10.1002/ece3.5236",
            ],
        )

    def test_symbols_and_garbled_pdf(self):
        self.assertEqual(
            documents.tidy_symbols("t(28) \uf03d 2.2 \uf0b1 1"),
            "t(28) = 2.2 \u00b1 1",
        )
        got = textscan.scan(
            "p \ue09b 0.03 n \ue09b 5 " * 5 + "p = 0.04 n = 4", True
        )
        self.assertEqual(got[0].title, say("found.garbled.title"))
        self.assertEqual(got[1].name, "read")

    def test_title_match(self):
        t = "Wildlife Research\nState-shifts of lion prey selec-\ntion in the Kruger National Park\nAbstract"
        self.assertTrue(
            documents.matches_title(
                t,
                "RETRACTED: State-shifts of lion prey selection in the Kruger National Park",
            )
        )
        self.assertFalse(
            documents.matches_title(
                t, "Factors affecting the prey preferences of the lion"
            )
        )
        self.assertFalse(documents.matches_title(t, ""))

    def test_docx_split_runs(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.docx"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr(
                    "word/document.xml",
                    "<w:p><w:t>10.1071/</w:t><w:t>wr16090</w:t></w:p><w:p><w:t>Next</w:t></w:p>",
                )
            self.assertEqual(
                documents.find_dois(documents.read_text(p)),
                ["10.1071/wr16090"],
            )

    def test_references(self):
        """Names are split well, and gaps in a reference are noticed."""
        split = references.split_name
        self.assertEqual(
            split("Cornelis van der Waal")["family"], "van der Waal"
        )
        self.assertEqual(split("Smit, G.N.")["given"], "G.N.")
        record = {
            "type": "journal-article",
            "title": ["Bush &amp; grass"],
            "container-title": ["Koedoe"],
            "author": [{"family": "Smit", "given": "G. N."}],
            "issued": {"date-parts": [[2005, 3]]},
            "DOI": "10.1/X",
        }
        facts = references.from_crossref(record)
        self.assertEqual(facts["title"], "Bush & grass")
        self.assertEqual(references.year_of(facts), "2005")
        wrong = references.problems(facts)
        self.assertEqual(len(wrong), 1)
        self.assertIn("volume, pages", wrong[0])

    def test_projects(self):
        """A statement is weak, supported or contradicted, never true."""
        with tempfile.TemporaryDirectory() as d:
            store = projects.ProjectStore(sqlite3.connect(Path(d) / "x.db"))
            n = store.create("Chapter 2")
            for key in "abc":
                facts = {
                    "type": "article-journal",
                    "title": key,
                    "author": [{"family": key.upper(), "given": "X"}],
                }
                store.add(n, key, {"title": key}, facts)
            papers = store.papers(n)
            self.assertEqual(list(papers), ["a", "b", "c"])

            def told(evidence, reports=None):
                """Return the tones of what is said about a statement."""
                hung = [
                    {"key": k, "side": side, "quote": "q", "page": 1}
                    for k, side in evidence
                ]
                one = {"id": "1", "text": "S", "evidence": hung}
                got = projects.health(one, papers, reports or {})
                return [tone for tone, _ in got]

            self.assertEqual(told([]), ["warn"])
            self.assertEqual(told([("a", "for")]), ["warn"])
            self.assertEqual(told([("a", "for"), ("b", "for")]), ["good"])
            self.assertEqual(
                told([("a", "for"), ("b", "for"), ("c", "against")]),
                ["warn", "good"],
            )
            bad = types.SimpleNamespace(level=Level.SERIOUS, verdict="Gone")
            self.assertIn("danger", told([("a", "for")], {"a": bad}))
            data = store.load(n)
            data["notes"] = [
                {"id": "1", "kind": "ai", "text": "<b>", "key": "a", "page": 0}
            ]
            facts = {key: f for key, (_, f) in papers.items()}
            html = projects.written(
                data, facts, lambda _: "(A)", "", ("statements", "notes")
            )
            self.assertIn("&lt;b&gt; (A)", html)
            self.assertIn(say("project.kind.ai"), html)
            store.remove(n, "a")
            self.assertNotIn("a", store.papers(n))

    def test_sections(self):
        """Nothing is lost when sections change, or were never made."""
        old = {
            "name": "Insects",
            "question": "",
            "notes": [
                {"id": "1", "kind": "mine", "text": "One", "key": ""},
                {"id": "2", "kind": "mine", "text": "Two", "key": ""},
            ],
            "statements": [],
            "sections": [],
            "paper_sections": {"p": ["gone"]},
        }

        def places(item):
            """Return the section of a note, as a list."""
            return [sections.of_note(old, item)]

        whole = sections.grouped(old, old["notes"], places)
        self.assertEqual([len(i) for _, i in whole], [2])
        old["sections"] = sections.arrange(old, [("", "Taxonomy"), ("", " ")])
        (one,) = old["sections"]
        old["notes"][1]["section"] = one["id"]
        found = sections.grouped(old, old["notes"], places)
        self.assertEqual(
            [(s, i[0]["text"]) for s, i in found],
            [(one["id"], "Two"), (sections.NONE, "One")],
        )
        self.assertEqual(sections.of_paper(old, "p"), [sections.NONE])

        def write(chosen):
            """Write the notes of a section."""
            return projects.written(
                old, {}, lambda _: "", "", ("notes",), chosen
            )

        self.assertIn("<h2>Taxonomy</h2><p>Two</p>", write(sections.ALL))
        self.assertNotIn("One", write(one["id"]))
        old["sections"] = sections.arrange(old, [(one["id"], "Names")])
        self.assertEqual(old["notes"][1]["section"], one["id"])
        old["sections"] = sections.arrange(old, [])
        self.assertEqual(old["notes"][1]["section"], sections.NONE)
        self.assertEqual(len(old["notes"]), 2)

    def test_names(self):
        """Names sort well, have no spaces, and never cut a word."""

        def paper(authors, title="A title", kind="article", year=2010):
            """Make a paper."""
            return {
                "authors": authors,
                "title": title,
                "type": kind,
                "year": year,
            }

        for authors, who in (
            (["Kenneth G. Buk"], "Buk"),
            (["K. Buk", "M. Knight"], "Buk-Knight"),
            (["S. Morgan", "R. Mackey", "R. Slotow"], "Morgan-et-al"),
            (["Selma de Swardt"], "De-Swardt"),
            (["A. G\u00f6tze"], "Gotze"),
            ([], "Unknown"),
        ):
            name = filing.file_name(paper(authors))
            self.assertEqual(name, f"{who}_2010_A-title.pdf")
        long = (
            "Investigating the effects of small mammals on nitrogen in Natal"
        )
        name = filing.file_name(paper(["S. Buk"], long, year=""))
        self.assertEqual(
            name,
            "Buk_no-year_Investigating-the-effects-of-small-mammals-on-"
            "nitrogen-in.pdf",
        )
        thesis = filing.place_of("/x", paper(["S. Buk"], kind="dissertation"))
        self.assertEqual(thesis.parent, Path("/x/01_Literature/02_Theses"))
        self.assertEqual(filing.clean("Graze/browse: 50%?"), "Graze-browse-50")

    def test_versions(self):
        """An older version is never replaced."""
        day = date(2026, 12, 30)
        with tempfile.TemporaryDirectory() as folder:
            for n in ("v01", "v02"):
                path = filing.dated(
                    folder, ["In sects", "", "Notes"], ".x", day
                )
                self.assertEqual(path.name, f"2026-12-30_In-sects_Notes_{n}.x")
                path.write_text("")

    def test_order(self):
        """Files go to their place, and back. Nothing gets lost."""
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            root = base / "Copris"
            old = {
                "a": root / "Plant Number Scale" / "Smit 2010 Diet.pdf",
                "b": root / "Plant Number scale 2" / "Smit 2010 Diet.pdf",
                "c": base / "Zotero" / "x.pdf",
            }
            entries = []
            for key, path in old.items():
                path.parent.mkdir(parents=True)
                path.write_text(key)
                about = {
                    "authors": ["A. Smit"],
                    "title": "Diet",
                    "type": "article",
                    "year": 2010,
                }
                entries.append((key, about, str(path)))
            mine = root / "Plant Number Scale" / "my own notes.txt"
            mine.write_text("mine")
            moves = filing.plan(root, entries)
            self.assertEqual(
                [Path(m.new).name for m in moves],
                [f"Smit_2010_Diet{n}.pdf" for n in ("", "-2", "-3")],
            )
            self.assertEqual([m.copied for m in moves], [False, False, True])
            done = []
            self.assertEqual(filing.carry_out(root, moves, done.append), [])
            self.assertEqual(
                [Path(m.new).read_text() for m in done], list("abc")
            )
            self.assertTrue(old["c"].exists())
            self.assertTrue(mine.exists())  # the person's own file stays
            self.assertFalse(old["b"].parent.exists())
            now = [(m.key, e[1], m.new) for m, e in zip(moves, entries)]
            self.assertEqual(filing.plan(root, now), [])
            filing.carry_out(root, filing.back(done), lambda _: None)
            for key, path in old.items():
                self.assertEqual(path.read_text(), key)

    def test_printed_page(self):
        """The citation needs the number in print, not the place in a file."""

        def text(first, n, more=""):
            """Make the text of a PDF."""
            return "\f".join(
                f"Smit 2016 {more}\nIn 3 plots\n{first + i}\n"
                for i in range(n)
            )

        self.assertEqual(page_numbers.printed(text(1064, 12), 3), "1066")
        # Ten pages without a number come before page 1.
        thesis = "Contents\f" * 10 + text(1, 40)
        self.assertEqual(page_numbers.printed(thesis, 26), "16")
        self.assertEqual(page_numbers.printed("No\fnumber\fhere", 2), "")
        plain = "a\fb\fc\f"
        self.assertEqual(page_numbers.printed(plain, 2, "135-137"), "136")
        self.assertEqual(page_numbers.printed(plain, 2, "135-150"), "")

    def test_second_hand(self):
        """A passage about someone else's study is recognised."""
        own = {
            "author": [{"family": "de Swardt"}],
            "issued": {"date-parts": [[2016]]},
        }
        for text, names in (
            ("Clark et al. (2005) showed", ["Clark et al. 2005"]),
            (
                "so (Smit, 2001; Nel & Botha 1999)",
                ["Smit 2001", "Nel & Botha 1999"],
            ),
            ("as van Wyk (2003) says", ["van Wyk 2003"]),
            ("de Swardt (2016) counted", []),
            ("in June (2005) and Table 3", []),
        ):
            self.assertEqual(projects.second_hand(text, own), names, text)

    def test_word_file(self):
        """The document has real headings, italics and safe letters."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.docx"
            word_file.write(
                path,
                "<h1>A &amp; B</h1><p>x &lt; y<br><i>Koedoe</i>, 3</p>"
                '<p><span style="font-style:italic">z</span></p>',
            )
            with zipfile.ZipFile(path) as z:
                self.assertIsNone(z.testzip())
                xml = z.read("word/document.xml").decode("utf-8")
            self.assertIn("A & B", documents.read_text(path))
        ElementTree.fromstring(xml)
        self.assertIn('w:val="Heading1"', xml)
        self.assertEqual(xml.count("<w:i/>"), 2)
        self.assertIn("x &lt; y", xml)

    def test_update(self):
        """Only a newer package from the app's own page is offered."""
        home = "https://github.com/JannieLombardSA/oxpecker/releases/download/"

        def answer(version, address):
            """Return a stand-in for GitHub."""
            facts = {"version": version, "sha256": "ab", "address": address}
            return lambda _: facts

        file = f"a{update.KIND}"
        self.assertIsNone(update.look(answer("0.9.0", home + file)))
        got = update.look(answer("99.10.0", home + file))
        self.assertEqual((got.version, got.checksum), ("99.10.0", "ab"))
        for bad in (f"https://bad.example/{file}", home + "a.txt"):
            with self.assertRaises(NetError):
                update.look(answer("99.0.0", bad))

        def missing(_):
            """There is no package for this system yet."""
            raise NotFound("404")

        self.assertIsNone(update.look(missing))

    def test_newest_file(self):
        """The file in a release fits what installed copies expect."""
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder) / f"copris_99.0.0{update.KIND}"
            package.write_bytes(b"package")
            log = "## 99.0.0\n\n### Added\n\n- A.\n\n## 98.0.0\n\n- B.\n"
            facts = newest.describe(package, "linux", "99.0.0", log)
        got = update.look(lambda _: facts)
        self.assertEqual(got.version, "99.0.0")
        self.assertEqual(got.notes, "### Added\n\n- A.")
        self.assertEqual(len(got.checksum), 64)
        self.assertEqual(got.size, len(b"package"))

    def test_update_far(self):
        """What apt says about its progress is understood."""
        for line, percent in (
            ("pmstatus:copris:40.0000:Installing copris", 40),
            ("pmstatus:libc6:amd64:66.6667:Preparing", 66),
            ("Reading package lists...", 0),
        ):
            self.assertEqual(update._percent(line), percent)

    def test_ollama_choice(self):
        """A good model of a fitting size is chosen, tiny ones never."""
        pick = ollama.choose
        self.assertEqual(pick(["qwen3:0.6b", "qwen3:4b"]), "qwen3:4b")
        self.assertEqual(pick(["qwen3:4b", "qwen3.5:9b"]), "qwen3.5:9b")
        self.assertEqual(pick(["nomic-embed-text:latest", "qwen3:0.6b"]), "")

    def test_imports(self):
        """RIS, BibTeX and Scopus CSV give the same paper."""
        files = {
            "a.ris": "TY  - JOUR\nAU  - Smith, John\nAU  - Van Wyk, P.\nTI  - Black rhino diet\nPY  - 2016/05/01\nJO  - Koedoe\nDO  - 10.1/X\nER  - \n",
            "a.bib": '@article{k1,\n  title = {Black {Rhino} diet},\n  author = {Smith, John and Van Wyk, P.},\n  year = 2016,\n  journal = "Koedoe",\n  doi = {10.1234/x}\n}\n',
            "a.csv": '\ufeffAuthors,Title,Year,Source title,DOI\n"Smith J.; Van Wyk P.",Black rhino diet,2016,Koedoe,10.1234/x\n',
        }
        with tempfile.TemporaryDirectory() as d:
            for name, text in files.items():
                path = Path(d) / name
                path.write_text(text, "utf-8")
                (p,) = imports.read(path, "Scopus")
                self.assertEqual(
                    (
                        p["title"].lower(),
                        p["year"],
                        p["journal"],
                        len(p["authors"]),
                    ),
                    ("black rhino diet", 2016, "Koedoe", 2),
                    name,
                )
                self.assertEqual(p["sources"], ["Scopus"])
            (Path(d) / "b.ris").write_text("nothing")
            with self.assertRaises(ValueError):
                imports.read(Path(d) / "b.ris", "x")


RHINO = tp.parse("Black Rhino ecology")


class Review(unittest.TestCase):
    """Finding papers and scoring them."""

    def test_topics(self):
        self.assertEqual(
            RHINO[0], [["black rhino", "black rhinoceros", "Diceros bicornis"]]
        )
        self.assertIn("habitat", RHINO[1])
        self.assertEqual(
            tp.parse("lions predation in fenced reserves")[0][0][0], "lion"
        )
        self.assertEqual(
            tp.parse("African wild dogs diet")[0],
            [["wild dog", "painted dog", "Lycaon pictus"]],
        )
        self.assertEqual(
            tp.parse("habitat management"), ([["habitat"], ["management"]], [])
        )
        self.assertEqual(tp.parse("the of"), ([], []))
        self.assertEqual(tp.from_text(*tp.to_text(*RHINO)), RHINO)
        self.assertEqual(
            tp.query([["a b", "c"], ["d"]], ["e"]),
            '("a b" OR "c") AND ("d") AND ("e")',
        )

    def test_word_forms(self):
        for name, yes, no in (
            ("browse", ["browsing", "browser", "browse"], ["brow"]),
            ("ecology", ["ecological", "ecology"], ["economy"]),
            (
                "black rhinoceros",
                ["black rhinoceroses", "Black\u2010rhinoceros"],
                ["black bear"],
            ),
            (
                "lion",
                ["lions", "African lion"],
                ["mountain lion", "sea lions", "million", "lionfish"],
            ),
            ("fire", ["fires"], ["first", "firm"]),
            ("diet", ["dietary"], ["die"]),
        ):
            for w in yes:
                self.assertTrue(tp.pattern(name).search(w), (name, w))
            for w in no:
                self.assertFalse(tp.pattern(name).search(w), (name, w))

    def test_groups_on_real_titles(self):
        def go(title, abstract=""):
            return review.score(title, abstract, *RHINO)[:2]

        self.assertEqual(
            go(
                "Ranging behaviour and habitat usage in black rhinoceros, Diceros bicornis, in a Kenyan sanctuary"
            )[1],
            "direct",
        )
        full = go(
            "Seasonal variation in the feeding ecology of black rhinoceros",
            "Black rhino diet. Black rhino habitat. Black rhinos browse. Population density.",
        )
        self.assertEqual(full, (100, "direct"))
        sick = go(
            "Coccidioidomycosis in a Black Rhinoceros (Diceros bicornis)",
            "A black rhinoceros died of a fungus.",
        )
        self.assertEqual(sick[1], "indirect")
        self.assertLessEqual(sick[0], 50)
        self.assertEqual(
            go("THE BLACK RHINOCEROS (DICEROS BICORNIS L.)")[1], "unclear"
        )
        self.assertEqual(
            go(
                "Elephant damage to trees",
                "Habitat and diet of elephants and population density.",
            ),
            (5, "indirect"),
        )
        self.assertEqual(
            go("Giraffe browse", "Black rhino is mentioned once.")[1],
            "indirect",
        )

    def test_scores_stay_in_range_and_add_up(self):
        for subjects, aspects in (
            RHINO,
            tp.parse("lion predation"),
            tp.parse("lion giraffe diet"),
        ):
            for t in (
                "",
                "lion",
                "Lion predation on giraffe diet",
                "black rhino ecology habitat",
            ):
                for a in ("", "lion giraffe predation diet food " * 9):
                    n, g, why = review.score(t, a, subjects, aspects)
                    self.assertTrue(0 <= n <= 100 and why)

    ZEN = {
        "id": 7,
        "metadata": {
            "title": "Black rhino habitat",
            "doi": "10.1/0",
            "publication_date": "2017-04-30",
            "access_right": "open",
            "description": "<p>Smith, A. (2017): Black rhino habitat. Journal 3: 1-5</p>",
            "creators": [{"name": "Stringer, Andrew P."}],
            "resource_type": {"subtype": "article"},
            "journal": {"title": "J", "volume": "3", "pages": "1-5"},
        },
        "files": [
            {
                "key": "source.pdf",
                "links": {"self": "https://zenodo.org/f.pdf"},
            }
        ],
        "links": {"self_html": "https://zenodo.org/records/7"},
    }

    ZEN = {
        "id": 7,
        "metadata": {
            "title": "Black rhino habitat",
            "doi": "10.1/0",
            "publication_date": "2017-04-30",
            "access_right": "open",
            "description": "<p>Smith, A. (2017): Black rhino habitat. Journal 3: 1-5</p>",
            "creators": [{"name": "Stringer, Andrew P."}],
            "resource_type": {"subtype": "article"},
            "journal": {"title": "J", "volume": "3", "pages": "1-5"},
        },
        "files": [
            {
                "key": "source.pdf",
                "links": {"self": "https://zenodo.org/f.pdf"},
            }
        ],
        "links": {"self_html": "https://zenodo.org/records/7"},
    }

    def answers(self, asked, broken=()):
        w = {
            **WORK,
            "display_name": "Black rhino habitat",
            "open_access": {"is_oa": True},
            "best_oa_location": {"pdf_url": "https://x/a.pdf"},
            "locations": [
                {"is_oa": True, "pdf_url": "https://x/a.pdf"},
                {"is_oa": False, "pdf_url": "https://x/closed.pdf"},
            ],
        }

        def fetch(url, email=""):
            asked.append(url)
            if any(b in url for b in broken):
                raise NetError("down")
            if "zenodo" in url:
                return {"hits": {"total": 1, "hits": [self.ZEN]}}
            return {
                "meta": {"count": 5000},
                "results": [
                    {
                        **w,
                        "id": f"W{i}",
                        "doi": f"https://doi.org/10.1/{i % 60}",
                        "display_name": f"Black rhino habitat {i % 60 or ''}".strip(),
                    }
                    for i in range(100)
                ],
            }

        return Sources(fetch=fetch)

    def run_plan(self, sources, full=False):
        """Run a whole search and return it."""
        run = review.Search(sources, *RHINO, 1950)
        for step in run.full_plan(300) if full else run.quick_plan(2):
            run.ask(*step)
        return run

    def test_search_merges_and_pages(self):
        """Doubles are merged and every free copy is kept."""
        asked = []
        run = self.run_plan(self.answers(asked))
        papers = run.results()
        self.assertEqual((len(papers), len(asked)), (60, 7))
        both = next(p for p in papers if p["doi"] == "10.1/0")
        self.assertEqual(
            (both["sources"], both["pdfs"]),
            (
                ["OpenAlex", "Zenodo"],
                ["https://x/a.pdf", "https://zenodo.org/f.pdf"],
            ),
        )
        self.assertIn("5 000", run.note())
        self.assertIn(
            "AU  - van Wilgen, Brian W.",
            review.ris([{**papers[0], "authors": ["Brian W. van Wilgen"]}]),
        )

    def test_one_source_down_is_said_out_loud(self):
        """A source that does not answer is never hidden."""
        run = self.run_plan(self.answers([], ["openalex"]))
        self.assertEqual(len(run.results()), 1)
        self.assertIn("Not everything", run.note())
        run = self.run_plan(self.answers([], ["http"]))
        with self.assertRaises(NetError):
            run.check_reached()

    def test_author_names(self):
        """A name is taken out of the topic, however it is written."""
        for text, name, rest in (
            (
                "R.H. Westfall Plant number scale",
                "R.H. Westfall",
                "Plant number scale",
            ),
            (
                "plant number scale r.h. westfall",
                "R.H. Westfall",
                "plant number scale",
            ),
            (
                "Westfall, R.H. 1988 plant number scale",
                "R.H. Westfall",
                "plant number scale",
            ),
            (
                "RH Westfall plant number scale",
                "R.H. Westfall",
                "plant number scale",
            ),
            (
                "C. van der Waal bush clearing",
                "C. van der Waal",
                "bush clearing",
            ),
            ("black rhino diet", "None", "black rhino diet"),
        ):
            with self.subTest(text):
                got, left = author.split(text)
                self.assertEqual(
                    (str(got), " ".join(left.split())), (name, rest)
                )
        self.assertFalse(author.is_sure("GPS Collar data"))
        him = author.read("R.H. Westfall")
        for name, his in (
            ("Robert H. Westfall", True),
            ("Westfall, R.", True),
            ("Westfall RH", True),
            ("Robert D. Westfall", False),
            ("Rachel Emma Westfall", False),
            ("R. H. Westfallen", False),
        ):
            self.assertEqual(him.wrote([name]), his, name)
        self.assertEqual(author.read("Robert Westfall").initials, "R")

    def test_search_by_author(self):
        """Papers by the author come first, and loose words do not come."""
        his = "THE PLANT NUMBER SCALE - AN IMPROVED METHOD"
        users = "Belt transects and the plant number scale"
        junk = "Number of herbivores and plant volatiles at landscape scale"
        asked = []

        def record(i, title, name):
            """Return an OpenAlex record."""
            person = {"display_name": name}
            return {
                **WORK,
                "id": f"W{i}",
                "doi": f"https://doi.org/10.1/{i}",
                "display_name": title,
                "abstract_inverted_index": None,
                "authorships": [{"author": person, "raw_author_name": name}],
            }

        def fetch(url, email=""):
            """Answer like the databases."""
            asked.append(url)
            if "zenodo" in url:
                return {"hits": {"total": 0, "hits": []}}
            if "/authors" in url:
                names = ("R. H. Westfall", "Robert D. Westfall")
                return {
                    "results": [
                        {"id": f"https://openalex.org/A{i}", "display_name": n}
                        for i, n in enumerate(names)
                    ]
                }
            found = [record(1, his, "R. H. Westfall")]
            if "author" in url.split("select")[0]:
                found.append(record(4, junk, "Robert D. Westfall"))
            else:
                found += [
                    record(10 + i, f"{users} {i}", "A. Other")
                    for i in range(5)
                ]
                if "plant+number+scale" not in url:
                    found.append(record(3, junk, "B. Else"))
            return {"meta": {"count": len(found)}, "results": found}

        writer, rest = author.split("R.H. Westfall Plant number scale")
        run = review.Search(
            Sources(fetch=fetch), *tp.parse(rest), 1950, writer
        )
        for step in run.author_plan():
            run.ask(*step)
        got = run.results()
        self.assertEqual(len(got), 6)
        self.assertEqual(got[0]["title"], his)
        self.assertEqual((got[0]["percent"], got[0]["group"]), (100, "direct"))
        self.assertLess(got[1]["percent"], 61)
        self.assertIn("authorships.author.id:A0&", asked[1])
        self.assertIn("This is R. H. Westfall.", run.note())
        self.assertIn("1 is by R.H. Westfall", run.note())
        run = review.Search(Sources(fetch=fetch), *tp.parse(rest), 1950)
        for step in run.quick_plan(1):
            run.ask(*step)
        self.assertNotIn(junk, [p["title"] for p in run.results()])
        self.assertEqual(run.loose, 1)

    def test_separate_words_are_not_hidden(self):
        """Papers stay if the words are separate and all of them are there."""
        subjects, _ = tp.parse("lead poisoning raptor")
        run = review.Search(None, subjects, [])
        for title, abstract in (
            ("Lead poisoning of raptor chicks", "A"),
            ("Raptor lead poisoning", "B"),
            ("Poisoning in raptor nests by lead", "C"),
            ("Lead in raptor poisoning", "D"),
            ("Poisoning, raptor and lead", "E"),
            (
                "Ammunition in the food of birds of prey such as the raptor",
                "It was full of lead. In one year it caused poisoning.",
            ),
            ("Lead and people", "Nothing about birds."),
            ("The raptor, and what is known of its poisoning", ""),
        ):
            work = {"id": title, "display_name": title}
            if abstract:
                work["abstract_inverted_index"] = {
                    word: [i] for i, word in enumerate(abstract.split())
                }
            run.pile.add(review.scored(work, subjects, []))
        self.assertFalse(run.is_term())
        titles = [p["title"] for p in run.results()]
        self.assertEqual(len(titles), 7)
        self.assertNotIn("Lead and people", titles)

    def test_terms_beat_loose_words(self):
        """Plant number scale is one thing, not three words."""
        subjects, aspects = tp.parse("Plant Number Scale")
        self.assertEqual(
            review.as_phrase(subjects),
            ("plant number scale", [["plant number scale"]]),
        )
        self.assertEqual(review.as_phrase(RHINO[0])[0], "")
        good = [
            "THE PLANT NUMBER SCALE: AN IMPROVED METHOD",
            "Cover determination using the Plant Number Scale classes",
        ]
        odd = "The effect of the number of wind turbines in a micro-scale power plant"

        def papers(titles):
            """Make papers with these titles."""
            return [
                review.scored(
                    {**WORK, "id": t, "display_name": t}, subjects, aspects
                )
                for t in titles
            ]

        inside = {
            **papers(["Belt transects using BECVOL-3"])[0],
            "inside": True,
        }
        got = review.ordered(
            papers([odd] + good) + [inside], "plant number scale"
        )
        self.assertEqual(
            [p["group"] for p in got],
            ["direct", "direct", "indirect", "indirect"],
        )
        self.assertEqual(
            (got[2]["title"], got[2]["percent"]), (inside["title"], 45)
        )

    def test_zenodo_record(self):
        """An upload without a journal is labelled."""
        p = review.basic_paper(zenodo.to_work(self.ZEN))
        self.assertEqual(
            (p["authors"], p["abstract"], p["year"], p["first"], p["status"]),
            (["Andrew P. Stringer"], "", 2017, "1", ""),
        )
        own = {
            **self.ZEN,
            "metadata": {
                **self.ZEN["metadata"],
                "doi": "10.5281/zenodo.7",
                "journal": None,
                "access_right": "restricted",
            },
        }
        q = review.basic_paper(zenodo.to_work(own))
        self.assertEqual(
            (q["status"], q["pdfs"], q["free"]), ("own_upload", [], False)
        )

    def test_download(self):
        """Blocked sites and web pages are not saved as papers."""
        work = {
            **WORK,
            "authorships": [{"author": {"display_name": "J. O'Brien"}}],
        }
        p = {
            **review.basic_paper(work),
            "free": True,
            "pdfs": [
                "https://doi.org/blocked",
                "https://doi.org/page",
                "https://doi.org/good",
            ],
        }

        def get(url, email=""):
            """Answer like three different websites."""
            if "blocked" in url:
                raise NetError("403")
            return (
                b"<html>log in</html>"
                if "page" in url
                else b"%PDF-1.4 not real"
            )

        with tempfile.TemporaryDirectory() as d:
            path, outcome, _ = download.fetch(p, d, Sources(), get)
            self.assertEqual(
                (Path(path).name, outcome),
                ("OBrien_2017_A-lion-paper.pdf", "scan"),
            )
            for pdfs, free, want in (
                (["https://doi.org/page"], True, "refused"),
                ([], True, "no_pdf"),
                ([], False, "not_free"),
            ):
                q = {**p, "pdfs": pdfs, "free": free, "title": "Other"}
                self.assertEqual(
                    download.fetch(q, d, Sources(), get)[:2], ("", want)
                )
            self.assertEqual(len(list(Path(d).rglob("*.*"))), 1)

    def test_passages(self):
        """Sentences are copied word for word, with their page."""
        text = (
            "Title page about black rhinos.\n\fBlack rhinos in the reserve preferred browse of 12 species (Smith et al. 2004) in their dry-season habi-\ntat. "
            "The weather was fine and nothing else of note happened there.\n\fReferences\nBlack rhinoceros habitat was found to be selected by density in 1999 by several others."
        )
        self.assertEqual(
            passages.pick(text, *RHINO),
            [
                (
                    2,
                    "Black rhinos in the reserve preferred browse of 12 species (Smith et al. 2004) in their dry-season habitat.",
                )
            ],
        )


class Safe(unittest.TestCase):
    """Only science websites, and only articles and theses."""

    def test_websites(self):
        """Look-alikes and lapsed names are refused."""
        for good in (
            "https://onlinelibrary.wiley.com/doi/x",
            "https://repository.up.ac.za/h/1",
            "http://hdl.handle.net/1/2",
            "https://doi.org/10.1/x",
            "https://www.tandfonline.com/x",
            "https://www.uni-bonn.de/x",
            "https://library.colostate.edu",
        ):
            self.assertTrue(websites.known(good), good)
        for bad in (
            "https://profiles.eewoww.com/KetoBreads/",
            "https://notwiley.com",
            "https://wiley.com.evil.ru/x",
            "https://edu.evil.com",
            "javascript:alert(1)",
            "file:///etc/passwd",
            "",
            "https://wiley.com@evil.com/",
            "https://google.com",
            "https://foo.ac",
        ):
            self.assertFalse(websites.known(bad), bad)
        websites.trust("https://www.mine.co.za/a\nkoedoe2.org")
        self.assertTrue(websites.known("https://mine.co.za/b"))
        websites.trust("")
        self.assertFalse(websites.known("https://mine.co.za/b"))

    def test_what_counts(self):
        """Preprints, data, copies of journals and loose web pages do not."""
        place = WORK["primary_location"]

        def work(**more):
            """Return a work that differs in some parts."""
            return {**WORK, **more}

        def source(**more):
            """Return a work in another place."""
            return work(
                primary_location={
                    **place,
                    "source": {**place["source"], **more},
                }
            )

        self.assertTrue(review.accepted(WORK))
        self.assertTrue(review.accepted(source(type="conference")))
        self.assertTrue(
            review.accepted(work(type="dissertation", primary_location=None))
        )
        bad = [
            work(type=t)
            for t in (
                "preprint",
                "dataset",
                "report",
                "book",
                "other",
                "paratext",
            )
        ]
        bad += [source(type="repository"), source(is_suspected_hijacked=True)]
        bad.append(
            work(
                doi=None,
                primary_location={
                    **place,
                    "landing_page_url": "https://profiles.eewoww.com/1",
                },
            )
        )
        for w in bad:
            self.assertFalse(review.accepted(w), w)


class AiRecord(unittest.TestCase):
    """The record of what AI was used for."""

    def test_older_library(self):
        """What was kept before there was a record is taken over once."""
        with tempfile.TemporaryDirectory() as folder:
            s = Store(folder)
            s.db.execute("DROP TABLE ai_uses")
            s.save_summary("a", {"parts": {"about": []}, "when": "2026-12-30"})
            s.save_talk(
                "a",
                [
                    {"question": "By the model?", "said": "Yes"},
                    {"question": "From the paper?", "points": [1], "near": 1},
                    {"question": "Only a term", "terms": [1], "text": "x"},
                ],
            )
            s.db.close()
            for _ in range(2):  # opened again, nothing is added
                s = Store(folder)
                uses = s.ai.uses({"a": "A title"})
                self.assertEqual(len(uses), 2)
                s.db.close()
        self.assertEqual({u[1] for u in uses}, {"A title"})
        self.assertIn("By the model?", uses[0][4])

    def test_only_these_papers(self):
        """A review shows only the uses for its own papers."""
        with tempfile.TemporaryDirectory() as folder:
            s = Store(folder)
            s.ai.add("a", "A title", ai_log.QUESTION, "qwen", "One\nline?")
            s.ai.add("b", "Another", ai_log.COPIED, "qwen")
            self.assertEqual(len(s.ai.uses()), 2)
            (use,) = s.ai.uses({"a": ""})
            self.assertEqual(
                use[1:], ("A title", "Question answered", "qwen", "One line?")
            )
            s.db.close()


class Library(unittest.TestCase):
    """What the app remembers."""

    def test_checking_does_not_fill_the_library(self):
        """Only the person puts papers in the library."""
        with tempfile.TemporaryDirectory() as d:
            s, p = Store(d), review.basic_paper(WORK)
            s.save_report(p, checker.check(fake()[0], "10.1/x"), "text")
            self.assertEqual(
                (s.library(), s.full_text("10.1/x")), ([], "text")
            )
            s.keep(p)
            s.save_judgement("10.1/x", {"decision": "Use"})
            (e,) = s.library()
            self.assertEqual(
                (e.paper["title"], e.judgement["decision"], e.report.verdict),
                ("A lion paper", "Use", say("verdict.clean")),
            )
            s.take_out("10.1/x")
            self.assertEqual(s.library(), [])
            self.assertEqual(s.entry("10.1/x").judgement["decision"], "Use")
            s.save_settings(email="a@b.c")
            self.assertEqual(Store(d).settings["email"], "a@b.c")
            if not WINDOWS:  # which has no such permissions
                mode = s.settings_file.stat().st_mode
                self.assertEqual(mode & 0o777, 0o600)

    def test_old_library_opens_and_asks(self):
        """A library of an older version keeps its papers until asked."""
        with tempfile.TemporaryDirectory() as d:
            db = sqlite3.connect(Path(d) / "library.db")
            db.execute(
                "CREATE TABLE papers (key TEXT PRIMARY KEY, checked TEXT, report TEXT, appraisal TEXT DEFAULT '{}', full_text TEXT DEFAULT '', pdf TEXT DEFAULT '')"
            )
            db.execute(
                'INSERT INTO papers(key, report) VALUES(\'k\', \'{"title": "Old", "authors": "A, B", "findings": []}\')'
            )
            db.commit()
            db.close()
            s = Store(d)
            self.assertEqual(
                (s.old_count(), s.library()[0].paper["authors"]),
                (1, ["A", "B"]),
            )
            s.settle_old(False)
            self.assertEqual(
                (s.old_count(), s.library(), s.entry("k").paper["title"]),
                (0, [], "Old"),
            )


PAPER = """Bush clearing and grass
Abstract
Bush encroachment is a problem in savanna. We aimed to test whether bush clearing increases grass cover on a game ranch.
Methods
We measured grass cover in 24 plots on cleared and uncleared land during three seasons in Limpopo.
\fResults
Grass cover was 41.5 % on cleared plots and 28 % on uncleared plots, and this difference was significant.
There was no effect of clearing on the number of grass species that we recorded in the plots.
Discussion
Our results suggest that clearing increases grass cover, but the study lasted only three years.
We recommend follow-up control, because the bushes started to grow back after two seasons.
References
Smith found that grass cover increased on all of the cleared plots in 1999.
"""


class Writer:
    """A stand-in for the model that writes what it is told to."""

    def __init__(self, text):
        """Choose its answer.

        Arguments:
        text -- what it answers to everything
        """
        self.text, self.read = text, []

    def ask(self, rules, task, afresh=False, told=None, stopped=None):
        """Remember the task and answer."""
        self.read.append(task)
        return self.text


class SearchString(unittest.TestCase):
    """Search strings of other databases."""

    def test_reading(self):
        """What it means is kept, and what can't be done is said."""
        for text, want, n_notes in (
            (
                "TS=((bush NEAR/3 encroach*) AND (savanna* OR rangeland) "
                "NOT Australia)",
                [["bush"], ["encroach"], ["savanna", "rangeland"]],
                2,
            ),
            ("rhino[tiab] AND diet[tiab]", [["rhino"], ["diet"]], 0),
            ("(a AND b) OR c", [["a", "c"], ["b", "c"]], 0),
            ("a AND b OR c", [["a", "c"], ["b", "c"]], 1),
            (
                "\u201cbush clearing\u201d OR thin*",
                [["bush clearing", "thin"]],
                0,
            ),
            ("behavio?r", [["behavior"]], 1),
        ):
            got = search_string.read(text)
            self.assertEqual((got.subjects, len(got.notes)), (want, n_notes))
        for text in ("", "(a OR b", "a AND", "a)", "NOT a"):
            with self.assertRaises(ValueError):
                search_string.read(text)

    def test_there_and_back(self):
        """A string that was written reads as the same search."""
        must, side = "black rhino, Diceros bicornis; savanna", "diet, browse"
        for database in ("scopus", "wos", ""):
            text = search_string.write(must, side, database)
            self.assertEqual(
                search_string.read(text).subjects,
                [
                    ["black rhino", "Diceros bicornis"],
                    ["savanna"],
                    ["diet", "browse"],
                ],
            )


class Summary(unittest.TestCase):
    """The summary and the explanations."""

    def test_quick_is_word_for_word(self):
        """Every key sentence stands in the paper, in the right place."""
        found = summary.sentences(PAPER)
        got = summary.quick(found)
        flat = " ".join(PAPER.split())
        for part in summary.PARTS:
            self.assertTrue(got[part], part)
            self.assertTrue(all(p.text in flat for p in got[part]))
        self.assertIn("We aimed", got["about"][0].text)
        self.assertIn("24 plots", got["did"][0].text)
        self.assertIn("41.5", got["found"][0].text)
        self.assertEqual(got["found"][0].sources[0].page, 2)
        self.assertNotIn("1999", " ".join(s.text for s in found))
        text = "Introduction\nGrass cover increased significantly after fire in Kruger (Smith 2004), as many expected."
        self.assertEqual(summary.quick(summary.sentences(text))["found"], [])

    def test_lies_are_caught(self):
        """A wrong number, another topic and the opposite are dropped."""
        found = summary.sentences(PAPER)
        true = "Cleared plots had 41.5 % grass cover, against 28 % on uncleared plots."
        liar = Writer(
            f"{true} Grass cover was 65 % on cleared plots. "
            "Elephants destroyed most marula trees near water.\n\n"
            "Clearing had a significant effect on the number of grass species."
        )
        good, dropped = writing.summarise(liar, found, "found")
        self.assertEqual(([p.text for p in good], dropped), ([true], 3))
        self.assertEqual(good[0].sources[0].page, 2)
        nothing = writing.answer(Writer("NOT IN THE PAPER"), found, "Rain?")
        self.assertEqual(nothing[:2], ([], 0))

    def test_sums_and_short_words(self):
        """A plain sum is allowed, and "vs." does not end a sentence."""
        found = summary.sentences(
            "Results\n\nFour people in the control group and eight people in "
            "the app group stopped early. Rhinos ate more shrubs (58.9 % vs. "
            "48.5 %) without elephants."
        )
        model = Writer(
            "Four people in the control group and eight in the app group "
            "stopped early. This means 12 people stopped early. In all 31 "
            "people stopped early. This paper warns that rhinos ate more "
            "shrubs (58.9 % vs. 48.5 %) without elephants."
        )
        points, dropped, _ = writing.answer(model, found, "Who stopped?")
        self.assertEqual((len(points), dropped), (3, 1))
        self.assertIn("12 people", points[1].text)
        self.assertEqual(
            points[2].text,
            "Rhinos ate more shrubs (58.9 % vs. 48.5 %) without elephants.",
        )

    def test_conclusions_are_the_papers(self):
        """The model may not add its own, and true findings stay."""
        found = summary.sentences(
            "Results\n\nControl plots had greater tree height and a greater "
            "canopy area of shrubs than thinned plots. Thinning gave a "
            "significant reduction in tree height and canopy area. The "
            "number of black-thorn shrubs was greater by 21.7 % in plots "
            "with aftercare."
        )
        model = Writer(
            "Thinned plots had lower tree height and smaller canopy area. "
            "Black-thorn shrubs increased by 21.7 % with aftercare, meaning "
            "the treatment successfully stopped regrowth everywhere."
        )
        points, dropped, _ = writing.answer(model, found, "Does it work?")
        self.assertEqual(
            ([p.text for p in points], dropped),
            (
                [
                    "Thinned plots had lower tree height and smaller canopy "
                    "area.",
                    "Black-thorn shrubs increased by 21.7 % with aftercare.",
                ],
                0,
            ),
        )

    def test_silence_is_an_answer(self):
        """The model may say that the paper is silent about something."""
        found = summary.sentences(PAPER)
        text = "The paper does not mention any costs."
        points, dropped, _ = writing.answer(Writer(text), found, "Costs?")
        self.assertEqual(([p.text for p in points], dropped), ([text], 0))
        self.assertEqual(points[0].sources, [])

    def test_numbers_stay_with_their_group(self):
        """A number of the one group is not given to the other."""
        found = summary.sentences(
            "Results\n\nIn the absence of elephant, rhinoceros increased "
            "their use of woody shrubs (58.9 % vs. 48.5 %) and decreased "
            "their use of forbs (11.3 % vs. 19.9 %). Where elephant were "
            "present, grasses (20.8 %) were abundant in the diet."
        )
        rest = "rhinoceros increased woody shrubs from 48.5 % to 58.9 %."
        for side, kept in (("presence", 0), ("absence", 1)):
            for text, more in (
                (f"In the {side} of elephant, {rest}", 0),
                (f"The {side} of elephant changed the diet. R{rest[1:]}", 1),
            ):
                points, dropped, _ = writing.answer(
                    Writer(text), found, "Do elephants matter?"
                )
                numbers = [p for p in points if "58.9" in p.text]
                self.assertEqual((len(numbers), dropped), (kept, 1 - kept))
                self.assertEqual(len(points), kept + more)

    def test_long_paper(self):
        """Of a long paper the model reads the parts that matter."""
        filler = "The plots were visited every month by the same two people."
        many = [
            summary.Sentence(i, 1, "did", f"{filler} Visit {i} was in spring.")
            for i in range(1, 400)
        ]
        key = "Transect length is thirty times the mean crown diameter."
        many[300] = summary.Sentence(301, 7, "did", key)
        model = Writer(key)
        points, _, _ = writing.answer(model, many, "How long is a transect?")
        self.assertIn(key, model.read[0])
        self.assertLess(len(model.read[0]), writing.ROOM + 1500)
        self.assertEqual(points[0].sources[0].page, 7)

    def test_questions(self):
        """Without a model the closest sentences are given."""
        found = summary.sentences(PAPER)
        _, _, points = writing.answer(
            None, found, "How many plots were measured?"
        )
        self.assertIn("24 plots", " ".join(p.text for p in points))
        self.assertEqual(writing.answer(None, found, "zzz")[2], [])

    def test_answers_read_well(self):
        """Attribution and a needless "Yes" go, and numbers are understood."""
        for text, question, want in (
            ("The authors say that grass grew.", "", "Grass grew."),
            ("According to the study, grass grew.", "", "Grass grew."),
            (
                "Yes, the length is 30D.",
                "How long is it?",
                "The length is 30D.",
            ),
            ("Yes, you can.", "Can I use it?", "Yes, you can."),
            ("The authors suggest more.", "", "The authors suggest more."),
        ):
            self.assertEqual(summary.direct(text, question), want)
        found = [
            summary.Sentence(1, 1, "did", "Cover below 0,1 % was left out."),
            summary.Sentence(2, 1, "did", "Five stands had 1 350 trees."),
        ]
        for text, n in (
            ("Cover below 0.1 % was left out.", 1),
            ("The 5 stands had 1350 trees.", 2),
        ):
            self.assertEqual(writing.trace(text, found)[0].number, n)
        self.assertIsNone(writing.trace("6 stands had trees.", found))

    def test_practical_question(self):
        """A question in everyday words reaches the model with the paper."""
        lines = [
            "We compared the fixed transect (FBT) with the variable one (VBT).",
            "The VBT gave lower estimates of density than the FBT did.",
            "There was no difference between the two in plant volume at all.",
            "The VBT arguably gives a more realistic density in open savanna.",
        ]
        found = [
            summary.Sentence(i, 1, part, text)
            for i, (part, text) in enumerate(
                zip(("about", "found", "found", "said"), lines), 1
            )
        ]
        model = Writer(
            "Yes, the VBT is arguably more realistic in open savanna. "
            "The FBT gave higher estimates of density than the VBT.\n\n"
            "Both gave the same plant volume. "
            "The FBT gave lower estimates of density than the VBT."
        )
        points, dropped, near = writing.answer(
            model, found, "So what did they find. Can I use the vbt or not?"
        )
        for line in lines:
            self.assertIn(line, model.read[0])
        self.assertEqual([p.opens for p in points], [True, False, True])
        self.assertEqual((len(points), dropped), (3, 1))
        self.assertIn(lines[3], [p.text for p in near])

    def test_explaining(self):
        """Terms are found as words of their own."""

        def titles(text):
            """Return the titles of what was found."""
            return [e["title"].split(" (")[0] for e in explain.lookup(text)]

        self.assertEqual(
            titles("a one-way ANOVA (F = 4.1, p = 0.02)")[:2],
            ["ANOVA", "p-value"],
        )
        self.assertEqual(
            titles("GLMMs with lion as a random effect"), ["Mixed model"]
        )
        self.assertEqual(titles("mean 4.2, SE 0.3"), ["Standard error"])
        self.assertEqual(titles("se vir hom, the grass is green"), [])
        self.assertEqual(titles("the t\u2013test"), ["t-test"])
        self.assertEqual(
            explain.ask(
                Writer("It **compares**\n two groups."), "t-test", "", "T"
            ),
            "It compares two groups.",
        )


class Guided(unittest.TestCase):
    """The guided review, from the question to the report."""

    def setUp(self):
        """Start a review with 100 papers."""
        self.store = GuidedStore(sqlite3.connect(":memory:"))
        self.id = self.store.create("Bush <clearing>")
        self.data = self.store.load(self.id)
        papers = [
            review.basic_paper(
                {
                    **WORK,
                    "id": f"W{i}",
                    "doi": f"10.1/{i}",
                    "display_name": f"Paper {i}",
                }
            )
            for i in range(100)
        ]
        self.assertEqual(self.store.add(self.id, papers), 100)
        self.assertEqual(self.store.add(self.id, papers[:5]), 0)

    def test_steps_open_one_by_one(self):
        """A step opens only when the ones before it are complete."""
        d, r = self.data, []
        self.assertEqual(guided.open_step(d, r), "question")
        self.assertFalse(guided.reachable(d, r, "rules"))
        d["question"] = {
            "who": "savanna grass",
            "what": "bush clearing",
            "versus": "no clearing",
            "measure": "the cover",
        }
        self.assertEqual(
            guided.question_text(d["question"]),
            "What effect does bush clearing have on the cover of savanna grass, compared with no clearing?",
        )
        self.assertEqual(guided.open_step(d, r), "rules")
        before = guided.fingerprint(d)
        d["include"] = "field studies"
        self.assertNotEqual(before, guided.fingerprint(d))

    def test_whole_review(self):
        """The numbers in the report add up, and nothing is claimed falsely."""
        d, s = self.data, self.store
        d.update(
            plan={"when": "now", "code": "abc"},
            known_skip="none",
            include="x",
            search={
                "when": "now",
                "query": "(a)",
                "n": 100,
                "counts": {"OpenAlex": 90, "Zenodo": 20},
                "known_found": 0,
            },
        )
        for i, r in enumerate(s.records(self.id)):
            s.decide(
                self.id,
                r["key"],
                first="keep" if i < 6 else "unsure" if i < 10 else "out",
            )
        d["sample"], d["sample_by"] = (
            guided.sample_keys(s.records(self.id), 1),
            "self",
        )
        self.assertEqual(len(d["sample"]), 50)
        self.assertEqual(
            guided.sample_keys(s.records(self.id), 1), d["sample"]
        )
        for r in s.records(self.id):
            if r["key"] in d["sample"]:
                s.decide(
                    self.id,
                    r["key"],
                    second="out" if r["key"] == d["sample"][0] else r["first"],
                )
        kept = guided.kept(s.records(self.id))
        for i, r in enumerate(kept):
            final = (
                ("in", "")
                if i < 3
                else ("no_copy", "") if i == 3 else ("out", "Wrong place")
            )
            s.decide(self.id, r["key"], final=final[0], final_reason=final[1])
        for r in guided.included(s.records(self.id)):
            s.decide(
                self.id,
                r["key"],
                judge={"overall": "strong", "choice": "good"},
                notes={"result": "=40 %", "page": "7"},
            )
        records = s.records(self.id)
        n = guided.flow(d, records)
        self.assertEqual(n["found"] - n["doubles"], n["sorted"])
        self.assertEqual(n["sorted"] - n["out_first"], n["wanted"])
        self.assertEqual(n["wanted"] - n["no_copy"], n["read"])
        self.assertEqual(n["read"] - n["out_read"], n["included"])
        self.assertEqual((n["included"], n["why"]), (3, {"Wrong place": 6}))
        page = guided_report.report(d, records, s.read_log(self.id))
        self.assertIn("not a full systematic review", page)
        self.assertIn("no AI was used for the papers", page)
        log = [("2026", "assistant", "Claude | 10.1/a | first")] * 2
        use = ("2026", "A title", "Question answered", "qwen3:4b", "Why <x>?")
        page = guided_report.report(d, records, log, [use])
        self.assertIn("(Claude) worked in this review", page)
        self.assertIn("changed it 2 times", page)
        self.assertIn("Why &lt;x&gt;?", page)
        self.assertNotIn("no AI was used for the papers", page)
        page = guided_report.report(d, records, s.read_log(self.id))
        self.assertIn("does not replace a second reviewer", page)
        self.assertIn("Bush &lt;clearing&gt;", page)
        with tempfile.TemporaryDirectory() as folder:
            guided_report.write_tables(folder, d, records, s.read_log(self.id))
            self.assertEqual(len(list(Path(folder).iterdir())), 6)
            self.assertIn(
                "'=40 %",
                (Path(folder) / "papers-in-the-review.csv").read_text(
                    "utf-8-sig"
                ),
            )

    def test_kappa(self):
        """A worked example: 20 both keep, 15 both out, 5 and 10 differ."""
        rows = (
            [("keep", "keep")] * 20
            + [("keep", "out")] * 5
            + [("out", "keep")] * 10
            + [("out", "out")] * 15
        )
        records = [
            {"key": str(i), "first": a, "check": b}
            for i, (a, b) in enumerate(rows)
        ]
        n, percent, kappa, differ = guided.agreement(records)
        self.assertEqual(
            (n, percent, round(kappa, 2), len(differ)), (50, 70, 0.4, 15)
        )
        self.assertIsNone(
            guided.agreement([{"key": "1", "first": "out", "check": "out"}])[2]
        )


class Scoping(unittest.TestCase):
    """The scoping review, and documents from outside the databases."""

    def setUp(self):
        """Start a scoping review."""
        self.store = GuidedStore(sqlite3.connect(":memory:"))
        self.id = self.store.create("Rhino", guided.MAP)
        self.data = self.store.load(self.id)

    @staticmethod
    def paper(title, doi="", year=2010, **more):
        """Make a paper."""
        work = {"display_name": title, "publication_year": year, **more}
        return review.basic_paper(work) | {"doi": doi}

    @staticmethod
    def facts(title, **more):
        """Return what a person types about a document."""
        empty = {"authors": ["J Anderson"], "year": "2018", "publisher": ""}
        return {"title": title, "type": "report", "link": "", **empty, **more}

    def test_old_review(self):
        """A review of an older version stays what it was."""
        old = guided.new_review("Old")
        code = guided.fingerprint(old)
        for new in ("kind", "pcc", "chart", "chart_text", "others", "gaps"):
            old.pop(new)
        self.store.save(self.id, old)
        data = self.store.load(self.id)
        self.assertFalse(guided.is_map(data))
        self.assertIn("judge", guided.steps(data))
        self.assertNotIn("chart", guided.steps(data))
        self.assertEqual(guided.fingerprint(data), code)

    def test_question(self):
        """The three parts become one question."""
        self.data["pcc"] = {
            "population": "black rhino",
            "concept": "suitable habitat",
            "context": "private reserves",
        }
        text = guided.question_text(guided.asked(self.data))
        self.assertTrue(text.startswith("What is known about suitable"), text)
        for part in self.data["pcc"].values():
            self.assertIn(part, text)
        self.assertIn("rhino in private", text)
        self.data["pcc"]["context"] = "on private reserves"
        text = guided.question_text(guided.asked(self.data))
        self.assertIn("rhino on private", text)
        self.data["pcc"]["concept"] = ""
        self.assertEqual(guided.question_text(guided.asked(self.data)), "")

    def test_plan_holds_the_fields(self):
        """Other fields are another plan."""
        codes = {guided.fingerprint(self.data)}
        self.data["chart"] = "Country"
        codes.add(guided.fingerprint(self.data))
        self.data["chart_text"] = "Criteria"
        codes.add(guided.fingerprint(self.data))
        self.assertEqual(len(codes), 3)
        self.assertEqual(
            guided_chart.fields(self.data),
            [guided_chart.design(), "Country", "Criteria"],
        )

    def test_flow_keeps_the_groups_apart(self):
        """What came from a website does not count as a database."""
        d, s = self.data, self.store
        papers = [self.paper(f"Paper {i}", f"10.1/{i}") for i in range(6)]
        s.add(self.id, papers)
        d["search"] = {"when": "", "query": "a", "n": 8, "counts": {"A": 8}}
        d["others"] = [
            {"name": "B", "kind": "website", "when": "", "how": "", "typed": 3}
        ]
        for title in ("Guideline", "Plan"):
            s.add(
                self.id,
                [review.by_hand(self.facts(title), "B")],
                guided.OTHER,
            )
        for r in s.records(self.id):
            s.decide(self.id, r["key"], first="keep", final="in")
        n = guided.flow(d, s.records(self.id))
        inside, outside = (
            n["groups"][g] for g in (guided.DATABASES, guided.OTHER)
        )
        self.assertEqual((inside["found"], inside["doubles"]), (8, 2))
        self.assertEqual((outside["found"], outside["doubles"]), (3, 1))
        self.assertEqual((inside["included"], outside["included"]), (6, 2))
        self.assertEqual((n["found"], n["doubles"], n["included"]), (11, 3, 8))
        self.assertIn("PRISMA 2020", guided_report.report(d, s.records(1), []))

    def test_two_searches(self):
        """All searches that were used count, so no number is below zero."""
        d, s = self.data, self.store
        used = {"when": "", "query": "a", "known": 0, "used": "Yes"}
        d["tries"] = [
            {**used, "n": 10, "counts": {"A": 10}},
            {**used, "n": 4, "counts": {"A": 4}},
        ]
        d["search"] = {k: d["tries"][1][k] for k in ("when", "query", "n")}
        d["search"]["counts"] = {"A": 4}
        s.add(self.id, [self.paper(f"P {i}", f"10.1/{i}") for i in range(14)])
        n = guided.flow(d, s.records(self.id))
        self.assertEqual((n["found"], n["doubles"]), (14, 0))

    def test_doubles(self):
        """Found by the title, also in one file; another year is another."""
        s = self.store
        both = [
            self.paper("Rhino in the Tuli", "10.1/a"),
            self.paper("Rhino in the  Tuli."),
        ]
        self.assertEqual(s.add(self.id, both), 1)
        known = s.papers(self.id)
        self.assertTrue(known.namesake(self.facts("RHINO in the Tuli")))
        self.assertFalse(known.namesake(self.facts("Rhino at Mkhuze")))
        plans = [self.paper("Management plan", year=y) for y in (2005, 2015)]
        self.assertEqual(s.add(self.id, plans), 2)
        self.assertEqual(s.add(self.id, plans), 0)
        # A person says that it differs, though the year is the same.
        other = s.papers(self.id).apart(plans[0])
        self.assertEqual(s.add(self.id, [other]), 1)
        self.assertEqual(len(s.records(self.id)), 4)

    def test_documents(self):
        """The kind of document is kept, on the way in and out."""
        ris = "TY  - THES\nTI  - A thesis\nPY  - 2011\nER  - \n"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.ris"
            path.write_text(ris, "utf-8")
            (thesis,) = imports.read(path, "Library")
        self.assertIn("TY  - THES", review.ris([thesis]))
        report = review.by_hand(self.facts("Plan", year="June 2018"), "B")
        self.assertEqual((report["year"], report["sources"]), (2018, ["B"]))
        self.assertIn("TY  - RPRT", review.ris([report]))
        self.assertEqual(review.document(self.paper("?") | {"type": ""}), "")

    def test_counts_and_tables(self):
        """Every answer counts, and the table has a column for each field."""
        d, s = self.data, self.store
        d.update(chart="Country", chart_text="Criteria")
        s.add(self.id, [self.paper(f"P {i}", f"10.1/{i}") for i in range(3)])
        places = ("Botswana; Namibia", "botswana", "")
        for r, place in zip(s.records(self.id), places):
            filled = {
                guided_chart.design(): {"value": "Survey", "page": "3"},
                "Country": {"value": place, "page": "", "none": not place},
                "Criteria": {"value": "=browse", "page": "4"},
            }
            s.decide(self.id, r["key"], first="keep", final="in")
            s.decide(self.id, r["key"], notes={"chart": filled})
        records = s.records(self.id)
        self.assertTrue(all(guided_chart.complete(d, r) for r in records))
        self.assertEqual(
            guided_chart.counts(records, "Country"),
            [("Botswana", 2), ("Namibia", 1), (say("chart.none"), 1)],
        )
        with tempfile.TemporaryDirectory() as folder:
            guided_report.write_tables(folder, d, records, [])
            table = next(
                t
                for f in Path(folder).iterdir()
                if "Criteria" in (t := f.read_text("utf-8-sig"))
            )
        head = table.splitlines()[0]
        for field in guided_chart.fields(d):
            self.assertIn(field, head)
        self.assertIn("'=browse", table)
        page = guided_report.report(d, records, [])
        self.assertIn("PRISMA-ScR", page)
        self.assertNotIn("reported with ROSES", page)


class Standard(unittest.TestCase):
    """The coding standard and the words."""

    def test_standard(self):
        """The checker finds nothing."""
        self.assertEqual(check_standard.run(), [])

    def test_all_words_can_be_filled_in(self):
        """No {name} in the words is written wrongly."""

        def texts(place):
            """Give every text in the language file."""
            values = place.values() if isinstance(place, dict) else place
            for v in values:
                if isinstance(v, str):
                    yield v
                elif not isinstance(v, int):
                    yield from texts(v)

        class Any(dict):
            """Has a value for every name."""

            def __missing__(self, key):
                """Return something for any name."""
                return 1

        for t in texts(
            {k: v for k, v in words.load().items() if k != "judge"}
        ):
            t.format_map(Any())

    def test_course(self):
        """Every lesson can be answered, has sources, and leads somewhere."""
        seen = set()
        for one in course.courses():
            for key, lesson in zip(course.keys(one), one["lessons"]):
                self.assertNotIn(key, seen)
                seen.add(key)
                self.assertGreaterEqual(len(lesson["questions"]), 2, key)
                for q in lesson["questions"]:
                    self.assertEqual(sum(r for _, r in q["answers"]), 1, key)
                    self.assertTrue(q["because"], key)
                self.assertTrue(course.sources(lesson), key)
                for source in course.sources(lesson):
                    self.assertRegex(source, r"https://doi\.org/10\.|ISBN")
        steps = [guided.steps(guided.new_review("", k)) for k in guided.KINDS]
        for step in steps[0]:
            self.assertIn(course.for_step(step), seen)
        for step in steps[1]:
            self.assertIn(course.for_step(step, True), seen)
        for name, term in words.terms().items():
            self.assertIn(term["lesson"], seen, name)

    def test_exercises(self):
        """Every lesson has an exercise, and says what a good answer has."""
        for one in course.courses():
            for key, lesson in zip(course.keys(one), one["lessons"]):
                kinds = ["try"] + ["own"] * (one["key"] != "basics")
                for kind in kinds:
                    about = lesson[kind]
                    sample = about["answer" if kind == "try" else "sample"]
                    self.assertGreaterEqual(len(about["points"]), 2, key)
                    for point in about["points"]:
                        self.assertTrue(point.endswith("?"), point)
                    # The app's own example must be long enough itself.
                    self.assertEqual(
                        feedback.cannot_judge(sample, about["ask"], "-"), ""
                    )

    def test_feedback(self):
        """The app works out the result from what is said on each point."""
        said = (
            "1. YES - it names the veld.\n**2) Partly:** where is not said\n"
            "3: NO \u2014 there is no reason.\nNEXT: Say why it matters."
        )
        got = feedback.read(said, 4)
        self.assertEqual(got.states, ["yes", "partly", "no", "unsure"])
        self.assertEqual(got.whys[2], "there is no reason.")
        self.assertEqual(got.advice, "Say why it matters.")
        self.assertEqual(got.verdict, feedback.NEAR)
        self.assertEqual(feedback.read("Very good work!", 3).verdict, "")
        # "Nothing" and "not" at the start of a sentence are no judgement.
        self.assertEqual(feedback.read("In 1. nothing", 1).states, ["unsure"])
        self.assertEqual(feedback.level(3, 3), feedback.GOOD)
        self.assertEqual(feedback.level(2, 3), feedback.NEAR)
        self.assertEqual(feedback.level(1, 3), feedback.BACK)
        ask, sample = "What is the problem?", "The veld loses its grass here."
        for answer, why in (
            ("grass", "short"),
            ("What is the problem??", "asked"),
            ("the veld loses its grass here", "copied"),
            ("Goats eat the young trees on the farm", ""),
        ):
            self.assertEqual(feedback.cannot_judge(answer, ask, sample), why)

    def test_feedback_task(self):
        """The model sees the points and the answer, and nothing is lost."""

        class Teacher:
            """A stand-in for the model."""

            name = "test"

            def ask(self, rules, task, afresh=False, told=None, stopped=None):
                """Keep the task, and say yes to everything."""
                self.task = task
                return "1. YES - a\n2. YES - b"

        one = Teacher()
        got = feedback.judge(one, ("Q?", "S", ["A?", "B?"], "Mine {x}"))
        self.assertEqual((got.verdict, got.by), (feedback.GOOD, "test"))
        self.assertIn("ANSWER START\nMine {x}\nANSWER END", one.task)
        self.assertIn("2. B?", one.task)

    def test_lesson_text(self):
        """The marks become HTML, and a table becomes one."""
        out = course.html("**A** *b* < c\n| 1 | 2 |\n| 3 | 4 |\nend")
        self.assertIn("<b>A</b> <i>b</i> &lt; c", out)
        self.assertEqual((out.count("<table"), out.count("<tr>")), (1, 2))
        self.assertTrue(out.endswith("end"))

    def test_terms(self):
        """A marked term gets a question mark, and stays safe."""
        out = words.marked("See [[kappa]] and [[ris|a <file>]].")
        self.assertIn(f'href="{words.TERM_LINK}kappa"', out)
        self.assertIn("a &lt;file&gt;", out)
        self.assertNotIn("[[", out)

    def test_practice(self):
        """A question comes back after a day, a week and a month."""
        first = date(2027, 1, 1)
        one = practice.plan(0, first)
        self.assertEqual(one, [0, "2027-01-02"])
        self.assertEqual(practice.due({"q": one}, first), [])
        self.assertEqual(practice.due({"q": one}, date(2027, 1, 3)), ["q"])
        second = practice.answered(one, True, date(2027, 1, 2))
        self.assertEqual(second, [1, "2027-01-09"])
        wrong = practice.answered(second, False, date(2027, 1, 9))
        self.assertEqual(wrong, [0, "2027-01-10"])
        last = practice.answered([2, "2027-01-09"], True, date(2027, 2, 6))
        self.assertEqual(practice.due({"q": last}, date(2030, 1, 1)), [])


if __name__ == "__main__":
    unittest.main()
