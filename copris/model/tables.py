"""MODEL: lets a person look into the database, and change it within limits.

What identifies a row, what the app works out by itself and what is a record
of what happened can't be changed. The rest can, but a number stays a number
and a choice stays one of the choices, so the app can always read it again.
"""

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from . import filing

_FILE = Path(__file__).parent.parent / "data" / "tables.json"
TABLES = json.loads(_FILE.read_text("utf-8"))
TABLES.pop("about")
_SHORT = 160  # letters of a value that the table shows
_KEPT = 10  # backups made by the app itself that are kept
EDITED = "edited"  # how a change is called in the record of a review


@dataclass
class Field:
    """One value in a row, which can be deep inside a column."""

    column: str
    path: tuple  # the names and numbers that lead to it, inside the column
    value: object
    locked: bool

    @property
    def name(self):
        """Return for example "data > notes > 1 > text"."""
        # People count from 1.
        steps = [p + 1 if isinstance(p, int) else p for p in self.path]
        return " \u203a ".join(map(str, [self.column, *steps]))


def _walk(value, path=()):
    """Go through everything inside a value.

    Arguments:
    value -- what json.loads() gave
    path -- how it was reached

    Yields:
    (path, value) of each text, number, yes or no, and empty value.
    """
    if isinstance(value, dict):
        for name, inside in value.items():
            yield from _walk(inside, (*path, name))
    elif isinstance(value, list):
        for i, inside in enumerate(value):
            yield from _walk(inside, (*path, i))
    else:
        yield path, value


def _inside(text):
    """Return the content of a column that holds JSON.

    Arguments:
    text -- what is in the column

    Returns:
    A dictionary or list, or None if it is ordinary text or a number.
    """
    if not isinstance(text, str) or text[:1] not in ("{", "["):
        return None
    try:
        out = json.loads(text)
    except ValueError:
        return None  # a text that happens to start like this
    return out if isinstance(out, (dict, list)) else None


def _sql(place, table="t"):
    """Return the SQL that finds what a column of the page shows.

    Arguments:
    place -- a column, "column.name" for something inside it, or a
        dictionary that says in which other table it is
    table -- the short name of the table it is in
    """
    if isinstance(place, dict):
        value = _sql(place["show"], "o")
        return (
            f"(SELECT {value} FROM {place['of']} o "
            f"WHERE o.{place['where']} = t.{place['is']})"
        )
    column, _, name = place.partition(".")
    whole = f"{table}.{column}"
    if not name:
        return whole
    # One damaged row must not hide all the others.
    return (
        f"(CASE WHEN json_valid({whole}) "
        f"THEN json_extract({whole}, '$.{name}') END)"
    )


def is_locked(table, column, path=()):
    """Return True if a value can't be changed by hand.

    Arguments:
    table -- the name of the table
    column -- the column
    path -- where it is inside the column
    """
    here = [column, *("*" if isinstance(p, int) else p for p in path)]
    for rule in TABLES[table]["locked"]:
        parts = rule.split(".")
        if here[: len(parts)] == parts:
            return True
    return False


def fit(old, text, choices=None):
    """Turn what was typed into the same kind of value as before.

    Arguments:
    old -- the value there is now
    text -- what was typed
    choices -- the only values that are allowed, or None

    Returns:
    The new value.

    Raises:
    ValueError if it does not fit. Its words are a name in "data.wrong".
    """
    if isinstance(old, bool):
        words = {"true": True, "false": False}
        if text.strip().lower() not in words:
            raise ValueError("yes_no")
        return words[text.strip().lower()]
    if isinstance(old, (int, float)):
        try:
            new = type(old)(text.strip())
        except ValueError:
            raise ValueError("number") from None
    elif old is None:
        # An empty value has no kind. A number is what it was meant for.
        new = int(text) if text.strip().isdigit() else text
    else:
        new = text
    if choices is not None and new not in choices:
        raise ValueError("choice")
    return new


class Tables:
    """The tables of the database, as a person can see them."""

    def __init__(self, db):
        """Remember the database.

        Arguments:
        db -- the open database
        """
        self.db = db
        self.undos = []  # (table, number of the row, column, text before)

    # ---- looking ----
    def names(self):
        """Return (table, number of rows) of every table that is known."""
        q = "SELECT name FROM sqlite_master WHERE type = 'table'"
        have = {n for (n,) in self.db.execute(q)}
        return [(t, self._count(t)) for t in TABLES if t in have]

    def _count(self, table):
        """Return how many rows a table has.

        Arguments:
        table -- its name
        """
        return self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def rows(self, table, words="", whole=False):
        """Return the rows of a table.

        Arguments:
        table -- its name
        words -- a text that must be in one of the columns that are shown
        whole -- True for the whole values and not only the start of them

        Returns:
        (names of the columns, rows). The first value of each row is its
        number in the database.
        """
        show = {n: _sql(p) for n, p in TABLES[table]["show"].items()}
        cut = "{}" if whole else f"substr({{}}, 1, {_SHORT})"
        cells = ", ".join(cut.format(sql) for sql in show.values())
        q = f"SELECT rowid, {cells} FROM {table} t"
        values = ()
        if words:
            # "%" and "_" mean something else in LIKE.
            safe = words.replace("\\", "\\\\")
            safe = safe.replace("%", "\\%").replace("_", "\\_")
            like = " OR ".join(
                f"{sql} LIKE ? ESCAPE '\\'" for sql in show.values()
            )
            q += f" WHERE {like}"
            values = (f"%{safe}%",) * len(show)
        rows = self.db.execute(f"{q} ORDER BY rowid DESC", values).fetchall()
        return list(show), rows

    def _columns(self, table):
        """Return the names of the columns of a table.

        Arguments:
        table -- its name
        """
        return [r[1] for r in self.db.execute(f"PRAGMA table_info({table})")]

    def _cell(self, table, row, column):
        """Return what is in one cell.

        Arguments:
        table, row, column -- which one
        """
        q = f'SELECT "{column}" FROM {table} WHERE rowid = ?'
        found = self.db.execute(q, (row,)).fetchone()
        if not found:
            raise ValueError("gone")
        return found[0]

    def fields(self, table, row):
        """Return every value in a row.

        Arguments:
        table -- the table
        row -- the number of the row

        Returns:
        A list of Field.
        """
        out = []
        for column in self._columns(table):
            text = self._cell(table, row, column)
            inside = _inside(text)
            if inside is None:
                locked = is_locked(table, column)
                out.append(Field(column, (), text, locked))
                continue
            for path, value in _walk(inside):
                locked = is_locked(table, column, path)
                out.append(Field(column, path, value, locked))
        return out

    # ---- changing ----
    def choices(self, table, field):
        """Return the values a field can have, or None for any.

        Arguments:
        table -- the table
        field -- the Field
        """
        rule = ".".join(map(str, [field.column, *field.path]))
        return TABLES[table]["choices"].get(rule)

    def change(self, table, row, field, text):
        """Change one value.

        Arguments:
        table -- the table
        row -- the number of the row
        field -- the Field
        text -- what was typed

        Raises:
        ValueError if it may not be changed or does not fit. Its words are a
        name in "data.wrong".
        """
        if is_locked(table, field.column, field.path):
            raise ValueError("locked")
        before = self._cell(table, row, field.column)
        new = fit(field.value, text, self.choices(table, field))
        after = new
        if field.path:
            whole = json.loads(before)
            place = whole
            for step in field.path[:-1]:
                place = place[step]
            if place[field.path[-1]] != field.value:
                raise ValueError("moved")  # the app changed it meanwhile
            place[field.path[-1]] = new
            after = json.dumps(whole)
        elif before != field.value:
            raise ValueError("moved")
        self._write(table, row, field.column, after)
        self.undos.append((table, row, field.column, before))
        self._record(table, row, f"{field.name}: {field.value} \u2192 {new}")

    def undo(self):
        """Take back the last change that was made by hand.

        Raises:
        ValueError if the row is gone. Its words are a name in "data.wrong".
        """
        table, row, column, before = self.undos.pop()
        self._cell(table, row, column)
        self._write(table, row, column, before)
        self._record(table, row, f"{column}: undone")

    def _write(self, table, row, column, value):
        """Put a value in a cell.

        Arguments:
        table, row, column -- which one
        value -- what comes in it
        """
        q = f'UPDATE {table} SET "{column}" = ? WHERE rowid = ?'
        self.db.execute(q, (value, row))
        self.db.commit()

    def _record(self, table, row, what):
        """Write a change in the record of a review, if it was in one.

        Arguments:
        table, row -- where it was
        what -- what was changed
        """
        if table != "guided_records":
            return
        q = "SELECT review, key FROM guided_records WHERE rowid = ?"
        review, key = self.db.execute(q, (row,)).fetchone()
        self.db.execute(
            "INSERT INTO guided_log VALUES(?, "
            "strftime('%Y-%m-%d %H:%M', 'now', 'localtime'), ?, ?)",
            (review, EDITED, f"{key} | {what}"),
        )
        self.db.commit()

    def can_delete(self, table):
        """Return True if single rows of a table may be deleted here.

        Arguments:
        table -- the table
        """
        return TABLES[table]["row"]

    def delete(self, table, row):
        """Delete a row on which nothing else depends.

        Arguments:
        table -- the table
        row -- the number of the row
        """
        if self.can_delete(table):
            self.db.execute(f"DELETE FROM {table} WHERE rowid = ?", (row,))
            self.db.commit()
            # A new row can get the number of one that is gone.
            self.undos = [u for u in self.undos if u[:2] != (table, row)]

    # ---- is it sound ----
    def problems(self):
        """Look for damage.

        Returns:
        A list of (what, where): "damaged" with the words of the database,
        or "unreadable" with the table and the row.
        """
        out = []
        for (words,) in self.db.execute("PRAGMA integrity_check"):
            if words != "ok":
                out.append(("damaged", words))
        for table, _ in self.names():
            for column in self._columns(table):
                q = f'SELECT rowid, "{column}" FROM {table}'
                for row, text in self.db.execute(q):
                    if column in _JSON.get(table, ()) and not _reads(text):
                        out.append(("unreadable", f"{table}, {row}, {column}"))
        return out


_JSON = {
    "papers": ("paper", "appraisal"),
    "projects": ("data",),
    "project_papers": ("paper", "facts"),
    "documents": ("data",),
    "guided": ("data",),
    "guided_records": ("paper", "judge", "notes"),
}  # columns that the app can't do without


def _reads(text):
    """Return True if a column can be read.

    Arguments:
    text -- what is in it
    """
    try:
        json.loads(text or "{}")
    except (TypeError, ValueError):
        return False
    return True


# ---- backups ----
def backup(db, root, by_hand=False):
    """Copy the whole database.

    Arguments:
    db -- the open database
    root -- the folder of the app
    by_hand -- True if the person asked for it. Such a copy is never removed
        by the app.

    Returns:
    The Path of the copy.
    """
    folder = Path(root) / filing.BACKUPS
    folder.mkdir(parents=True, exist_ok=True)
    kind = "Library" if by_hand else "Library-before-change"
    path = filing.dated(folder, [kind], ".db")
    db.commit()  # SQLite waits for ever for a change that is still open
    copy = sqlite3.connect(path)
    db.backup(copy)
    copy.close()
    old = sorted(folder.glob("*_Library-before-change_v*.db"))
    for file in old[:-_KEPT]:
        file.unlink()
    return path


def backups(root):
    """Return the copies of the database, newest first.

    Arguments:
    root -- the folder of the app
    """
    files = (Path(root) / filing.BACKUPS).glob("*_Library*.db")
    return sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)


def restore(db, path):
    """Put a copy back in place of what is in the database now.

    Arguments:
    db -- the open database
    path -- the copy

    Raises:
    ValueError if it is not a sound library. Nothing has changed then.
    """
    copy = sqlite3.connect(f"{Path(path).as_uri()}?mode=ro", uri=True)
    try:
        sound = copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        copy.execute("SELECT key, paper, saved FROM papers LIMIT 1")
        if not sound:
            raise ValueError("backup")
        db.commit()
        copy.backup(db)
    except sqlite3.DatabaseError as e:
        raise ValueError("backup") from e
    finally:
        copy.close()
