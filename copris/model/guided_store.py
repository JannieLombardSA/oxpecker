"""MODEL: keeps guided reviews on this computer, with a full record.

Every action is added to a log that is never changed. That is what lets
someone else see how each decision was made.
"""

import json

from . import guided
from .review import paper_key
from .store import now

_FIELDS = "key, paper, first, first_reason, second, final, final_reason"


class GuidedStore:
    """The guided reviews in the library's database."""

    def __init__(self, db):
        """Open the tables, and make them if needed.

        Arguments:
        db -- the open database of the Store
        """
        self.db = db
        db.execute(
            "CREATE TABLE IF NOT EXISTS guided "
            "(id INTEGER PRIMARY KEY, changed TEXT, data TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS guided_records (review INTEGER, "
            "key TEXT, paper TEXT, first TEXT DEFAULT '', "
            "first_reason TEXT DEFAULT '', second TEXT DEFAULT '', "
            "final TEXT DEFAULT '', final_reason TEXT DEFAULT '', "
            "judge TEXT DEFAULT '{}', notes TEXT DEFAULT '{}', "
            "PRIMARY KEY (review, key))"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS guided_log "
            "(review INTEGER, at TEXT, what TEXT, detail TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS guided_tried "
            "(review INTEGER PRIMARY KEY, papers TEXT)"
        )
        db.commit()

    def keep_tried(self, review, papers):
        """Keep what the last search found, until it is used.

        Arguments:
        review -- its number
        papers -- the paper dictionaries; an empty list forgets them
        """
        self.db.execute(
            "INSERT OR REPLACE INTO guided_tried VALUES(?, ?)",
            (review, json.dumps(papers)),
        )
        self.db.commit()

    def tried(self, review):
        """Return the papers of the last search that is not used yet.

        Arguments:
        review -- its number
        """
        q = "SELECT papers FROM guided_tried WHERE review = ?"
        found = self.db.execute(q, (review,)).fetchone()
        return json.loads(found[0]) if found else []

    def create(self, name, kind=guided.SYSTEMATIC):
        """Start a review.

        Arguments:
        name -- what the person calls it
        kind -- one of guided.KINDS

        Returns:
        Its number.
        """
        data = json.dumps(guided.new_review(name, kind))
        done = self.db.execute(
            "INSERT INTO guided(changed, data) VALUES(?, ?)", (now(), data)
        )
        self.log(done.lastrowid, "started", name)
        return done.lastrowid

    def all(self):
        """Return (number, changed, content) of every review, newest first."""
        q = "SELECT id, changed, data FROM guided ORDER BY changed DESC"
        return [(i, c, json.loads(d)) for i, c, d in self.db.execute(q)]

    def delete(self, review):
        """Delete a review with its whole record.

        Arguments:
        review -- its number
        """
        for table in ("guided_records", "guided_log", "guided_tried"):
            q = f"DELETE FROM {table} WHERE review = ?"
            self.db.execute(q, (review,))
        self.db.execute("DELETE FROM guided WHERE id = ?", (review,))
        self.db.commit()

    def load(self, review):
        """Return the content of a review.

        Arguments:
        review -- its number
        """
        q = "SELECT data FROM guided WHERE id = ?"
        data = json.loads(self.db.execute(q, (review,)).fetchone()[0])
        # A review of an older version did not plan how to combine results.
        return {**guided.new_review(""), "combine": "", **data}

    def save(self, review, data):
        """Save the content of a review.

        Arguments:
        review -- its number
        data -- the content
        """
        self.db.execute(
            "UPDATE guided SET changed = ?, data = ? WHERE id = ?",
            (now(), json.dumps(data), review),
        )
        self.db.commit()

    def log(self, review, what, detail=""):
        """Add a line to the record of a review.

        Arguments:
        review -- its number
        what -- a short name for the action
        detail -- what was decided, and about which paper
        """
        self.db.execute(
            "INSERT INTO guided_log VALUES(?, ?, ?, ?)",
            (review, now(), what, detail),
        )
        self.db.commit()

    def read_log(self, review):
        """Return the record of a review as (at, what, detail) lines.

        Arguments:
        review -- its number
        """
        q = "SELECT at, what, detail FROM guided_log WHERE review = ?"
        return list(self.db.execute(q, (review,)))

    def papers(self, review):
        """Return the papers of a review, to recognise doubles.

        Arguments:
        review -- its number

        Returns:
        A guided.Known.
        """
        q = "SELECT paper FROM guided_records WHERE review = ?"
        rows = self.db.execute(q, (review,))
        return guided.Known(json.loads(r[0]) for r in rows)

    def add(self, review, papers, group=guided.DATABASES):
        """Add papers to a review. Papers already in it stay as they are.

        Arguments:
        review -- its number
        papers -- paper dictionaries, best match first
        group -- guided.DATABASES or OTHER: where they come from

        Returns:
        How many were new.
        """
        have, new = self.papers(review), 0
        for p in papers:
            # Titles are compared as well, so a copy without a DOI is found.
            # With "plain", a person compared it with its namesake already.
            if "plain" not in p:
                if have.has(p):
                    continue
                if not p["doi"] and have.namesake(p):
                    p = have.apart(p)
            p = {**p, "group": group}
            have.add(p)
            self.db.execute(
                "INSERT OR IGNORE INTO guided_records(review, key, paper) "
                "VALUES(?, ?, ?)",
                (review, paper_key(p), json.dumps(p)),
            )
            new += 1
        self.db.commit()
        return new

    def records(self, review):
        """Return the papers of a review, in the order they are shown.

        Arguments:
        review -- its number

        Returns:
        A list of dictionaries: key, paper, first, first_reason, check,
        final, final_reason, judge and notes.
        """
        q = (
            f"SELECT {_FIELDS}, judge, notes FROM guided_records "
            "WHERE review = ? ORDER BY rowid"
        )
        names = "key paper first first_reason check final final_reason"
        out = []
        for row in self.db.execute(q, (review,)):
            record = dict(zip(names.split(), row))
            record["paper"] = json.loads(record["paper"])
            record["judge"] = json.loads(row[7])
            record["notes"] = json.loads(row[8])
            out.append(record)
        return out

    def decide(self, review, key, **values):
        """Save a decision about one paper, and write it in the record.

        Arguments:
        review -- the review's number
        key -- the paper's key
        values -- the columns to set: first, first_reason, second, final,
            final_reason, judge or notes
        """
        plain = {
            k: json.dumps(v) if isinstance(v, dict) else v
            for k, v in values.items()
        }
        names = ", ".join(f"{k} = ?" for k in plain)
        self.db.execute(
            f"UPDATE guided_records SET {names} WHERE review = ? AND key = ?",
            (*plain.values(), review, key),
        )
        shown = ", ".join(f"{k}: {v}" for k, v in plain.items() if v)
        self.log(review, "decided", f"{key} | {shown or 'undone'}")
