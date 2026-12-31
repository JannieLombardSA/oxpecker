"""MODEL: one fixed place and one kind of name for every file.

    00_README.txt
    01_Literature/01_Articles/Buk-Knight_2010_Seasonal-diet-preferences.pdf
    01_Literature/02_Theses/De-Swardt_2016_Investigating-the-effects.pdf
    02_Projects/Insects/2026-12-30_Insects_Notes_Taxonomy_v01.docx
    03_Reviews/Black-rhino/2026-12-30_Black-rhino_v01/...
    04_Exports/2026-12-30_Library_v01.ris
    05_Writing/Bush-clearing/2026-12-31_Bush-clearing_v01.docx
    06_Backups/2026-12-31_Library_v01.db

A name has no spaces or special signs, starts with what the file is sorted
by, writes dates as year-month-day, and says enough without its folder. This
is what guides on research data ask for, such as that of the library of the
University of Cape Town (https://lib.uct.ac.za).
"""

import re
import shutil
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .references import split_name
from .review import document
from .words import say

README = "00_README.txt"
LITERATURE, PROJECTS, REVIEWS, EXPORTS, WRITING, BACKUPS = (
    "01_Literature",
    "02_Projects",
    "03_Reviews",
    "04_Exports",
    "05_Writing",
    "06_Backups",
)
_KINDS = {
    "thesis": "02_Theses",
    "report": "03_Reports",
    "guideline": "03_Reports",
    "book": "04_Books",
}
_ARTICLES = "01_Articles"
TITLE, NAME = 60, 40  # the most letters of a title, and of another name


@dataclass
class Move:
    """A file that goes to its proper place."""

    key: str  # of the paper, or an empty text
    old: str
    new: str
    copied: bool = False  # True if the first file stays where it is
    kind: str = "paper"  # or one of the kinds in drafts.py


def clean(text, most=NAME):
    """Turn a text into a part of a file name.

    Arguments:
    text -- any text
    most -- the most letters. Words are never cut in half, unless the first
        one is too long by itself.

    Returns:
    For example "Effects-on-graze-browse" for "Effects on graze/browse".
    """
    # "G\u00f6tze" -> "Gotze": some disks and programs write accents otherwise
    plain = unicodedata.normalize("NFKD", text.replace("'", ""))
    plain = plain.encode("ascii", "ignore").decode("ascii")
    out = ""
    for word in re.findall(r"[A-Za-z0-9]+", plain):
        longer = f"{out}-{word}" if out else word[:most]
        if len(longer) > most:
            break
        out = longer
    return out


def _who(authors):
    """Return the authors for a file name.

    Arguments:
    authors -- their full names

    Returns:
    "Buk", "Buk-Knight" or, for more than two, "Morgan-et-al".
    """
    names = [clean(split_name(a)["family"]) for a in authors[:2]]
    names = [n[0].upper() + n[1:] for n in names if n]
    if not names:
        return say("filing.no_author")
    return f"{names[0]}-et-al" if len(authors) > 2 else "-".join(names)


def file_name(paper):
    """Return the name for the PDF of a paper.

    Arguments:
    paper -- the paper dictionary

    Returns:
    For example "Buk-Knight_2010_Seasonal-diet-preferences-of-black.pdf".
    """
    parts = (
        _who(paper["authors"]),
        str(paper["year"] or say("filing.no_year")),
        clean(paper["title"], TITLE) or say("filing.no_title"),
    )
    return "_".join(parts) + ".pdf"


def place_of(root, paper):
    """Return where the PDF of a paper belongs.

    Arguments:
    root -- the folder of the app
    paper -- the paper dictionary

    Returns:
    Its Path. Articles, theses, reports and books have their own folder: a
    paper has one kind, but it can be about many subjects.
    """
    folder = _KINDS.get(document(paper), _ARTICLES)
    return Path(root) / LITERATURE / folder / file_name(paper)


def own_place(root, folder, name, others):
    """Return the folder of a project or review, if it is only for that one.

    Arguments:
    root -- the folder of the app
    folder -- PROJECTS or REVIEWS
    name -- what it is called
    others -- the names of the others, which can share a folder with it

    Returns:
    A list with the folder, or an empty list if there is none, or if another
    one uses it too.
    """
    own = clean(name)
    place = Path(root) / folder / own
    # Windows sees "Diet" and "diet" as one folder.
    shared = own.lower() in (clean(o).lower() for o in others)
    return [place] if own and place.is_dir() and not shared else []


def free(path):
    """Return a path that no file has yet, with a number if needed.

    Arguments:
    path -- the path that is wanted
    """
    path, n = Path(path), 2
    out = path
    while out.exists():
        out = path.with_name(f"{path.stem}-{n}{path.suffix}")
        n += 1
    return out


def dated(folder, parts, ending="", day=None):
    """Return a path for something that the app writes.

    Arguments:
    folder -- where it goes
    parts -- what it is, from general to exact; empty ones are left out
    ending -- such as ".docx", or an empty text for a folder
    day -- the date, or None for today

    Returns:
    A Path such as "2026-12-30_Insects_Notes_v01.docx", with the first
    version number that is still free. An older version is never replaced.
    """
    names = [n for n in (clean(p) for p in parts if p) if n]
    stem = "_".join([(day or date.today()).isoformat(), *names])
    n = 1
    while (out := Path(folder) / f"{stem}_v{n:02d}{ending}").exists():
        n += 1
    return out


def explain(root):
    """Put a file in the folder that explains how everything is filed.

    Arguments:
    root -- the folder of the app
    """
    file = Path(root) / README
    text = say("filing.readme")
    try:
        if not file.exists() or file.read_text("utf-8") != text:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, "utf-8")
    except OSError:
        pass  # a folder that can't be written to is said at the download


def plan(root, entries):
    """Work out which files are not in their proper place. Nothing moves.

    Arguments:
    root -- the folder of the app
    entries -- (key, paper, path of its PDF) of the library

    Returns:
    A list of Move. A file outside the folder of the app is copied, because
    another program may need it there.
    """
    out, taken = [], set()
    for key, paper, old in entries:
        old, target = Path(old), place_of(root, paper)
        # "Smit_2010_Diet-2.pdf" is in place too: two papers share a name.
        same = re.compile(re.escape(target.stem) + r"(-\d+)?\.pdf")
        in_place = old.parent == target.parent and same.fullmatch(old.name)
        if in_place and old not in taken:
            taken.add(old)
            continue
        new, n = target, 2
        while new in taken or (new.exists() and new != old):
            new = target.with_name(f"{target.stem}-{n}.pdf")
            n += 1
        taken.add(new)
        inside = Path(root) in old.parents
        out.append(Move(key, str(old), str(new), not inside))
    return out


def carry_out(root, moves, done):
    """Put files in their proper place.

    Arguments:
    root -- the folder of the app
    moves -- from plan()
    done -- called with each Move once its file is there

    Returns:
    The Moves that failed, for example because a file is open elsewhere.
    """
    failed = []
    for m in moves:
        new = Path(m.new)
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            if new.exists():
                raise FileExistsError(m.new)
            if m.copied:
                shutil.copy2(m.old, new)
            else:
                shutil.move(m.old, new)
        except OSError:
            failed.append(m)
            continue
        done(m)
        if not m.copied:
            drop_empty(root, Path(m.old).parent)
    return failed


def back(moves):
    """Return the moves that bring files back to where they were.

    Arguments:
    moves -- the moves that were done. Copies are left out: the first file
        never left its place.
    """
    return [
        Move(m.key, m.new, m.old, kind=m.kind)
        for m in reversed(moves)
        if not m.copied
    ]


def drop_empty(root, folder):
    """Take folders away that became empty.

    Arguments:
    root -- the folder of the app, which always stays
    folder -- where a file came from
    """
    root = Path(root)
    while folder != root and root in folder.parents:
        try:
            folder.rmdir()  # only works if there is nothing in it at all
        except OSError:
            return
        folder = folder.parent
