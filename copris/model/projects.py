"""MODEL: research projects, in which everything on a question lives together.

A project has papers, notes and statements. A statement is something the
person wants to write, such as "Black rhinos prefer thicket in the dry
season". The sentences from papers that support or contradict it hang under
it, and the app watches whether they still hold: a paper can be retracted
later, and a statement can rest on one paper only.
"""

import calendar
import json
import re
import uuid
from html import escape

from . import references, sections
from .findings import Level
from .store import now
from .words import count, say

MINE, AI, PAPER = "mine", "ai", "paper"  # who wrote a note
FOR, AGAINST = "for", "against"
# "Clark et al. (2005)", "Smit and Nel (1999)", "(Clark, 2005", "Nel (2001)"
_NAME = (
    r"(?:(?:[Vv]an|[Vv]on|[Dd]er?|[Dd]en|[Dd]u|[Ll]a|[Ll]e) )*"
    r"[A-Z][\w'\u2019-]+"
)
_STUDY = re.compile(
    rf"(?:({_NAME}(?: et al\.?| (?:and|&) {_NAME})),? \(?"
    rf"|({_NAME}) \(|\(({_NAME}),? )((?:18|19|20)\d\d)\b"
)
_EMPTY = {
    "name": "",
    "question": "",
    "style": references.START,
    "notes": [],
    "statements": [],
    "sections": [],  # the person's own, see sections.py
    "paper_sections": {},  # paper -> its sections
    "kept": {},  # facts of papers that were taken out but are still quoted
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

    def delete(self, number):
        """Delete a project. Its papers stay in the library.

        Arguments:
        number -- its number
        """
        q = "DELETE FROM project_papers WHERE project = ?"
        self.db.execute(q, (number,))
        self.db.execute("DELETE FROM projects WHERE id = ?", (number,))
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


def second_hand(text, facts):
    """Find the studies of others that a passage reports.

    "Clark et al. (2005) showed" in a paper by De Swardt is what Clark
    found. Citing only De Swardt for it would give the credit to the wrong
    person.

    Arguments:
    text -- the passage
    facts -- the CSL-JSON of the paper it stands in

    Returns:
    A list of names with years, such as "Clark et al. 2005".
    """
    own = {
        f"{a.get('non-dropping-particle', '')} {a['family']}".strip().lower()
        for a in facts.get("author", [])
    }
    out = []
    for pair, before, inside, year in _STUDY.findall(" ".join(text.split())):
        name = pair or before or inside
        # "Clark et al.", "Smit and Nel" -> "clark", "smit"
        first = re.split(r" et al| and | & ", name)[0].lower()
        itself = first in own and year == references.year_of(facts)
        if not itself and first.capitalize() not in calendar.month_name:
            out.append(f"{name} {year}")
    return list(dict.fromkeys(out))


def note_html(note, cited):
    """Write one note with its citation.

    Arguments:
    note -- the note
    cited -- its citation as HTML, or an empty text

    Returns:
    HTML. The words of a paper stand in quotation marks, and a summary by
    the model is marked, so it stays clear who said what.
    """
    text = escape(note["text"]).replace("\n", "<br>")
    if note["kind"] == PAPER:
        text = f"\u201c{text}\u201d"
    elif note["kind"] == AI:
        text = f"<b>{escape(say('project.kind.ai'))}:</b> {text}"
    return f"<p>{text}{' ' if cited else ''}{cited}</p>"


def _statement_html(s, sources, cite, level):
    """Write one statement with the sentences that belong to it.

    Arguments:
    s -- the statement
    sources -- key -> facts
    cite -- gives the citation for a quote
    level -- the level of its heading

    Returns:
    HTML.
    """
    out = [f"<h{level}>{escape(s['text'])}</h{level}>"]
    for side in (FOR, AGAINST):
        mine = [e for e in s["evidence"] if e["side"] == side]
        mine = [e for e in mine if e["key"] in sources]
        if mine:
            words = escape(say(f"project.{side}"))
            out.append(f"<p><b>{words}</b></p>")
        for e in mine:
            out.append(f"<p>\u201c{escape(e['quote'])}\u201d {cite(e)}</p>")
    return "".join(out)


def written(data, sources, cite, listed, parts, chosen=sections.ALL):
    """Write a project, or a section of it, as a document.

    Arguments:
    data -- the content of the project
    sources -- key -> facts of everything that can be cited
    cite -- gives the citation for a note or a quote in the chosen style
    listed -- the reference list as HTML
    parts -- what goes in: "statements" and "notes", or one of them
    chosen -- a section, or sections.ALL

    Returns:
    HTML.
    """

    def places(item):
        """Return the section of a note or statement, as a list.

        Arguments:
        item -- the note or statement
        """
        return [sections.of_note(data, item)]

    out = [f"<h1>{escape(data['name'])}</h1>"]
    if data["question"]:
        out.append(f"<p><i>{escape(data['question'])}</i></p>")
    names = {s["id"]: s["name"] for s in data["sections"]}
    level = 3 if names else 2  # a section has its own heading above
    every = [(i, n) for n in parts for i in data[n]]
    found = sections.grouped(data, every, lambda x: places(x[0]), chosen)
    for one, items in found:
        if names:
            name = names.get(one, say("section.none"))
            out.append(f"<h2>{escape(name)}</h2>")
        said = [i for i, n in items if n == "statements"]
        notes = [i for i, n in items if n == "notes"]
        out += [_statement_html(s, sources, cite, level) for s in said]
        if notes and "statements" in parts:
            words = escape(say("project.notes"))
            out.append(f"<h{level}>{words}</h{level}>")
        out += [note_html(n, cite(n)) for n in notes]
    if listed:
        out.append(f"<h2>{escape(say('refs.title'))}</h2>{listed}")
    return "".join(out)
