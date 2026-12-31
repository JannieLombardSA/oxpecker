"""VIEW-MODEL: the document that the person is writing.

The editor itself is a part of the view. It tells this class what was typed
and which citations are in the text. This class writes the citations and the
reference list, and saves the document.
"""

import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from ..model import (
    criteria,
    drafts,
    filing,
    latin,
    manuscript,
    references,
)
from ..model.checker import short_authors
from ..model.review import paper_key
from ..model.system import QUIET, WINDOWS
from ..model.words import count, say
from .citations import Citations
from .removal import Removal

SAVE_AFTER = 3000  # milliseconds without typing
KEPT = 20  # earlier versions of each document
APART = timedelta(minutes=30)  # between two versions
OFFICES = ("soffice", "libreoffice")
# LibreOffice on Windows is not on the path.
WINDOWS_OFFICE = "C:/Program Files/LibreOffice/program/soffice.exe"


def office():
    """Return the program of LibreOffice, or an empty text."""
    if WINDOWS and Path(WINDOWS_OFFICE).is_file():
        return WINDOWS_OFFICE
    return next((p for p in map(shutil.which, OFFICES) if p), "")


def _in_sentence(names):
    """Return authors as they stand in a sentence.

    Arguments:
    names -- their surnames
    """
    if len(names) == 2:
        return f"{names[0]} {say('word.and')} {names[1]}"
    return f"{names[0]} et al." if names[2:] else "".join(names) or "?"


class WriteViewModel(QObject):
    """One open document at a time."""

    changed = pyqtSignal()  # another document, or none
    news = pyqtSignal()  # the line about saving, words and pages
    want_save = pyqtSignal(int)  # the view must give the document
    # The codes of the citations, what they show, and the reference list
    citations = pyqtSignal(str, list, list)
    reload = pyqtSignal(bytes)  # show this content instead
    problem = pyqtSignal(str)
    measured = pyqtSignal()  # the requirements and names were looked at
    italics = pyqtSignal(list)  # the names to write in italics

    def __init__(self, app, projects_vm):
        """Start without a document.

        Arguments:
        app -- the AppViewModel
        projects_vm -- the ProjectsViewModel
        """
        super().__init__()
        self.app, self.projects = app, projects_vm
        self.writer = Citations()
        self.path, self.facts = None, {}
        self.data = b""  # the content that was saved last
        self.stamp = None  # the time and size of the file when saved
        self.dirty = self.saving = False
        self.ticket = 0  # number of the save that was asked for last
        self.page = self.pages = self.words = 0
        self.codes = "[]"  # the citations in the text
        self.sure, self.asked = [], []  # scientific names: known, or not
        self.show_names = False  # True until the editor knows the names
        self.fill_list = False  # True until a new list has its sources
        self.timer = QTimer(self, singleShot=True, interval=SAVE_AFTER)
        self.timer.timeout.connect(self.save)
        app.document_moved.connect(self._moved)
        app.data_changed.connect(self._again)

    # ---- which document ----
    @property
    def folder(self):
        """Return the folder for documents, one of the fixed ones."""
        return drafts.place(self.app.folder)

    @property
    def is_open(self):
        """Return True if there is a document."""
        return self.path is not None

    @property
    def name(self):
        """Return what the document is called."""
        return self.facts.get("title") or self.path.stem if self.path else ""

    def documents(self):
        """Return every document, the last one first.

        Returns:
        A list of (path, name, when, True if it is still there, True if it
        is in the folder of the app). A document in that folder is always
        listed, so nothing can be there without being seen.
        """
        root = self.app.folder
        out, known = [], set()
        found = drafts.found(root)
        for path, when, facts in self.app.store.documents():
            p = Path(path)
            known.add(p)
            name = facts.get("title") or p.stem
            ours = p in found or drafts.is_filed(root, p)
            out.append((p, name, when[:16], p.is_file(), ours))
        for p in found:
            if p not in known:
                when = datetime.fromtimestamp(p.stat().st_mtime).isoformat()
                out.append((p, p.stem, when[:16], True, True))
        out.sort(key=lambda d: d[2], reverse=True)
        return [(p, n, w.replace("T", " "), t, o) for p, n, w, t, o in out]

    def old_ones(self):
        """Return how many documents are still in the place used before."""
        return len(drafts.old_ones(self.app.folder))

    def removal(self, path):
        """Return what goes if a document is deleted.

        Arguments:
        path -- the document

        Returns:
        A Removal with the document, its copies and its earlier versions.
        """
        root, path = self.app.folder, Path(path)
        facts = self.app.store.document(path)
        older = [f for _, f in self._versions(path)]
        copies = drafts.copies(root, path)
        lost = [say("remove.text")]
        if copies:
            lost.append(count("remove.copies", len(copies)))
        if older:
            lost.append(count("remove.versions", len(older)))

        def forget():
            """Take it off the list, and its empty folders away."""
            for folder in {f.parent for f in [path, *older]}:
                if folder.is_dir():
                    filing.drop_empty(root, folder)
            self.forget(path)

        return Removal(
            facts.get("title") or path.stem,
            forget,
            lost,
            [path, *copies, *older],
        )

    def create(self, title, kind, project=0):
        """Make a new document and open it.

        Arguments:
        title -- what it is called
        kind -- one of the names in "write.kinds"
        project -- the number of the project it belongs to, or 0
        """
        path = drafts.new_path(self.app.folder, title)
        path.parent.mkdir(parents=True, exist_ok=True)
        filing.explain(self.app.folder)
        path.write_bytes(manuscript.new(title, kind))
        style = references.START
        if project:
            style = self.projects.store.load(project)["style"]
        self.app.store.save_document(
            path,
            {
                "title": title.strip() or say("write.untitled"),
                "style": style,
                "project": project,
            },
        )
        self.open(path)

    def _again(self):
        """Read the settings of the open document again."""
        if self.path:
            self.facts.update(self.app.store.document(self.path))
            self.news.emit()

    def _moved(self, old, new):
        """Go on with a document that was moved while it is open.

        Arguments:
        old, new -- its paths
        """
        if self.path == Path(old):
            self.path = Path(new)
            self.facts = self.app.store.document(new)
            self.stamp = self._stamp()
            self.news.emit()

    def open(self, path):
        """Open a document. "changed" follows.

        Arguments:
        path -- the .docx file

        Returns:
        An empty text, or why it can't be opened.
        """
        path = Path(path).absolute()
        try:
            data = path.read_bytes()
            manuscript.check(data)
        except OSError:
            return say("write.gone")
        except ValueError as e:
            return str(e)
        self.path, self.data = path, data
        self.stamp = self._stamp()
        self.dirty = self.saving = False
        self.codes = json.dumps(manuscript.codes_of(data))
        self.page = self.pages = 0
        self.sure, self.asked = [], []
        known = {"style": references.START, "project": 0}
        self.facts = {**known, **self.app.store.document(path)}
        self._remember()
        self._keep_version()
        self._look_at()
        self.changed.emit()
        self.news.emit()
        return ""

    def close(self):
        """Forget the document. The view saves it first."""
        self.timer.stop()
        self.path, self.data, self.dirty = None, b"", False
        self.changed.emit()

    def forget(self, path):
        """Take a document off the list. The file itself stays.

        Arguments:
        path -- the file
        """
        self.app.store.forget_document(path)
        self.changed.emit()

    def found_again(self, old, new):
        """Take the new place of a document that was moved.

        Its settings and citations stay with it.

        Arguments:
        old, new -- where it was, and where it is
        """
        self.app.store.move_document(str(old), str(new), Path(new).stem)
        self.changed.emit()

    def _remember(self):
        """Save the settings of the document."""
        self.app.store.save_document(self.path, self.facts)

    # ---- saving ----
    def _stamp(self):
        """Return the time and size of the file, or None if it is gone."""
        try:
            now = self.path.stat()
        except OSError:
            return None
        return now.st_mtime_ns, now.st_size

    def touched(self):
        """Note that the person typed something."""
        self.dirty = True
        self.timer.start()
        self.news.emit()

    def save(self):
        """Ask the view for the document, to save it."""
        self.timer.stop()
        if self.is_open and self.dirty and not self.saving:
            self.saving, self.dirty = True, False
            self.ticket += 1
            self.news.emit()
            self.want_save.emit(self.ticket)

    def take(self, ticket, data):
        """Save the document that the view gave.

        Arguments:
        ticket -- the number from want_save
        data -- the content, empty if the editor could not give it
        """
        if ticket != self.ticket or not self.is_open:
            return
        self.saving = False
        try:
            if not data:
                raise ValueError(say("write.no_answer"))
            manuscript.check(data)
            self._write(data)
        except (OSError, ValueError) as e:
            self.dirty = True  # it is tried again after the next change
            self.problem.emit(say("write.not_saved", why=str(e)))
        self.news.emit()
        if self.dirty:
            self.timer.start()

    def _write(self, data):
        """Write the document to the disk.

        Arguments:
        data -- the content
        """
        now = self._stamp()
        if now and now != self.stamp:
            # Another program changed the file. Neither version may be lost.
            self.path = drafts.next_path(self.path)
            self._remember()
            self.problem.emit(say("write.changed_outside", name=self.name))
            self.changed_name()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_name(f".{self.path.name}.part")
        part.write_bytes(data)
        part.replace(self.path)  # never half a document
        self.data, self.stamp = data, self._stamp()
        self._look_at()
        self._keep_version()

    def changed_name(self):
        """Tell the page that the document has another name now."""
        self.news.emit()

    def _versions(self, path):
        """Return the earlier versions of a document.

        Arguments:
        path -- the document
        """
        return drafts.versions(self.app.folder, self.app.store.data, path)

    def versions(self):
        """Return the earlier versions, newest first, as (when, file)."""
        return self._versions(self.path)

    def _keep_version(self):
        """Keep a copy now and then, so that a mistake can be undone."""
        have, now = self.versions(), datetime.now()
        if have and now - have[0][0] < APART:
            return
        if have and have[0][1].read_bytes() == self.data:
            return
        file = drafts.version_path(self.app.folder, self.path, now)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(self.data)
        for _, old in have[KEPT - 1 :]:
            old.unlink()

    def go_back_to(self, file):
        """Open an earlier version as a document of its own.

        Arguments:
        file -- one of versions()
        """
        path = drafts.next_path(self.path)
        shutil.copyfile(file, path)
        self.app.store.save_document(path, self.facts)
        self.open(path)

    def state(self):
        """Return the line about saving, words and pages."""
        if self.saving or self.dirty:
            saved = say("write.saving")
        else:
            saved = say("write.saved")
        parts = [saved, count("write.words", self.words)]
        if self.pages:
            parts.append(say("write.page", n=self.page, of=self.pages))
        return " \u00b7 ".join(parts)

    def paged(self, page, pages):
        """Note which page is shown.

        Arguments:
        page -- its number
        pages -- how many there are
        """
        self.page, self.pages = page, pages
        if self.show_names:
            self.show_names = False
            self._send_names()
        if self.fill_list:
            self.fill_list = False
            self.cited(self.codes)
        self.news.emit()

    # ---- sources ----
    def sources(self, words=""):
        """Return the sources that can be cited.

        Arguments:
        words -- what was typed to find one, or an empty text

        Returns:
        A list of (key, title, about, paper), those of the project first.
        """
        found = {}
        project = self.facts.get("project")
        if project:
            for key, (paper, _) in self.projects.store.papers(project).items():
                found[key] = paper
        for entry in self.app.store.library():
            found.setdefault(entry.key, entry.paper)
        wanted = words.lower().split()
        out = []
        for key, p in found.items():
            who = short_authors(p["authors"])
            about = f"{who} ({p['year'] or say('refs.no_year')})"
            text = f"{p['title']} {' '.join(p['authors'])} {about}".lower()
            if all(w in text for w in wanted):
                out.append((key, p["title"], about, p))
        return out

    def _facts_of(self, key):
        """Return what is known of a source, for its reference.

        Arguments:
        key -- its key

        Returns:
        CSL-JSON, or nothing if this library does not have it.
        """
        project = self.facts.get("project")
        order = [project] if project else []
        order += [n for n, _ in self.projects.names() if n != project]
        for number in order:
            # A project holds the details that the publisher gave.
            papers = self.projects.store.papers(number)
            if key in papers:
                return papers[key][1]
        entry = self.app.store.entry(key)
        return references.from_paper(entry.paper) if entry else {}

    def cite(self, keys, page="", by_name=False):
        """Make a citation.

        Arguments:
        keys -- the sources
        page -- the page or pages, or an empty text
        by_name -- True to make the author part of the sentence

        Returns:
        (its code, what it shows until the whole text is worked out).
        """
        items = [
            {
                "key": key,
                "page": page if len(keys) == 1 else "",
                "facts": self._facts_of(key),
            }
            for key in keys
        ]
        try:
            _, shown = self._written([{"items": items, "by_name": by_name}])
        except ValueError as e:
            self.problem.emit(str(e))
            return "", ""
        return manuscript.code(items, shown[0], by_name), shown[0]

    def _written(self, cited):
        """Write citations and their references in the style.

        Arguments:
        cited -- a list of {"items", "by_name"}, in the order of the text

        Returns:
        (references as HTML, citations as plain text).
        """
        known, clusters = {}, []
        for one in cited:
            for i in one["items"]:
                if i["key"] not in known:
                    facts = self._facts_of(i["key"]) or i.get("facts")
                    known[i["key"]] = facts or {"title": "?", "type": "book"}
            clusters.append(
                [
                    (i["key"], i.get("page", ""), bool(one.get("by_name")))
                    for i in one["items"]
                ]
            )
        listed, texts = self.writer.write_document(
            self.facts["style"], known, clusters
        )
        out = []
        for one, html in zip(cited, texts):
            text = manuscript.plain(html)
            if one.get("by_name"):
                names = known[one["items"][0]["key"]].get("author", [])
                who = _in_sentence([a["family"] for a in names])
                text = f"{who} {text}"
            out.append(text)
        return listed, out

    def cited(self, codes):
        """Write the citations in the text, and the reference list.

        Arguments:
        codes -- their codes in the order of the text, as JSON
        """
        self.codes = codes
        every = [manuscript.decode(c) for c in json.loads(codes)]
        good = [one for one in every if one]
        try:
            listed, texts = self._written(good)
        except ValueError as e:
            self.problem.emit(str(e))
            return
        left = iter(texts)
        shown = [next(left) if one else "(?)" for one in every]
        self.citations.emit(codes, shown, manuscript.paragraphs(listed))

    def cited_keys(self):
        """Return the keys of the sources that are in the text."""
        every = [manuscript.decode(c) for c in json.loads(self.codes)]
        keys = [i["key"] for one in every if one for i in one["items"]]
        return list(dict.fromkeys(keys))

    @property
    def style(self):
        """Return the name of the style of the references."""
        return self.facts.get("style", references.START)

    def styles(self, words):
        """Return the styles that fit what was typed.

        Arguments:
        words -- what was typed; without words the usual ones are given
        """
        return references.offered(words, self.style)

    def set_style(self, name):
        """Write every citation in another style.

        Arguments:
        name -- the name of the style
        """
        self.facts["style"] = name
        self._remember()
        self.cited(self.codes)

    def set_project(self, number):
        """Choose the project of which the notes and papers are shown.

        Arguments:
        number -- its number, or 0
        """
        self.facts["project"] = number
        self._remember()

    def notes(self):
        """Return the notes of the project.

        Returns:
        A list of (text, page, paper or None).
        """
        number = self.facts.get("project")
        if not number:
            return []
        papers = self.projects.store.papers(number)
        return [
            (n["text"], n.get("page", 0), papers.get(n["key"], (None,))[0])
            for n in self.projects.store.load(number)["notes"]
        ]

    @staticmethod
    def key_of(paper):
        """Return the key of a paper.

        Arguments:
        paper -- the paper dictionary
        """
        return paper_key(paper)

    # ---- requirements ----
    def every_rules(self):
        """Return the requirements to choose from, those of the person last.

        Returns:
        A list of (id, words, dictionary).
        """
        out = [
            (r["id"], f"{r['name']}: {r['kind']}", r)
            for r in criteria.built_in()
        ]
        own = self.app.store.settings["own_rules"]
        return out + [(f"own:{r['name']}", r["name"], r) for r in own]

    @property
    def rules(self):
        """Return the chosen requirements, or nothing for free writing."""
        now = self.facts.get("rules", "")
        found = [r for i, _, r in self.every_rules() if i == now]
        return found[0] if found else {}

    def set_rules(self, name):
        """Choose requirements for this document.

        Arguments:
        name -- their id, or an empty text for free writing
        """
        self.facts["rules"] = name
        self._remember()
        self.measured.emit()

    def results(self):
        """Return how the document stands, as from criteria.check()."""
        rules = self.rules
        if not rules or not self.data:
            return []
        return criteria.check(rules, criteria.measure(self.data))

    def save_rules(self, rules):
        """Keep requirements of the person, and use them here.

        Arguments:
        rules -- a dictionary, as in criteria.json
        """
        settings = self.app.store.settings
        others = [
            r for r in settings["own_rules"] if r["name"] != rules["name"]
        ]
        self.app.store.save_settings(own_rules=[*others, rules])
        self.set_rules(f"own:{rules['name']}")

    def drop_rules(self):
        """Take away the requirements of the person that are chosen."""
        now = self.rules.get("name")
        settings = self.app.store.settings
        left = [r for r in settings["own_rules"] if r["name"] != now]
        self.app.store.save_settings(own_rules=left)
        self.set_rules("")

    def bring_rules(self, path):
        """Take over requirements that someone shared.

        Arguments:
        path -- the file

        Returns:
        An empty text, or why it can't be read.
        """
        try:
            self.save_rules(criteria.read(path))
        except (OSError, ValueError) as e:
            return str(e)
        return ""

    def rules_place(self):
        """Return where the chosen requirements are best saved."""
        parts = [say("rules.file_name"), self.rules["name"]]
        return self.app.filer.export_place(["exports"], parts, ".json")

    def share_rules(self, path):
        """Write the chosen requirements to a file for someone else.

        Arguments:
        path -- the file
        """
        text = json.dumps(self.rules, indent=1, ensure_ascii=False)
        Path(path).write_text(text, "utf-8")

    def lay_out(self):
        """Give the document the layout that is asked, and show it."""
        data = criteria.lay_out(self.data, self.rules)
        self._write(data)
        style = self.rules.get("style")
        if style and style in [s.name for s in references.styles("")] + [
            s.name for s in references.styles(style.replace("-", " "))
        ]:
            self.facts["style"] = style
            self._remember()
            self.fill_list = True
        self.show_names = True
        self.reload.emit(data)

    # ---- scientific names ----
    def _look_at(self):
        """Count the words and look for scientific names."""
        if not self.is_open:
            return
        self.words = manuscript.words_of(self.data)
        if self.latin:
            decided = self.app.store.settings["latin_names"]
            text = manuscript.text_of(self.data)
            sure, self.asked = latin.find(text, decided)
            new, self.sure = sure != self.sure, sure
            if new:
                self._send_names()
        self.measured.emit()

    def _send_names(self):
        """Let the editor write the names in italics."""
        self.show_names = not self.pages  # the editor is not there yet
        if self.pages:
            self.italics.emit(self.sure)

    @property
    def latin(self):
        """Return True if scientific names become italic by themselves."""
        return self.app.store.settings["latin"]

    def set_latin(self, on):
        """Write scientific names in italics, or not.

        Arguments:
        on -- True to do it
        """
        self.app.store.save_settings(latin=on)
        self.sure, self.asked = [], []
        if on:
            self._look_at()
        else:
            self.italics.emit([])
            self.measured.emit()

    def decide(self, name, is_one):
        """Take what the person says about a name.

        Arguments:
        name -- the name
        is_one -- True if it is a scientific name
        """
        known = self.app.store.settings["latin_names"]
        self.app.store.save_settings(latin_names={**known, name: is_one})
        self._look_at()

    # ---- choices that are remembered ----
    @property
    def screens(self):
        """Return the names of the screens to show the editor on."""
        return self.app.store.settings["editor_screens"]

    @screens.setter
    def screens(self, names):
        """Remember them.

        Arguments:
        names -- the names
        """
        self.app.store.save_settings(editor_screens=names)

    @property
    def advised(self):
        """Return True if the advice to check a document is not wanted."""
        return self.app.store.settings["advised"]

    @advised.setter
    def advised(self, on):
        """Remember it.

        Arguments:
        on -- True to give the advice no more
        """
        self.app.store.save_settings(advised=on)

    # ---- other programs ----
    def add_list(self):
        """Give the document a place for the reference list, and show it."""
        try:
            data = manuscript.with_list(self.data)
        except ValueError as e:
            self.problem.emit(str(e))
            return
        self._write(data)
        self.codes = json.dumps(manuscript.codes_of(data))
        self.fill_list = True
        self.reload.emit(data)

    def finish(self):
        """Save a copy in which every program can change everything.

        Returns:
        The file, or None if it could not be written.
        """
        path = drafts.finished_path(self.path)
        try:
            path.write_bytes(manuscript.finished(self.data))
        except (OSError, ValueError) as e:
            self.problem.emit(say("write.not_saved", why=str(e)))
            return None
        return path

    def export(self, path):
        """Save a copy as another kind of document, with LibreOffice.

        Arguments:
        path -- the file, ending in .odt or .doc
        """
        path, name = Path(path), self.path.stem
        data = manuscript.finished(self.data)

        def work(_job):
            """Let LibreOffice write the copy.

            Arguments:
            _job -- the running Job

            Returns:
            A generator of the file that was written.
            """
            with tempfile.TemporaryDirectory() as folder:
                source = Path(folder) / f"{name}.docx"
                source.write_bytes(data)
                subprocess.run(
                    [
                        office(),
                        # Its own settings: it also works while the person
                        # has LibreOffice open.
                        f"-env:UserInstallation={Path(folder).as_uri()}/set",
                        "--headless",
                        "--convert-to",
                        path.suffix[1:],
                        "--outdir",
                        folder,
                        str(source),
                    ],
                    capture_output=True,
                    timeout=180,
                    **QUIET,
                )
                made = Path(folder) / f"{source.stem}{path.suffix}"
                if not made.is_file():
                    raise ValueError(say("write.no_copy"))
                shutil.copyfile(made, path)
            yield path

        self.app.jobs.start(
            "helper",
            work,
            lambda p: self.app.told.emit(say("write.copied", name=p.name)),
        )
