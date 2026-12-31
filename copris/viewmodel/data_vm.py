"""VIEW-MODEL: lets a person see, and change, everything the app keeps."""

from pathlib import Path

from PyQt6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    Qt,
    pyqtSignal,
)

from ..model import drafts, filing, guided_report, tables
from ..model.words import count, raw, say
from .removal import Removal

FILES, LIBRARY, SETTINGS, UNUSED = "files", "library", "settings", "unused"
# Files in these folders were made on purpose, so they are never unused.
KEPT = (filing.PROJECTS, filing.REVIEWS, filing.EXPORTS, filing.BACKUPS)


class Rows(QAbstractTableModel):
    """The rows of one table, for Qt to show. It draws only what is seen."""

    def __init__(self, names, rows):
        """Keep the rows.

        Arguments:
        names -- the names of the columns
        rows -- the rows, each with its number in front
        """
        super().__init__()
        self.names, self.rows = names, rows

    def rowCount(self, parent=QModelIndex()):
        """Return how many rows there are (called by Qt).

        Arguments:
        parent -- only for trees
        """
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        """Return how many columns there are (called by Qt).

        Arguments:
        parent -- only for trees
        """
        return 0 if parent.isValid() else len(self.names)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        """Return what is in a cell (called by Qt).

        Arguments:
        index -- which cell
        role -- what Qt wants to know about it
        """
        shown = (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole)
        if role not in shown or not index.isValid():
            return None
        value = self.rows[index.row()][index.column() + 1]
        text = "" if value is None else str(value)
        return text.replace("\n", " ")

    def headerData(self, i, way, role=Qt.ItemDataRole.DisplayRole):
        """Return the name of a column (called by Qt).

        Arguments:
        i -- the number of the column or row
        way -- whether it is a column or a row
        role -- what Qt wants to know about it
        """
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if way == Qt.Orientation.Horizontal and i >= len(self.names):
            return None
        if way == Qt.Orientation.Vertical:
            return i + 1
        return say(f"data.columns.{self.names[i]}")


class DataViewModel(QObject):
    """The files and the database, as they are."""

    changed = pyqtSignal()  # the rows of the table
    problem = pyqtSignal(str)

    def __init__(self, app, write):
        """Start with the first table.

        Arguments:
        app -- the AppViewModel
        write -- the WriteViewModel, which knows about documents
        """
        super().__init__()
        self.app, self.write = app, write
        self.tables = tables.Tables(app.store.db)
        self.table, self.words = "papers", ""
        self.safe = False  # True once a backup was made in this session
        self._used = None  # files that belong to something; None: look again
        for signal in (
            app.library_changed,
            app.paper_changed,
            app.document_moved,
            app.data_changed,
        ):
            signal.connect(self._forget_used)

    # ---- files ----
    def place(self, name):
        """Return one of the folders of the app.

        Arguments:
        name -- FILES, LIBRARY or SETTINGS
        """
        store = self.app.store
        return {
            FILES: self.app.folder,
            LIBRARY: store.data,
            SETTINGS: store.settings_file.parent,
        }[name]

    def _pdfs(self):
        """Return the PDFs that belong to a paper: Path -> Entry."""
        return {Path(e.pdf): e for e in self.app.store.with_pdf()}

    def _forget_used(self, *_):
        """Look again which files are used, because something changed.

        Arguments:
        _ -- what the signal says, which does not matter
        """
        self._used = None

    def about(self, path):
        """Say what a file is, and what goes if it is deleted.

        Arguments:
        path -- the file or folder

        Returns:
        (what it is in words, a Removal or None if it can't be deleted here).
        """
        path = Path(path)
        root = self.app.folder
        if path.is_dir():
            return say("data.is.folder"), None
        if root not in path.parents or path.name == filing.README:
            return say("data.is.needed"), None
        plain = Removal(path.name, lambda: None, [], [path])
        entry = self._pdfs().get(path)
        if entry:
            kind = "pdf" if entry.saved else "pdf_out"
            what = say(f"data.is.{kind}", title=entry.paper["title"])

            def forget():
                """Let the paper go on without its PDF."""
                self.app.store.drop_pdf(entry.key, str(path))
                self.app.paper_changed.emit(entry.key)
                self.app.library_changed.emit()

            lost = [say("data.lost_pdf")]
            return what, Removal(path.name, forget, lost, [path])
        if path in drafts.found(root):
            return say("data.is.document"), self.write.removal(path)
        if self._is_unused(path):
            return say("data.is.unused"), plain
        top = path.relative_to(root).parts[0]
        kinds = raw("data.is.in")
        if drafts.VERSIONS in path.parts:
            return say("data.is.version"), plain
        return kinds.get(top, say("data.is.unused")), plain

    def unused(self):
        """Return the files in the folder of the app that nothing uses."""
        self._forget_used()  # the person can also have changed something
        return sorted(
            f
            for f in self.app.folder.rglob("*")
            if f.is_file() and self._is_unused(f)
        )

    def _is_unused(self, path):
        """Return True if nothing in the app uses a file.

        Arguments:
        path -- the file
        """
        root = self.app.folder
        kept = {root / folder for folder in KEPT}
        return (
            path.name != filing.README
            and not kept & set(path.parents)
            and path not in self._used_files()
        )

    def _used_files(self):
        """Return the files that belong to a paper or a document."""
        if self._used is None:
            root = self.app.folder
            # The PDF of a paper that was taken out stays, but is not used.
            used = {path for path, e in self._pdfs().items() if e.saved}
            for path in self.app.store.documents():
                used.update(self._made_from(Path(path[0])))
            for path in drafts.found(root):
                used.update(self._made_from(path))
            self._used = used
        return self._used

    def _made_from(self, path):
        """Return a document with its copies and its earlier versions.

        Arguments:
        path -- the document
        """
        root, data = self.app.folder, self.app.store.data
        older = [f for _, f in drafts.versions(root, data, path)]
        return [path, *drafts.copies(root, path), *older]

    # ---- the database ----
    def names(self):
        """Return (table, its name in words with the number of rows)."""
        return [
            (t, f"{say(f'data.tables.{t}.name')} ({n})")
            for t, n in self.tables.names()
        ]

    def rows(self):
        """Return the Rows of the table that is chosen."""
        return Rows(*self.tables.rows(self.table, self.words))

    def look_at(self, table, words=""):
        """Choose what is shown.

        Arguments:
        table -- the name of the table
        words -- a text that must be in the rows
        """
        self.table, self.words = table, words.strip()
        self.changed.emit()

    def fields(self, row):
        """Return the Fields of a row, or an empty list if it is gone.

        Arguments:
        row -- its number in the database
        """
        try:
            return self.tables.fields(self.table, row)
        except ValueError:
            return []

    def why_locked(self, field):
        """Say why a value can't be changed.

        Arguments:
        field -- the Field

        Returns:
        A sentence, or an empty text if it can be changed.
        """
        if not field.locked:
            return ""
        whys = raw("data.locked")
        name = field.path[-1] if field.path else field.column
        return whys.get(self.table) or whys.get(name) or whys["other"]

    def change(self, row, field, text):
        """Change a value, after a backup.

        Arguments:
        row -- the number of the row
        field -- the Field
        text -- what was typed

        Returns:
        An empty text, or why it was not changed.
        """
        try:
            self._make_safe()
            self.tables.change(self.table, row, field, text)
        except (ValueError, OSError) as e:
            choices = self.tables.choices(self.table, field) or []
            shown = ", ".join(f'"{c}"' for c in choices)
            known = raw("data.wrong")
            # Only our own sentences have a place for the choices. What the
            # system says can have brackets of its own.
            own = known.get(str(e))
            return own.format(choices=shown) if own else str(e)
        self._spread()
        return ""

    @property
    def can_undo(self):
        """Return True if a change by hand can be taken back."""
        return bool(self.tables.undos)

    def undo(self):
        """Take back the last change that was made by hand."""
        try:
            self.tables.undo()
        except ValueError as e:
            self.problem.emit(say(f"data.wrong.{e}"))
            return
        self._spread()

    def _make_safe(self):
        """Make a backup before the first change of this session."""
        if not self.safe:
            tables.backup(self.app.store.db, self.app.folder)
            self.safe = True

    def _spread(self):
        """Let every page read the database again."""
        self.app.data_changed.emit()
        self.app.library_changed.emit()
        self.changed.emit()

    def removal(self, row):
        """Return what goes if a row is deleted.

        Arguments:
        row -- its number in the database

        Returns:
        A Removal, or None if a row of this table is not deleted here.
        """
        if not self.tables.can_delete(self.table):
            return None
        table = self.table

        def forget():
            """Delete it, after a backup."""
            self._make_safe()
            self.tables.delete(table, row)
            self._spread()

        name = say(f"data.tables.{table}.name")
        return Removal(name, forget, [say("data.lost_row")])

    def why_kept(self):
        """Return the sentence that says where such a row is deleted."""
        whys = raw("data.elsewhere")
        return whys.get(self.table, whys["other"])

    def export_place(self):
        """Return where the table is best saved."""
        name = say(f"data.tables.{self.table}.name")
        return self.app.filer.export_place(["exports"], [name], ".csv")

    def export(self, path):
        """Save the rows that are shown as a table, with whole values.

        Arguments:
        path -- the .csv file
        """
        names, rows = self.tables.rows(self.table, self.words, whole=True)
        heading = [say(f"data.columns.{n}") for n in names]
        try:
            guided_report.write_table(path, heading, [r[1:] for r in rows])
        except OSError as e:
            self.problem.emit(str(e))
            return
        self.app.told.emit(say("data.saved", name=Path(path).name))

    def check(self):
        """Look for damage in the database.

        Returns:
        (True if all is well, a sentence).
        """
        found = self.tables.problems()
        if not found:
            return True, say("data.sound")
        lines = [say(f"data.{what}", where=where) for what, where in found]
        more = count("remove.more", len(lines) - 8) if lines[8:] else ""
        return False, "\n".join([*lines[:8], more]).strip()

    # ---- backups ----
    def backup(self):
        """Make a backup because the person asked for it."""
        try:
            path = tables.backup(self.app.store.db, self.app.folder, True)
        except OSError as e:
            self.problem.emit(str(e))
            return
        self.app.told.emit(say("data.backed_up", name=path.name))

    def backups(self):
        """Return the backups, newest first, as (name, path)."""
        return [(p.stem, p) for p in tables.backups(self.app.folder)]

    def restore(self, path):
        """Put a backup back. What is there now is kept as a backup too.

        Arguments:
        path -- the backup

        Returns:
        True if it worked. The app must then start again.
        """
        try:
            tables.backup(self.app.store.db, self.app.folder, True)
            tables.restore(self.app.store.db, path)
        except (ValueError, OSError):
            self.problem.emit(say("data.wrong.backup"))
            return False
        return True
