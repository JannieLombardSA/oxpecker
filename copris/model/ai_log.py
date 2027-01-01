"""MODEL: a record of what artificial intelligence was used for.

Lines are only ever added, and never changed. The person can delete the whole
record; one line then says when that was done, because a review would otherwise
claim that no AI was used. The person is told about the record where the AI
is used, and it is written in the report of a review. It only knows what was
done inside the app.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from .words import count, say

# What it can be used for. The words are in the language file under "ai.what".
SUMMARY, QUESTION, EXPLAIN = "summary", "question", "explain"
COPIED, KEPT = "copied", "kept"
CLEARED = "cleared"  # the record was deleted

_BEFORE = "ai.before"  # what is said of things from before the record began


class AiLog:
    """The record, in the library's database."""

    def __init__(self, db: sqlite3.Connection) -> None:
        """Open the record, and start it if there is none.

        Arguments:
        db -- the open database of the Store
        """
        self.db = db
        q = "SELECT 1 FROM sqlite_master WHERE name = 'ai_uses'"
        if not db.execute(q).fetchone():
            db.execute(
                "CREATE TABLE ai_uses (at TEXT, key TEXT, title TEXT, "
                "what TEXT, by TEXT, detail TEXT)"
            )
            self._take_over()
            db.commit()

    def _take_over(self) -> None:
        """Take over what was kept with the papers before there was a record.

        An answer from that time has no date, and does not say which model
        gave it.
        """
        for key, data in self.db.execute("SELECT * FROM summaries").fetchall():
            kept = json.loads(data)
            if kept.get("parts"):
                line = (key, SUMMARY, kept.get("by", ""), say(_BEFORE))
                self._write(kept.get("when", ""), line[0], "", *line[1:])
        for key, data in self.db.execute("SELECT * FROM talks").fetchall():
            for entry in json.loads(data):
                if entry.get("said") or (
                    entry.get("points") and not entry.get("near")
                ):
                    what = EXPLAIN if entry.get("text") else QUESTION
                    asked = f"{entry['question']} ({say(_BEFORE)})"
                    self._write("", key, "", what, "", asked)

    def _write(self, *line: str) -> None:
        """Add a line.

        Arguments:
        line -- at, key, title, what, by and detail
        """
        self.db.execute("INSERT INTO ai_uses VALUES(?, ?, ?, ?, ?, ?)", line)

    def add(
        self, key: str, title: str, what: str, by: str, detail: str = ""
    ) -> None:
        """Record one use.

        Arguments:
        key -- the paper's key
        title -- its title
        what -- one of the names at the top of this file
        by -- the name of the model
        detail -- for example the question
        """
        at = datetime.now().strftime("%Y-%m-%d %H:%M")
        self._write(at, key, title, what, by, " ".join(detail.split()))
        self.db.commit()

    @property
    def size(self) -> int:
        """Return how many lines there are since it was deleted last."""
        q = "SELECT COUNT(*) FROM ai_uses WHERE what != ?"
        return self.db.execute(q, (CLEARED,)).fetchone()[0]

    def clear(self) -> None:
        """Delete every line, and note that this was done."""
        gone = self.size
        self.db.execute("DELETE FROM ai_uses WHERE what != ?", (CLEARED,))
        words = count("ai.cleared_lines", gone)
        self.add("", say("ai.all_papers"), CLEARED, "", words)

    def uses(
        self, titles: dict[str, str] | None = None
    ) -> list[tuple[str, str, str, str, str]]:
        """Return what was recorded, oldest first.

        Arguments:
        titles -- paper key -> title, to get only the uses for these papers,
            or None for all papers

        Returns:
        A list of (when, title, what in words, model, detail).
        """
        q = "SELECT at, key, title, what, by, detail FROM ai_uses"
        out = []
        for at, key, title, what, by, detail in self.db.execute(q):
            # That the record was deleted concerns every paper.
            if titles is None or key in titles or what == CLEARED:
                title = title or (titles or {}).get(key) or key
                out.append((at, title, say(f"ai.what.{what}"), by, detail))
        return sorted(out, key=lambda line: line[0])
