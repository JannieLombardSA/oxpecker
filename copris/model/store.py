"""MODEL: the library, earlier searches and settings on this computer."""

import json
import os
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .ai_log import AiLog
from .findings import Finding, Level, Look, Report
from .review import paper_key
from .system import home_folder

DEFAULTS = {
    "email": "",
    "openalex_key": "",
    "watch": "",
    "trusted": "",  # websites the person added, one on each line
    "folder": "",
    "look": "light",
    "reader_size": 13,  # points
    "reader_theme": "light",
    "reader_view": "pages",  # as printed, or "book" for easy reading
    "may_look": None,  # for updates; None: the person was not asked yet
    "model": "",  # the language model that was chosen; empty: the app chooses
    "keep_icon": False,  # True: the old icon of Oxpecker may stay
    "ask_model": True,  # which model to use at Explain this
    "group_by": "subject",  # how the library is divided
    "groups": {},  # which groups of the library are open
    "look_up_cited": False,  # look references up without asking first
    "looked_for_update": "",  # the last day it was done
    "lessons": [],  # lessons that were done before there was an Academy
    "academy": {},  # lessons, questions, own answers and marks
    "last_read": "",
    "latin": False,  # write scientific names in italics
    "latin_names": {},  # name -> True or False: what the person said
    "own_rules": [],  # requirements that the person wrote
    "advised": False,  # True: no more advice to check a document in Word
    "editor_screens": [],  # screens on which the editor opens by itself
    "filed": [],  # the PDFs that were moved last, to undo it
}
# Columns added since the first version, so an older library still opens.
_ADDED = {
    "pdf": "TEXT DEFAULT ''",
    "paper": "TEXT DEFAULT ''",
    "saved": "INTEGER DEFAULT 0",
    "added": "TEXT DEFAULT ''",
}


def now():
    """Return the date and time as text, e.g. "2026-12-29 18:30"."""
    return datetime.now().strftime("%Y-%m-%d %H:%M")


@dataclass
class Entry:
    """One paper the app knows, with what the person did with it."""

    key: str
    paper: dict
    report: Report  # None if it was never checked
    judgement: dict
    pdf: str
    saved: bool  # True if it is in the person's library
    added: str


class Store:
    """Everything the app remembers."""

    def __init__(self, folder=None):
        """Open the library.

        Arguments:
        folder -- where to keep everything, or None for the usual place
        """
        data = Path(folder or home_folder("XDG_DATA_HOME", ".local/share"))
        config = Path(folder or home_folder("XDG_CONFIG_HOME", ".config"))
        self.data = data  # the folder with the library
        self.settings_file = config / "settings.json"
        self.db = sqlite3.connect(data / "library.db")
        self._prepare()
        self.ai = AiLog(self.db)
        self.settings: dict[str, Any] = dict(DEFAULTS)
        try:
            text = self.settings_file.read_text("utf-8")
            self.settings.update(json.loads(text))
        except (OSError, ValueError):
            pass  # no settings yet, or damaged: start with the defaults
        # Until 1.18.1 the app looked for updates without asking first. Only
        # a no still counts; whoever did not say no is asked now.
        if self.settings.pop("look_for_updates", None) is False:
            self.settings["may_look"] = False

    def _prepare(self):
        """Make the tables, or bring an older library up to date."""
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS categories "
            "(key TEXT PRIMARY KEY, name TEXT)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS talks "
            "(key TEXT PRIMARY KEY, data TEXT)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS summaries "
            "(key TEXT PRIMARY KEY, data TEXT)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS cited "
            "(key TEXT PRIMARY KEY, data TEXT)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS documents "
            "(path TEXT PRIMARY KEY, opened TEXT, data TEXT)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS papers (key TEXT PRIMARY KEY, "
            "checked TEXT, report TEXT, appraisal TEXT DEFAULT '{}', "
            "full_text TEXT DEFAULT '')"
        )
        have = {r[1] for r in self.db.execute("PRAGMA table_info(papers)")}
        for name, kind in _ADDED.items():
            if name not in have:
                self.db.execute(f"ALTER TABLE papers ADD {name} {kind}")
        if "saved" not in have:
            # Older versions put every checked paper here by themselves. 2
            # means "not chosen by the person", so the app can ask.
            self.db.execute("UPDATE papers SET saved = 2")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS reviews "
            "(topic TEXT PRIMARY KEY, made TEXT, data TEXT)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS reading "
            "(path TEXT PRIMARY KEY, page INTEGER, spot REAL)"
        )
        self.db.commit()

    # ---- settings ----
    def save_settings(self, **changes):
        """Change settings and write them to disk.

        Arguments:
        changes -- the settings to change, by name
        """
        self.settings.update(changes)
        part = self.settings_file.with_suffix(".tmp")
        # Only the person may read the file (0o600): it can hold a key.
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        with os.fdopen(os.open(part, flags, 0o600), "w") as f:
            json.dump(self.settings, f, indent=2)
        part.replace(self.settings_file)

    @property
    def watch(self):
        """Return the watch list as (term, reason) pairs."""
        lines = self.settings["watch"].splitlines()
        rows = [line.partition("|") for line in lines if line.strip()]
        return [(a.strip(), b.strip()) for a, _, b in rows]

    # ---- papers ----
    def _change(self, key, **values):
        """Set columns of one paper, and add the paper if it is new.

        Arguments:
        key -- the paper's key
        values -- the columns to set
        """
        self.db.execute(
            "INSERT OR IGNORE INTO papers(key, report) VALUES(?, '')", (key,)
        )
        names = ", ".join(f"{n} = ?" for n in values)
        self.db.execute(
            f"UPDATE papers SET {names} WHERE key = ?",
            (*values.values(), key),
        )
        self.db.commit()

    def keep(self, paper):
        """Put a paper in the person's library.

        Arguments:
        paper -- a paper dictionary
        """
        text = json.dumps(paper)
        self._change(paper_key(paper), paper=text, saved=1, added=now())

    def keep_all(self, papers, pdfs):
        """Put many papers in the library at once.

        Arguments:
        papers -- paper dictionaries that are not known yet
        pdfs -- key -> path of a PDF, for those that have one
        """
        when = now()
        self.db.executemany(
            "INSERT OR IGNORE INTO papers(key, report, paper, saved, added, "
            "pdf) VALUES(?, '', ?, 1, ?, ?)",
            [
                (k, json.dumps(p), when, pdfs.get(k, ""))
                for k, p in ((paper_key(p), p) for p in papers)
            ],
        )
        self.db.commit()

    def put_back(self, key):
        """Put a paper back where it was in the library.

        Arguments:
        key -- the paper's key
        """
        self._change(key, saved=1)

    def take_out(self, key):
        """Take a paper out of the library. Its PDF and notes stay.

        Arguments:
        key -- the paper's key
        """
        self._change(key, saved=0)

    def delete(self, key, pdf=""):
        """Delete everything that is known about a paper.

        Arguments:
        key -- the paper's key
        pdf -- the path of its PDF, to forget the place in it too
        """
        for table in ("papers", "categories", "talks", "summaries", "cited"):
            self.db.execute(f"DELETE FROM {table} WHERE key = ?", (key,))
        self.db.execute("DELETE FROM reading WHERE path = ?", (pdf,))
        self.db.commit()

    def settle_old(self, keep):
        """Decide about papers an older version added by itself.

        Arguments:
        keep -- True to keep them in the library, False to take them out
        """
        self.db.execute(
            "UPDATE papers SET saved = ? WHERE saved = 2", (int(keep),)
        )
        self.db.commit()

    def old_count(self):
        """Return how many papers an older version added by itself."""
        q = "SELECT COUNT(*) FROM papers WHERE saved = 2"
        return self.db.execute(q).fetchone()[0]

    def save_report(self, paper, report, full_text=""):
        """Remember the result of a check. This does not add to the library.

        Arguments:
        paper -- the paper dictionary
        report -- its Report
        full_text -- the text of the PDF, or an empty text to keep the old
        """
        values = {
            "checked": now(),
            "report": json.dumps(asdict(report)),
            "paper": json.dumps(paper),
        }
        if full_text:
            values["full_text"] = full_text
        self._change(paper_key(paper), **values)

    def set_pdf(self, paper, path, full_text=""):
        """Link a PDF to a paper.

        Arguments:
        paper -- the paper dictionary
        path -- where the PDF is
        full_text -- its text, or an empty text for a scan
        """
        self._change(
            paper_key(paper),
            pdf=str(path),
            full_text=full_text,
            paper=json.dumps(paper),
        )

    def move_pdf(self, key, old, new):
        """Note that a PDF was moved. The reading position goes with it.

        Arguments:
        key -- the paper's key
        old, new -- the paths
        """
        q = "UPDATE papers SET pdf = ? WHERE key = ?"
        self.db.execute(q, (new, key))
        self.db.execute("DELETE FROM reading WHERE path = ?", (new,))
        q = "UPDATE reading SET path = ? WHERE path = ?"
        self.db.execute(q, (new, old))
        self.db.commit()

    def drop_pdf(self, key, path):
        """Forget the PDF of a paper, with the text that was read from it.

        Arguments:
        key -- the paper's key
        path -- where the PDF was
        """
        self._change(key, pdf="", full_text="")
        self.db.execute("DELETE FROM reading WHERE path = ?", (path,))
        self.db.commit()

    def save_judgement(self, key, data):
        """Save the person's own opinion of a paper.

        Arguments:
        key -- the paper's key
        data -- a dictionary with "decision" and "notes"
        """
        self._change(key, appraisal=json.dumps(data))

    def entry(self, key):
        """Return what is known about a paper.

        Arguments:
        key -- the paper's key

        Returns:
        An Entry, or None if the app has never kept anything about it.
        """
        q = f"{self._SELECT} WHERE key = ?"
        row = self.db.execute(q, (key,)).fetchone()
        return self._entry(row) if row else None

    def categories(self):
        """Return the categories that the person gave: key -> name."""
        return dict(self.db.execute("SELECT key, name FROM categories"))

    def set_category(self, keys, name):
        """Put papers in a category of the person's own.

        Arguments:
        keys -- the keys of the papers
        name -- the category, or an empty text for none
        """
        for key in keys:
            self.db.execute("DELETE FROM categories WHERE key = ?", (key,))
            if name:
                self.db.execute(
                    "INSERT INTO categories VALUES(?, ?)", (key, name)
                )
        self.db.commit()

    def with_pdf(self):
        """Return every paper with a PDF, also those that were taken out."""
        q = f"{self._SELECT} WHERE pdf > ''"
        return [self._entry(r) for r in self.db.execute(q)]

    def library(self):
        """Return the papers in the library, newest first."""
        q = f"{self._SELECT} WHERE saved > 0 ORDER BY added DESC, rowid DESC"
        return [self._entry(r) for r in self.db.execute(q)]

    def full_text(self, key):
        """Return the text of a paper's PDF, or an empty text.

        Arguments:
        key -- the paper's key
        """
        q = "SELECT full_text FROM papers WHERE key = ?"
        row = self.db.execute(q, (key,)).fetchone()
        return (row[0] if row else "") or ""

    _SELECT = (
        "SELECT key, paper, report, appraisal, pdf, saved, added FROM papers"
    )

    def _entry(self, row):
        """Turn a table row into an Entry.

        Arguments:
        row -- the columns named in _SELECT

        Returns:
        An Entry.
        """
        key, paper, report, judgement, pdf, saved, added = row
        checked = _report(report) if report else None
        known = json.loads(paper) if paper else _from_report(key, checked)
        # A PDF that was moved or removed is not offered for reading.
        there = pdf if pdf and Path(pdf).is_file() else ""
        own = json.loads(judgement or "{}")
        return Entry(key, known, checked, own, there, saved > 0, added)

    # ---- earlier searches and reading ----
    def talk(self, key):
        """Return the questions and answers about a paper.

        Arguments:
        key -- the paper's key
        """
        q = "SELECT data FROM talks WHERE key = ?"
        row = self.db.execute(q, (key,)).fetchone()
        return json.loads(row[0]) if row else []

    def save_talk(self, key, entries):
        """Remember the questions and answers about a paper.

        Arguments:
        key -- the paper's key
        entries -- the list from talk_vm.py
        """
        self.db.execute(
            "INSERT OR REPLACE INTO talks VALUES(?, ?)",
            (key, json.dumps(entries)),
        )
        self.db.commit()

    def summary(self, key):
        """Return the summary of a paper that was made before.

        Arguments:
        key -- the paper's key

        Returns:
        The dictionary from summary_vm.py, empty if there is none.
        """
        q = "SELECT data FROM summaries WHERE key = ?"
        row = self.db.execute(q, (key,)).fetchone()
        return json.loads(row[0]) if row else {}

    def save_summary(self, key, data):
        """Remember the summary of a paper.

        Arguments:
        key -- the paper's key
        data -- the dictionary from summary_vm.py
        """
        self.db.execute(
            "INSERT OR REPLACE INTO summaries VALUES(?, ?)",
            (key, json.dumps(data)),
        )
        self.db.commit()

    def cited(self, key):
        """Return the references of a paper that were read before.

        Arguments:
        key -- the paper's key

        Returns:
        A list of dictionaries from cited.py, or None if never read.
        """
        q = "SELECT data FROM cited WHERE key = ?"
        row = self.db.execute(q, (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def save_cited(self, key, items):
        """Remember the references of a paper.

        Arguments:
        key -- the paper's key
        items -- a list of dictionaries from cited.py
        """
        self.db.execute(
            "INSERT OR REPLACE INTO cited VALUES(?, ?)",
            (key, json.dumps(items)),
        )
        self.db.commit()

    # ---- own documents ----
    def documents(self):
        """Return (path, when it was opened, settings) of the documents that
        the person writes, the last one first.
        """
        q = "SELECT path, opened, data FROM documents ORDER BY opened DESC"
        return [(p, o, json.loads(d)) for p, o, d in self.db.execute(q)]

    def document(self, path):
        """Return the settings of a document, empty if it is not known.

        Arguments:
        path -- the file
        """
        q = "SELECT data FROM documents WHERE path = ?"
        row = self.db.execute(q, (str(path),)).fetchone()
        return json.loads(row[0]) if row else {}

    def save_document(self, path, data):
        """Remember a document and its settings.

        Arguments:
        path -- the file
        data -- the settings, such as the style of its references
        """
        # With seconds: two documents can be opened in one minute.
        self.db.execute(
            "INSERT OR REPLACE INTO documents VALUES(?, ?, ?)",
            (str(path), datetime.now().isoformat(), json.dumps(data)),
        )
        self.db.commit()

    def move_document(self, old, new, title):
        """Note that a document was moved. Its settings go with it.

        Arguments:
        old, new -- the paths
        title -- what it is called, if it has no title yet
        """
        data = self.document(old)
        data.setdefault("title", title)
        q = "SELECT opened FROM documents WHERE path = ?"
        row = self.db.execute(q, (str(old),)).fetchone()
        when = row[0] if row else datetime.now().isoformat()
        self.db.execute("DELETE FROM documents WHERE path = ?", (str(old),))
        self.db.execute(
            "INSERT OR REPLACE INTO documents VALUES(?, ?, ?)",
            (str(new), when, json.dumps(data)),
        )
        self.db.commit()

    def leave_project(self, project):
        """Let the documents of a project go on without it.

        Arguments:
        project -- its number
        """
        for path, _, data in self.documents():
            if data.get("project") == project:
                q = "UPDATE documents SET data = ? WHERE path = ?"
                text = json.dumps({**data, "project": 0})
                self.db.execute(q, (text, path))
        self.db.commit()

    def forget_document(self, path):
        """Take a document off the list. The file itself stays.

        Arguments:
        path -- the file
        """
        self.db.execute("DELETE FROM documents WHERE path = ?", (str(path),))
        self.db.commit()

    # ---- earlier searches ----
    def save_search(self, topic, data):
        """Remember a search.

        Arguments:
        topic -- what was typed
        data -- the words and the papers
        """
        self.db.execute(
            "INSERT OR REPLACE INTO reviews VALUES(?, ?, ?)",
            (topic, now(), json.dumps(data)),
        )
        self.db.commit()

    def searches(self):
        """Return the topics searched before, newest first."""
        q = "SELECT topic FROM reviews ORDER BY made DESC"
        return [r[0] for r in self.db.execute(q)]

    def search(self, topic):
        """Return an earlier search, or None.

        Arguments:
        topic -- what was typed
        """
        q = "SELECT data FROM reviews WHERE topic = ?"
        row = self.db.execute(q, (topic,)).fetchone()
        return json.loads(row[0]) if row else None

    def spot(self, path):
        """Return where the person stopped reading.

        Arguments:
        path -- the PDF

        Returns:
        (page, spot): the page from 0 with how far down it (14.5 is halfway
        page 15), and the place in the book view from 0 (start) to 1 (end).
        """
        q = "SELECT page, spot FROM reading WHERE path = ?"
        return self.db.execute(q, (path,)).fetchone() or (0, 0.0)

    def save_spot(self, path, page, spot):
        """Remember where the person stopped reading.

        Arguments:
        path, page, spot -- as in spot()
        """
        self.db.execute(
            "INSERT OR REPLACE INTO reading VALUES(?, ?, ?)",
            (path, page, spot),
        )
        self.db.commit()


def _report(text):
    """Read a stored Report.

    Arguments:
    text -- the Report as JSON

    Returns:
    A Report.
    """
    data = json.loads(text)
    data["findings"] = [
        Finding(
            **{
                **f,
                "level": Level(f["level"]),
                # Reports of 1.17.0 and older did not keep these.
                "looks": [Look(**one) for one in f.get("looks", [])],
            }
        )
        for f in data["findings"]
    ]
    return Report(**data)


def _from_report(key, report):
    """Describe a paper from an older library, which kept only the Report.

    Arguments:
    key -- the paper's key
    report -- its Report, or None

    Returns:
    A paper dictionary.
    """
    r = report or Report()
    names = [n.strip() for n in r.authors.split(",") if n.strip()]
    texts = "abstract type status volume issue first last page copy".split()
    return {
        **dict.fromkeys(texts, ""),
        "id": key,
        "doi": r.doi,
        "title": r.title or key,
        "authors": names,
        "year": r.year,
        "journal": r.journal,
        "cited": 0,
        "free": False,
        "pdfs": [],
        "sources": ["OpenAlex"],
    }
