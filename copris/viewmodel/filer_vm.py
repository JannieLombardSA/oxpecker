"""VIEW-MODEL: keeps every file of the app in its place."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..model import drafts, filing, guided_report, review
from ..model.words import raw, say

if TYPE_CHECKING:
    from .app_vm import AppViewModel

Paper = dict[str, Any]

# The pages know these names; what the folders are called stands in filing.py.
PLACES = {
    "projects": filing.PROJECTS,
    "reviews": filing.REVIEWS,
    "exports": filing.EXPORTS,
}


class Filer:
    """Keeps the files in order, and says where new ones belong."""

    def __init__(self, app: AppViewModel) -> None:
        """Remember the logic that all pages share.

        Arguments:
        app -- the AppViewModel
        """
        self.app = app

    def out_of_place(self) -> list[filing.Move]:
        """Return the files that are not where they belong, as Moves."""
        entries = [
            (e.key, e.paper, e.pdf) for e in self.app.store.library() if e.pdf
        ]
        known = [path for path, _, _ in self.app.store.documents()]
        return filing.plan(self.app.folder, entries) + drafts.plan(
            self.app.folder, self.app.store.data, known
        )

    def put_in_order(self, moves: list[filing.Move]) -> int:
        """Move files to their proper place, and remember how to undo it.

        Arguments:
        moves -- from out_of_place()

        Returns:
        How many could not be moved.
        """
        return self._carry_out(moves, moves)

    def undo_order(self) -> int:
        """Bring the files back that were moved last.

        Returns:
        How many could not be moved.
        """
        kept = [filing.Move(*m) for m in self.app.store.settings["filed"]]
        return self._carry_out(filing.back(kept), [])

    def _carry_out(
        self, moves: list[filing.Move], undo: list[filing.Move]
    ) -> int:
        """Move files, and keep the library in step after each one.

        Arguments:
        moves -- the Moves
        undo -- what is remembered to undo it later

        Returns:
        How many failed.
        """
        filing.explain(self.app.folder)
        failed = filing.carry_out(self.app.folder, moves, self._note_move)
        old = [self.app.folder.parent / drafts.OLD_PLACE]
        old += (self.app.store.data / drafts.OLD_VERSIONS).glob("*")
        for folder in [*old, self.app.store.data / drafts.OLD_VERSIONS]:
            try:
                folder.rmdir()  # only works if there is nothing in it
            except OSError:
                pass  # it holds something of the person, or is gone already
        self.app.store.save_settings(
            filed=[
                [m.key, m.old, m.new, m.copied, m.kind]
                for m in undo
                if m not in failed
            ]
        )
        self.app.library_changed.emit()
        return len(failed)

    def _note_move(self, move: filing.Move) -> None:
        """Keep the library in step with a file that was moved.

        Arguments:
        move -- the Move
        """
        if move.kind == drafts.DOCUMENT:
            title = Path(move.old).stem
            self.app.store.move_document(move.old, move.new, title)
            self.app.document_moved.emit(move.old, move.new)
        elif move.kind == drafts.COPY:
            pass  # these are found by their name
        else:
            self.app.store.move_pdf(move.key, move.old, move.new)

    def export_place(
        self, folder: list[str], parts: list[str], ending: str
    ) -> str:
        """Return where something that the app writes is best saved.

        Arguments:
        folder -- one of PLACES and its subfolders, such as ["projects", "x"]
        parts -- what it is, for its name
        ending -- such as ".docx"

        Returns:
        The path as text. The folder is made, so the window for saving can
        open in it.
        """
        place = self.app.folder.joinpath(
            PLACES[folder[0]], *map(filing.clean, folder[1:])
        )
        filing.explain(self.app.folder)
        try:
            place.mkdir(parents=True, exist_ok=True)
        except OSError:
            place = Path.home()
        return str(filing.dated(place, parts, ending))

    def export(self, path: str, papers: list[Paper]) -> str:
        """Write papers to a file for another program.

        Arguments:
        path -- a .ris or .csv file
        papers -- paper dictionaries

        Returns:
        An empty text, or why it could not be written.
        """
        try:
            if str(path).lower().endswith(".ris"):
                text = review.ris(papers)
                Path(path).write_text(text, "utf-8", newline="")
            else:
                self._export_table(path, papers)
        except OSError as e:
            return str(e)
        self.app.told.emit(say("library.exported"))
        return ""

    def _export_table(self, path: str, papers: list[Paper]) -> None:
        """Write papers as a table.

        Arguments:
        path -- the .csv file
        papers -- paper dictionaries
        """
        rows = []
        for p in papers:
            e = self.app.store.entry(review.paper_key(p))
            own = e.judgement if e else {}
            rows.append(
                (
                    p["title"],
                    "; ".join(p["authors"]),
                    p["year"],
                    p["journal"],
                    p["doi"],
                    e.report.verdict if e and e.report else "",
                    e.pdf if e else "",
                    own.get("decision", ""),
                    own.get("notes", ""),
                )
            )
        guided_report.write_table(path, raw("library.columns"), rows)
