"""MODEL: research projects, in which everything on a question lives together.

A project has papers, notes and statements. A statement is something the
person wants to write, such as "Black rhinos prefer thicket in the dry
season". The sentences from papers that support or contradict it hang under
it, and the app watches whether they still hold: a paper can be retracted
later, and a statement can rest on one paper only.
"""

import json
import uuid
from html import escape

from . import references
from .findings import Level
from .store import now
from .words import count, say

MINE, AI, PAPER = "mine", "ai", "paper"  # who wrote a note
FOR, AGAINST = "for", "against"
_EMPTY = {
    "name": "",
    "question": "",
    "style": references.START,
    "notes": [],
    "statements": [],
}


def new_id():
    """Return a name for a note or statement that no other one has."""
    return uuid.uuid4().hex[:12]


class ProjectStore:
    """Keeps the projects in the library file."""

    def __init__(self, db):
        """Make the tables if they are not there.

        Arguments:
        db -- the open library file
        """
        self.db = db
        db.execute(
            "CREATE TABLE IF NOT EXISTS projects "
            "(id INTEGER PRIMARY KEY, changed TEXT, data TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS project_papers (project INTEGER, "
            "key TEXT, paper TEXT, facts TEXT, added TEXT, "
            "PRIMARY KEY (project, key))"
        )
        db.commit()

    def all(self):
        """Return (id, changed, data) of every project, newest first."""
        q = "SELECT id, changed, data FROM projects ORDER BY changed DESC"
        return [
            (i, changed, {**_EMPTY, **json.loads(data)})
            for i, changed, data in self.db.execute(q)
        ]

    def create(self, name):
        """Start a project.

        Arguments:
        name -- what the person calls it

        Returns:
        Its number.
        """
        data = json.dumps({**_EMPTY, "name": name})
        cursor = self.db.execute(
            "INSERT INTO projects(changed, data) VALUES(?, ?)", (now(), data)
        )
        self.db.commit()
        return cursor.lastrowid

    def load(self, number):
        """Return the content of a project.

        Arguments:
        number -- its number
        """
        q = "SELECT data FROM projects WHERE id = ?"
        row = self.db.execute(q, (number,)).fetchone()
        return {**json.loads(json.dumps(_EMPTY)), **json.loads(row[0])}

    def save(self, number, data):
        """Save the content of a project.

        Arguments:
        number -- its number
        data -- its content
        """
        self.db.execute(
            "UPDATE projects SET changed = ?, data = ? WHERE id = ?",
            (now(), json.dumps(data), number),
        )
        self.db.commit()

    # ---- papers ----
    def papers(self, number):
        """Return the papers of a project, in the order they were added.

        Arguments:
        number -- its number

        Returns:
        A dictionary: key -> (paper, facts for its reference).
        """
        q = (
            "SELECT key, paper, facts FROM project_papers "
            "WHERE project = ? ORDER BY added, rowid"
        )
        return {
            key: (json.loads(paper), json.loads(facts))
            for key, paper, facts in self.db.execute(q, (number,))
        }

    def add(self, number, key, paper, facts):
        """Put a paper in a project. Nothing changes if it is there.

        Arguments:
        number -- the project
        key -- the paper's key
        paper -- the paper dictionary
        facts -- its CSL-JSON
        """
        self.db.execute(
            "INSERT OR IGNORE INTO project_papers VALUES(?, ?, ?, ?, ?)",
            (number, key, json.dumps(paper), json.dumps(facts), now()),
        )
        self.db.commit()

    def set_facts(self, number, key, facts):
        """Change the facts for a reference.

        Arguments:
        number -- the project
        key -- the paper's key
        facts -- its CSL-JSON
        """
        self.db.execute(
            "UPDATE project_papers SET facts = ? "
            "WHERE project = ? AND key = ?",
            (json.dumps(facts), number, key),
        )
        self.db.commit()

    def remove(self, number, key):
        """Take a paper out of a project. It stays in the library.

        Arguments:
        number -- the project
        key -- the paper's key
        """
        self.db.execute(
            "DELETE FROM project_papers WHERE project = ? AND key = ?",
            (number, key),
        )
        self.db.commit()


def cite_short(facts):
    """Return a short name for a paper, such as "Lombard et al. 2026".

    Arguments:
    facts -- its CSL-JSON
    """
    names = [a["family"] for a in facts.get("author", [])]
    if not names:
        who = facts.get("title", "")[:40]
    elif len(names) > 2:
        who = f"{names[0]} et al."
    else:
        who = f" {say('word.and')} ".join(names)
    return f"{who} {references.year_of(facts)}".strip()


def health(statement, papers, reports):
    """Say how well a statement stands. Never whether it is true.

    Arguments:
    statement -- one statement of the project
    papers -- from ProjectStore.papers()
    reports -- key -> Report, or None if the paper was never checked

    Returns:
    A list of (tone, sentence): "danger", "warn" or "good".
    """
    out = []
    mine = [e for e in statement["evidence"] if e["key"] in papers]
    support = {e["key"] for e in mine if e["side"] == FOR}
    against = {e["key"] for e in mine if e["side"] == AGAINST}
    for key in support | against:
        report = reports.get(key)
        if report and report.level >= Level.SERIOUS:
            name = cite_short(papers[key][1])
            out.append(
                (
                    "danger",
                    say("project.bad", name=name, what=report.verdict),
                )
            )
    if not support:
        out.append(("warn", say("project.no_support")))
    elif len(support) == 1:
        out.append(("warn", say("project.one_paper")))
    if against:
        out.append(("warn", count("project.against_it", len(against))))
    if len(support) > 1:
        out.append(("good", count("project.supported", len(support))))
    return out


def unused(data, papers):
    """Return the papers that no statement uses.

    Arguments:
    data -- the content of the project
    papers -- from ProjectStore.papers()

    Returns:
    A list of keys.
    """
    used = {e["key"] for s in data["statements"] for e in s["evidence"]}
    return [key for key in papers if key not in used]


def outline(data, papers, cite, listed):
    """Write the outline of a chapter.

    Arguments:
    data -- the content of the project
    papers -- from ProjectStore.papers()
    cite -- gives the citation for (key, page) in the chosen style
    listed -- the reference list as HTML

    Returns:
    HTML. Who said what stays clear: quotes stand in quotation marks with
    their page, and summaries by the model are marked.
    """
    out = [f"<h1>{escape(data['name'])}</h1>"]
    if data["question"]:
        out.append(f"<p><i>{escape(data['question'])}</i></p>")
    for s in data["statements"]:
        out.append(f"<h2>{escape(s['text'])}</h2>")
        for side in (FOR, AGAINST):
            mine = [
                e
                for e in s["evidence"]
                if e["side"] == side and e["key"] in papers
            ]
            if mine:
                out.append(f"<h3>{escape(say(f'project.{side}'))}</h3>")
            for e in mine:
                where = cite(e["key"], e.get("page"))
                quote = escape(e["quote"])
                out.append(f"<p>\u201c{quote}\u201d {where}</p>")
    if data["notes"]:
        out.append(f"<h2>{escape(say('project.notes'))}</h2>")
    for n in data["notes"]:
        where = ""
        if n.get("key") in papers:
            where = " " + cite(n["key"], n.get("page"))
        kind = escape(say(f"project.kind.{n['kind']}"))
        text = escape(n["text"]).replace("\n", "<br>")
        out.append(f"<p><b>{kind}:</b> {text}{where}</p>")
    if listed:
        out.append(f"<h2>{escape(say('refs.title'))}</h2>{listed}")
    return "".join(out)
