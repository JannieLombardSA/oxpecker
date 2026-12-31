"""Tests of My data: where everything is, deleting it, and the database."""

import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from PyQt6.QtCore import QEventLoop, Qt, QTimer
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton

from copris.model import drafts, filing, manuscript, tables
from copris.model.review import paper_key
from copris.model.sources import Sources
from copris.model.store import Store
from copris.model.system import WINDOWS
from copris.model.words import raw, say
from copris.view import theme
from copris.view.main_window import MainWindow
from copris.view.pages.row_form import RowForm
from copris.view.removing import DeleteForm
from copris.viewmodel import removal
from copris.viewmodel.app_vm import AppViewModel
from tests.test_write import PAPERS

SHOTS = os.environ.get("COPRIS_SHOTS")
TODAY = date.today().isoformat()


class Data(unittest.TestCase):
    """The window with a library, and files of an older version."""

    @classmethod
    def setUpClass(cls):
        """Start Qt."""
        share = Qt.ApplicationAttribute.AA_ShareOpenGLContexts
        QApplication.setAttribute(share)
        cls.qt = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self):
        """Open the window with two papers."""
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        home = Path(self.dir.name)
        # The wastebasket of this test
        patch = mock.patch.dict(os.environ, XDG_DATA_HOME=str(home / "share"))
        patch.start()
        self.addCleanup(patch.stop)
        (home / "share").mkdir()
        self.store = Store(tempfile.mkdtemp(dir=home))
        self.root = home / "Documents" / "Copris"
        self.root.mkdir(parents=True)
        self.store.save_settings(folder=str(self.root))
        for p in PAPERS:
            self.store.keep(p)
        self.app = AppViewModel(self.store, Sources)
        theme.apply(self.qt, "dark")
        self.w = MainWindow(self.app)
        self.w.first_look.stop()  # no visit to the internet
        self.w.resize(1240, 820)
        self.w.show()
        self.forms, self.problems = [], []
        for name in ("warning", "information"):
            patch = mock.patch.object(
                QMessageBox, name, lambda *a: self.problems.append(a[2:])
            )
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(DeleteForm, "exec", self._agree(self.forms))
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        """Close the window. Nothing may have gone wrong."""
        self.w.close()
        self.assertEqual(self.problems, [])

    @staticmethod
    def _agree(forms):
        """Return a stand-in for a person who agrees to every deletion.

        Arguments:
        forms -- the list that gets every window that asked
        """

        def answer(form):
            """Keep the window and agree."""
            forms.append(form)
            form.show()
            if SHOTS:
                form.grab().save(f"{SHOTS}/d{len(forms)}-delete.png")
            form.close()
            return QDialog.DialogCode.Accepted

        return answer

    def shot(self, name):
        """Save a picture of the window."""
        loop = QEventLoop()
        QTimer.singleShot(400, loop.quit)
        loop.exec()
        if SHOTS:
            self.w.grab().save(f"{SHOTS}/{name}.png")

    def press(self, page, words, i=0):
        """Press a button on a page.

        Arguments:
        page -- the page
        words -- what is on the button
        i -- which one, if there are more
        """
        found = page.findChildren(QPushButton)
        [b for b in found if b.text() == words and b.isVisible()][i].click()

    def _old_document(self):
        """Put a document where version 1.15 kept it, with all its parts."""
        old = self.root.parent / "Writing" / "Test (2).docx"
        old.parent.mkdir()
        old.write_bytes(manuscript.new("Test", "article"))
        self.store.save_document(old, {"style": "apa", "project": 0})
        old.with_suffix(".pdf").write_bytes(b"%PDF")
        old.with_name("Test (2) - finished.docx").write_bytes(b"PK")
        older = drafts._old_versions(self.store.data, old)
        older.mkdir(parents=True)
        (older / "20261231-120000.docx").write_bytes(b"PK")
        return old

    def test_moved_and_deleted(self):
        """An old document gets its place, and nothing of it stays behind."""
        old = self._old_document()
        page, vm = self.w.pages["write"], self.w.pages["write"].vm
        self.assertEqual(vm.old_ones(), 1)
        self.w.go("write")
        self.shot("d-write-old")
        self.assertEqual(len(vm._versions(old)), 1)
        moves = self.app.filer.out_of_place()
        self.assertEqual(len(moves), 4)
        self.assertEqual(self.app.filer.put_in_order(moves), 0)
        self.assertEqual(self.app.filer.out_of_place(), [])
        self.assertFalse(old.parent.exists())
        self.assertFalse((self.store.data / "versions").exists())
        stem = f"{TODAY}_Test-2_v01"
        folder = self.root / "05_Writing" / "Test-2"
        here = sorted(
            f.relative_to(folder).as_posix() for f in folder.rglob("*.*")
        )
        self.assertEqual(
            here,
            sorted(
                [
                    f"{stem}.docx",
                    f"{stem}.pdf",
                    f"{stem}_Finished.docx",
                    f"Earlier-versions/{stem}_20261231-120000.docx",
                ]
            ),
        )
        path, name, _, there, ours = vm.documents()[0]
        self.assertEqual((name, there, ours), ("Test (2)", True, True))
        # Undo brings all of it back, and forth again.
        self.assertEqual(self.app.filer.undo_order(), 0)
        self.assertTrue(old.exists())
        self.app.filer.put_in_order(self.app.filer.out_of_place())
        self.w.go("write")
        self.shot("d-write-new")
        self.press(page, say("write.delete"))
        self.assertEqual(len(self.forms[0].findChildren(QPushButton)), 2)
        self.assertEqual(vm.documents(), [])
        self.assertFalse(folder.exists())
        if not WINDOWS:  # which has one Recycle Bin for everything
            bin_ = Path(self.dir.name) / "share" / "Trash" / "files"
            self.assertEqual(len(list(bin_.iterdir())), 4)

    def test_nothing_hidden(self):
        """A document in the folder is on the list, whatever happened."""
        vm = self.w.pages["write"].vm
        path = drafts.new_path(self.root, "Grass: a/b?")
        self.assertEqual(path.name, f"{TODAY}_Grass-a-b_v01.docx")
        path.parent.mkdir(parents=True)
        path.write_bytes(manuscript.new("Grass", "article"))
        self.assertEqual([d[0] for d in vm.documents()], [path])
        self.assertEqual(drafts.next_path(path).stem[-3:], "v02")
        # One from a folder of the person can be forgotten, and stays.
        own = Path(self.dir.name) / "thesis.docx"
        own.write_bytes(manuscript.new("Thesis", "article"))
        self.store.save_document(own, {})
        other = [d for d in vm.documents() if d[0] == own][0]
        self.assertFalse(other[4])
        own.with_suffix(".pdf").write_bytes(b"%PDF")
        self.assertEqual(vm.removal(own).places, [own])
        now = datetime(2026, 12, 31, 12)
        kept = drafts.version_path(self.root, own, now)
        self.assertIn(self.root / filing.WRITING, kept.parents)
        self.w.go("write")
        self.shot("d-write-elsewhere")
        self.press(self.w.pages["write"], say("write.forget"))
        self.assertTrue(own.exists())
        self.assertEqual(len(vm.documents()), 1)

    def test_no_bin(self):
        """What can't be thrown away is not forgotten either."""
        file = Path(self.dir.name) / "x.txt"
        file.write_text("x")
        gone = []
        what = removal.Removal("x", lambda: gone.append(1), [], [file])
        with mock.patch.object(removal, "to_bin", lambda _: False):
            self.assertEqual(removal.carry_out(what), [file])
        self.assertEqual(gone, [])
        self.assertEqual(removal.carry_out(what, forever=True), [])
        self.assertEqual((gone, file.exists()), ([1], False))

    def test_delete_the_rest(self):
        """Papers, projects and reviews go with their files."""
        paper, key = PAPERS[0], paper_key(PAPERS[0])
        pdf = filing.place_of(self.root, paper)
        pdf.parent.mkdir(parents=True)
        pdf.write_bytes(b"%PDF")
        self.store.set_pdf(paper, pdf, "text")
        self.store.save_judgement(key, {"decision": "", "notes": "Good"})
        projects, guided = self.w.projects, self.w.guided
        _, two = projects.create("Diet"), projects.create("diet?")
        projects.add_papers(two, [paper])
        folder = Path(
            self.app.filer.export_place(["projects", "Diet"], [], "")
        )
        guided.create("Clearing")
        self.w.go("projects")
        self.shot("d-projects")
        self.press(self.w.pages["projects"], say("project.delete"))
        self.assertEqual(len(projects.names()), 1)
        # Both names share a folder, so it stays for the other project.
        self.assertTrue(folder.parent.exists())
        self.w.go("guided")
        self.w.pages["guided"].show_list()
        self.shot("d-guided")
        self.press(self.w.pages["guided"], say("guided.delete"))
        self.assertEqual((guided.reviews(), guided.id), ([], None))
        self.w.go("library")
        page = self.w.pages["library"]
        page.vm.tick([key], True)
        page._show_ticked()
        self.shot("d-library")
        page.erase.click()
        self.assertIsNone(self.store.entry(key))
        self.assertFalse(pdf.exists())
        self.assertEqual(len(self.store.library()), len(PAPERS) - 1)

    def test_files(self):
        """Every file is named for what it is, and leftovers are found."""
        paper = PAPERS[0]
        pdf = filing.place_of(self.root, paper)
        pdf.parent.mkdir(parents=True)
        pdf.write_bytes(b"%PDF")
        self.store.set_pdf(paper, pdf)
        stray = self.root / "Old folder" / "stray.pdf"
        stray.parent.mkdir()
        stray.write_bytes(b"%PDF")
        page = self.w.pages["data"]
        self.w.go("data")
        files = page.parts["files"]
        files._choose(str(pdf))
        self.assertIn(paper["title"], files.what.text())
        self.shot("d-files")
        self.assertEqual(page.vm.unused(), [stray])
        files.places.choose("unused")
        files.list.setCurrentRow(0)
        self.shot("d-unused")
        files.erase.click()
        self.assertEqual(page.vm.unused(), [])
        self.store.take_out(paper_key(paper))
        self.assertEqual(page.vm.unused(), [pdf])
        _, what = page.vm.about(pdf)
        self.assertEqual(removal.carry_out(what), [])
        self.assertEqual(self.store.entry(paper_key(paper)).pdf, "")
        for name in ("library", "settings"):
            files.places.choose(name)
        _, none = page.vm.about(self.store.data / "library.db")
        self.assertIsNone(none)

    def test_database(self):
        """A value can be changed within limits, undone and put back."""
        page = self.w.pages["data"]
        self.w.go("data")
        page.tabs.choose("database")
        view, vm = page.parts["database"], page.vm
        for name, _ in vm.names():
            vm.look_at(name)
            self.assertEqual(vm.rows().columnCount(), len(vm.rows().names))
        vm.look_at("papers", "%")
        self.assertEqual(vm.rows().rowCount(), 0)
        vm.look_at("papers")
        view.view.selectRow(0)
        self.shot("d-database")
        form = RowForm(view, vm, view.row)
        form.show()
        fields = {f.name.split(" ")[-1]: f for f in form.model.fields}
        names = [f.name for f in form.model.fields]
        year = names.index(fields["year"].name)
        form.view.selectRow(year)
        form.box.setPlainText("abc")
        form.keep.click()
        self.assertEqual(form.news.text(), say("data.wrong.number"))
        old = fields["year"].value
        form.box.setPlainText("1999")
        form.keep.click()
        years = [e.paper["year"] for e in self.store.library()]
        self.assertIn(1999, years)
        if SHOTS:
            form.grab().save(f"{SHOTS}/d-row.png")
        self.assertEqual(len(vm.backups()), 1)
        for name in ("key", "doi", "status"):
            self.assertTrue(vm.why_locked(fields[name]), name)
        form.close()
        view.refresh()
        view.undo.click()
        years = [e.paper["year"] for e in self.store.library()]
        self.assertNotIn(1999, years)
        self.assertIn(old, years)
        self.assertIsNone(vm.removal(1))
        self.assertEqual(vm.check(), (True, say("data.sound")))
        view._check()
        self.shot("d-database-sound")
        self.w.resize(560, 700)
        self.shot("d-database-narrow")
        # A backup brings back what was deleted after it.
        copy = tables.backup(self.store.db, self.root, True)
        self.store.delete(paper_key(PAPERS[0]))
        self.assertTrue(vm.restore(copy))
        self.assertEqual(len(self.store.library()), len(PAPERS))
        bad = copy.with_name(f"{TODAY}_Library-bad_v01.db")
        bad.write_bytes(b"not a database")
        with self.assertRaises(ValueError):
            tables.restore(self.store.db, bad)
        self.assertEqual(len(self.store.library()), len(PAPERS))
        self.store.db.execute("UPDATE papers SET paper = '{' WHERE rowid = 1")
        self.assertFalse(vm.check()[0])

    def test_review_records_it(self):
        """A change by hand in a review is in its record and its report."""
        guided, vm = self.w.guided, self.w.pages["data"].vm
        guided.create("Clearing")
        guided.store.db.execute(
            "INSERT INTO guided_records(review, key, paper) VALUES(?, ?, ?)",
            (guided.id, "10.1/9", json.dumps(PAPERS[0])),
        )
        vm.look_at("guided_records")
        row = vm.rows().rows[0][0]
        first = next(f for f in vm.fields(row) if f.column == "first")
        self.assertIn("keep", vm.change(row, first, "perhaps"))
        self.assertEqual(vm.change(row, first, "keep"), "")
        self.assertEqual(guided.records[0]["first"], "keep")
        self.assertIn(
            raw("report.edited")["one"],
            guided.report_html().replace("\n", " "),
        )


if __name__ == "__main__":
    unittest.main()
